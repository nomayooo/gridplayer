"""Find Duplicates: which videos are the same, and the windows open telling
one another what they play for each to border its own."""

import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PyQt6.QtCore import QPoint
from PyQt6.QtTest import QTest

from gridplayer.player.managers import duplicates
from gridplayer.player.managers.duplicates import DuplicatesManager
from gridplayer.player.managers.session import SessionManager
from gridplayer.utils.duplicates import duplicate_colors
from gridplayer.utils.session_server import SessionServer, tell_other_windows
from gridplayer.widgets.video_block_marks import CellMarks
from gridplayer.widgets.video_overlay import OverlayBlock, OverlayBlockFloating


@pytest.fixture
def files(tmp_path):
    def make(name, content):
        path = tmp_path / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(content)
        return path

    return SimpleNamespace(
        a=make("a.mp4", b"a" * 1000),
        a_copy=make("elsewhere/renamed.mkv", b"a" * 1000),
        b=make("b.mp4", b"b" * 1000),
        c=make("c.mp4", b"c" * 1000),
        gone=tmp_path / "gone.mp4",
        make=make,
    )


class TestWhichAreTheSame:
    def test_none_of_different_ones(self, files):
        assert duplicate_colors([files.a, files.b], 7) == [None, None]

    def test_the_same_file_and_a_copy_of_it(self, files):
        colors = duplicate_colors([files.a, files.b, files.a_copy, files.a], 7)

        assert colors[1] is None
        assert colors[0] is not None
        assert colors[0] == colors[2] == colors[3]

    def test_each_set_a_colour_of_its_own_whatever_the_order(self, files):
        uris = [files.a, files.b, files.c]

        there = duplicate_colors(uris * 2, 3)
        back = duplicate_colors(uris[::-1] * 2, 3)

        assert sorted(there[:3]) == [0, 1, 2]
        assert there[:3] == back[:3][::-1]

    def test_more_sets_than_colours(self, files):
        assert None not in duplicate_colors([files.a, files.b, files.c] * 2, 2)

    def test_a_file_not_there_by_its_path(self, files):
        colors = duplicate_colors([files.gone, files.a, files.gone], 7)

        assert colors[0] == colors[2] is not None
        assert colors[1] is None

    def test_links(self):
        colors = duplicate_colors(
            [
                "https://www.youtube.com/watch?v=abcdefghijk&t=5s",
                "https://youtu.be/abcdefghijk",
                "https://example.com/1.mp4",
                "https://example.com/2.mp4",
            ],
            7,
        )

        assert colors[0] == colors[1] is not None
        assert colors[2:] == [None, None]

    def test_a_strm_file_is_what_it_links_to(self, files):
        strm = files.make("film.strm", b"https://example.com/1.mp4\n")
        broken = files.make("broken.strm", b"\n")

        colors = duplicate_colors([strm, "https://example.com/1.mp4", broken], 7)

        assert colors[0] == colors[1] is not None
        assert colors[2] is None


class _Blocks(list):
    def by_id(self, block_id):
        return next((b for b in self if b.id == block_id), None)


class _Window:
    """A window's session and duplicates managers, with cells on videos."""

    _count = 0

    def __init__(self, registry, uris):
        self.blocks = _Blocks()
        self.commands = SimpleNamespace(session_favourites=list)
        ctx = SimpleNamespace(video_blocks=self.blocks, commands=self.commands)

        self.session = SessionManager(context=ctx)
        self.duplicates = DuplicatesManager(context=ctx)
        for manager in (self.session, self.duplicates):
            for name, command in manager.commands.items():
                setattr(self.commands, name, command)

        self.open(*uris)
        self.session.init()
        self.duplicates.init()

    def open(self, *uris):
        for uri in uris:
            _Window._count += 1
            block = SimpleNamespace(
                id=str(_Window._count), video_params=SimpleNamespace(uri=uri)
            )
            block.overlay = Mock()
            block.keep_overlay_marks = Mock()
            block.marks = CellMarks(block)
            self.blocks.append(block)
        self.duplicates.videos_changed()

    def close(self, place):
        del self.blocks[place]
        self.duplicates.videos_changed()

    def quit(self):
        self.session.cleanup()
        self.duplicates.cleanup()

    @property
    def is_on(self):
        return self.commands.is_duplicates_on()

    @property
    def colors(self):
        return [b.marks.duplicate_color for b in self.blocks]

    @property
    def marked(self):
        return [color is not None for color in self.colors]


@pytest.fixture
def said(monkeypatch):
    texts = []
    monkeypatch.setattr(
        duplicates.QCustomMessageBox,
        "information",
        lambda _parent, _title, text: texts.append(text),
    )
    return texts


@pytest.fixture
def window(tmp_path, monkeypatch, said):
    registry = tmp_path / "windows"
    monkeypatch.setattr(SessionManager, "_registry_dir", registry)
    monkeypatch.setattr(duplicates, "_SETTLE_MS", 10)
    monkeypatch.setattr(duplicates, "_BUSY_RETRY_MS", 10)

    opened = []

    def make(*uris):
        opened.append(_Window(registry, uris))
        return opened[-1]

    yield make

    for each in opened:
        each.quit()


