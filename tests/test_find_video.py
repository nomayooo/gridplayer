"""Find Video: the videos open in every window, found by their names, and
the one picked gone to in the window it is in."""

import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PyQt6.QtCore import QPoint, Qt, QTimer
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QWidget

from gridplayer.dialogs.find_video import FindVideoDialog, OpenVideo, OpenWindow
from gridplayer.player.managers import find_video
from gridplayer.player.managers.find_video import FindVideoManager
from gridplayer.player.managers.session import SessionManager
from gridplayer.widgets.video_block_marks import CellMarks
from gridplayer.widgets.video_overlay import OverlayBlock, OverlayBlockFloating


def _video(name, block_id=None, file_name=None):
    file_name = file_name or f"{name}.mp4"
    return OpenVideo(block_id or name, name, file_name, f"/videos/{file_name}")


HERE = OpenWindow("", "Trips", [_video("Beach day"), _video("Mountain hike")])
THERE = OpenWindow("w2", "", [_video("Beach night"), _video("City")])


def _rows(dialog):
    tree = dialog._list
    items = [tree.topLevelItem(n) for n in range(tree.topLevelItemCount())]
    return [(item.text(0), item.text(1)) for item in items]


class TestTheDialog:
    def test_every_window_s_once_they_have_said(self):
        dialog = FindVideoDialog(HERE)
        assert len(_rows(dialog)) == 2
        assert "Asking" in dialog._note.text()

        dialog.set_others([THERE])
        assert _rows(dialog) == [
            ("Beach day (Beach day.mp4)", "This window - Trips"),
            ("Mountain hike (Mountain hike.mp4)", "This window - Trips"),
            ("Beach night (Beach night.mp4)", "Window 2"),
            ("City (City.mp4)", "Window 2"),
        ]
        assert dialog._note.text() == "Videos: 4"

    @pytest.mark.parametrize(
        ("typed", "found"),
        [
            # any part of the name, in any case and order
            ("BEACH", ["Beach day", "Beach night"]),
            ("ight bea", ["Beach night"]),
            # the file's name too
            ("hike.mp", ["Mountain hike"]),
            ("nothing", []),
        ],
    )
    def test_narrowed_down_as_it_is_typed(self, typed, found):
        dialog = FindVideoDialog(HERE)
        dialog.set_others([THERE])

        QTest.keyClicks(dialog._words, typed)

        assert [name.partition(" (")[0] for name, _ in _rows(dialog)] == found
        assert dialog._go.isEnabled() == bool(found)

    def test_the_one_picked_kept_as_the_others_say(self):
        dialog = FindVideoDialog(HERE)
        assert dialog.picked() == ("", "Beach day")

        QTest.keyClick(dialog._words, Qt.Key.Key_Down)
        assert dialog.picked() == ("", "Mountain hike")

        dialog.set_others([THERE])
        assert dialog.picked() == ("", "Mountain hike")

    def test_enter_goes_to_it_and_does_nothing_with_none(self):
        dialog = FindVideoDialog(HERE)
        dialog.show()

        QTest.keyClicks(dialog._words, "nothing")
        QTest.keyClick(dialog._words, Qt.Key.Key_Return)
        assert dialog.isVisible()

        dialog._words.setText("hike")
        QTest.keyClick(dialog._words, Qt.Key.Key_Return)
        assert dialog.result() == FindVideoDialog.DialogCode.Accepted
        assert dialog.picked() == ("", "Mountain hike")

    def test_no_videos_open(self):
        dialog = FindVideoDialog(OpenWindow("", "", []))
        dialog.set_others([])

        assert dialog._note.text() == "No videos are open."
        assert dialog.picked() is None


class _Blocks(list):
    def by_id(self, block_id):
        return next((b for b in self if b.id == block_id), None)

    def blocks_for_ids(self, ids):
        return [b for i in ids for b in self if b.video_id == i]