def _wait(condition):
    deadline = time.monotonic() + 5
    while not condition():
        assert time.monotonic() < deadline
        QTest.qWait(10)


class TestInOneWindow:
    def test_marked_and_unmarked(self, window, files, said):
        here = window(files.a, files.b, files.a_copy)

        here.commands.toggle_duplicates()
        _wait(lambda: here.marked == [True, False, True])
        assert here.is_on

        here.commands.toggle_duplicates()
        assert here.marked == [False, False, False]
        assert not here.is_on
        assert said == []

    def test_none_said_and_left_off(self, window, files, said):
        here = window(files.a, files.b)

        here.commands.toggle_duplicates()
        _wait(lambda: said)

        assert said == ["No duplicate videos are open."]
        assert not here.is_on

    def test_one_closed_its_twin_let_go_and_one_opened_marked(self, window, files):
        here = window(files.a, files.a_copy, files.b)
        here.commands.toggle_duplicates()
        _wait(lambda: here.marked == [True, True, False])

        here.close(0)
        _wait(lambda: here.marked == [False, False])

        here.open(files.b)
        _wait(lambda: here.marked == [False, True, True])


class TestAcrossWindows:
    def test_both_marked_alike_and_unmarked(self, window, files, said):
        here = window(files.a, files.b, files.c, files.c)
        there = window(files.c, files.a_copy)

        here.commands.toggle_duplicates()
        _wait(lambda: any(there.marked))

        assert here.marked == [True, False, True, True]
        assert there.colors == [here.colors[2], here.colors[0]]
        assert there.is_on
        assert said == []

        there.commands.toggle_duplicates()
        _wait(lambda: not here.is_on)
        assert not any(here.marked + there.marked)

    def test_only_elsewhere_said(self, window, files, said):
        here = window(files.b)
        there = window(files.a, files.a)

        here.commands.toggle_duplicates()
        _wait(lambda: all(there.marked))

        assert said == ["No duplicates in this window, but some in others."]
        assert here.marked == [False]

    def test_closed_there_let_go_here(self, window, files):
        here = window(files.a, files.b)
        there = window(files.a, files.b)
        here.commands.toggle_duplicates()
        _wait(lambda: all(there.marked))

        there.close(0)
        _wait(lambda: here.marked == [False, True])

        there.quit()
        _wait(lambda: here.marked == [False, False])

    def test_a_window_opened_after_takes_it_up(self, window, files):
        here = window(files.a, files.a, files.b)
        here.commands.toggle_duplicates()
        _wait(lambda: here.marked == [True, True, False])

        there = window(files.b)

        _wait(lambda: here.marked == [True, True, True] and there.marked == [True])

    def test_one_too_busy_to_say_asked_again(self, window, files, monkeypatch):
        here = window(files.a)
        there = window(files.a)

        answers = [[], []]
        provider = there.duplicates._own_videos
        there.session.answer_windows(
            duplicates._ASK_VIDEOS, lambda: answers.pop() if answers else provider()
        )

        here.commands.toggle_duplicates()

        _wait(lambda: here.marked == [True] and there.marked == [True])


def test_told_without_waiting_and_unknown_ones_let_go(tmp_path):
    told = []
    server = SessionServer(provider=list, registry_dir=tmp_path)
    server.answer("something", lambda: told.append(1) or [])
    assert server.start()

    try:
        tell_other_windows(tmp_path, "", "something else")
        tell_other_windows(tmp_path, "", "something")
        _wait(lambda: told == [1])
    finally:
        server.stop()


class TestTheBorder:
    @pytest.mark.parametrize("kind", [OverlayBlock, OverlayBlockFloating])
    def test_shown_without_the_controls_and_gone(self, kind):
        from PyQt6.QtWidgets import QWidget

        parent = QWidget()
        overlay = kind(parent)
        overlay.resize(300, 200)
        overlay.set_is_chrome_visible(False)

        overlay.set_duplicate_color(2)
        assert overlay.duplicate_mark.isVisibleTo(overlay)
        # not over the picture
        assert not overlay.duplicate_mark.mask().contains(QPoint(150, 100))

        # the video's own colour isn't taken on
        before = overlay.duplicate_mark.color
        overlay.set_color("#123456")
        assert overlay.duplicate_mark.color == before

        overlay.set_duplicate_color(None)
        assert not overlay.duplicate_mark.isVisibleTo(overlay)

    def test_keeps_the_overlay_up(self):
        block = Mock()
        marks = CellMarks(block)

        marks.set_duplicate_color(0)
        assert marks.is_kept
        block.keep_overlay_marks.assert_called_once()

        marks.set_duplicate_color(None)
        assert not marks.is_kept


def test_in_the_menu():
    from gridplayer.params.actions import ACTIONS
    from gridplayer.params.menu import SECTIONS

    assert "Find Duplicates" in SECTIONS["video_all"]
    assert ACTIONS["Find Duplicates"]["func"] == "toggle_duplicates"