class _Window:
    """A window's session and Find Video managers, with cells on videos."""

    def __init__(self, name, *titles):
        self.parent = QWidget()
        self.blocks = _Blocks()
        self.done = Mock()
        self.done.is_grid_free.return_value = False
        self.commands = SimpleNamespace(
            session_favourites=list,
            window_name=lambda: name,
            layout_order=lambda: [b.video_id for b in self.blocks],
            activate_window=self.done.activate_window,
            show_in_single_mode=self.done.show_in_single_mode,
            is_grid_free=self.done.is_grid_free,
            begin_grid_change=self.done.begin_grid_change,
            end_grid_change=self.done.end_grid_change,
            bring_free_tile_to_front=self.done.bring_free_tile_to_front,
        )
        ctx = SimpleNamespace(video_blocks=self.blocks, commands=self.commands)

        for title in titles:
            block = SimpleNamespace(
                # the same playlist open in two windows, say
                id=title,
                video_id=title,
                title=title,
                video_params=SimpleNamespace(uri=f"/{title}.mp4", uri_name=title),
                overlay=Mock(),
                keep_overlay_marks=Mock(),
            )
            block.marks = CellMarks(block)
            self.blocks.append(block)

        self.session = SessionManager(context=ctx)
        self.find = FindVideoManager(context=ctx, parent=self.parent)
        self.errors = []
        self.find.error.connect(self.errors.append)
        for manager in (self.session, self.find):
            for key, command in manager.commands.items():
                setattr(self.commands, key, command)
        self.session.init()
        self.find.init()

    def pick(self, title, row=0, before=lambda: None):
        """Find Video, the title typed and the row of it picked, once every
        window has said."""

        def look():
            dialog = self.find._dialog
            if dialog._is_waiting:
                QTimer.singleShot(10, look)
                return
            dialog._words.setText(title)
            dialog._list.setCurrentItem(dialog._list.topLevelItem(row))
            before()
            dialog.accept()

        QTimer.singleShot(0, look)
        self.commands.find_video()

    @property
    def marked(self):
        return [b.marks.is_kept for b in self.blocks]


@pytest.fixture
def window(tmp_path, monkeypatch):
    monkeypatch.setattr(SessionManager, "_registry_dir", tmp_path / "windows")
    monkeypatch.setattr(find_video, "_FOUND_MARK_MS", 300)
    monkeypatch.setattr(find_video, "_BUSY_WAIT_S", 0.01)

    opened = []

    def make(name, *titles):
        opened.append(_Window(name, *titles))
        return opened[-1]

    yield make

    for each in opened:
        each.session.cleanup()


def _wait(condition):
    deadline = time.monotonic() + 5
    while not condition():
        assert time.monotonic() < deadline
        QTest.qWait(10)


class TestAcrossWindows:
    def test_one_in_another_window_shown_there(self, window):
        here, there = window("one", "a", "b"), window("two", "a", "c")

        here.pick("c")
        _wait(lambda: there.marked == [False, True])

        there.done.activate_window.assert_called_once()
        there.done.show_in_single_mode.assert_called_once_with(there.blocks[1])
        here.done.activate_window.assert_not_called()

        # for a moment
        _wait(lambda: there.marked == [False, False])
        assert not here.errors

    def test_the_same_in_both_shown_in_the_one_picked(self, window):
        here, there = window("one", "a"), window("two", "a")
        third = window("three", "a")

        here.pick("a", row=2)
        _wait(lambda: third.marked == [True])

        assert here.marked == there.marked == [False]
        there.done.activate_window.assert_not_called()

    def test_one_in_this_window(self, window):
        here = window("one", "a", "b")
        here.done.is_grid_free.return_value = True

        here.pick("b")

        assert here.marked == [False, True]
        # over the tiles on top of it, a change to undo
        here.done.bring_free_tile_to_front.assert_called_once_with("b")
        here.done.end_grid_change.assert_called_once()

    @pytest.mark.parametrize("is_here", [True, False])
    def test_one_closed_meanwhile_said_so(self, window, is_here):
        here, there = window("one", "a"), window("two", "b")
        closed = here if is_here else there

        here.pick("a" if is_here else "b", before=closed.blocks.clear)
        _wait(lambda: here.errors)

        assert here.errors == ["That video is no longer open."]

    def test_a_window_too_busy_to_say_asked_again(self, window):
        here, there = window("one"), window("two", "b")
        provider, answers = there.find._own_videos, [[]]
        there.session.answer_windows(
            find_video._ASK_VIDEOS, lambda: answers.pop() if answers else provider()
        )

        here.pick("b")

        _wait(lambda: there.marked == [True])


class TestTheBorder:
    @pytest.mark.parametrize("kind", [OverlayBlock, OverlayBlockFloating])
    def test_shown_without_the_controls_and_gone(self, kind):
        parent = QWidget()
        overlay = kind(parent)
        overlay.resize(300, 200)
        overlay.set_is_chrome_visible(False)

        overlay.set_is_found(True)
        assert overlay.found_mark.isVisibleTo(overlay)
        # not over the picture
        assert not overlay.found_mark.mask().contains(QPoint(150, 100))

        overlay.set_is_found(False)
        assert not overlay.found_mark.isVisibleTo(overlay)
