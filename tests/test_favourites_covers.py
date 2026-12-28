"""Covers in Manage Favourites: a column saying which videos have one, and
covers looked for, for the videos picked or all those without one; and
the fetcher's looking again."""

import threading
from pathlib import Path

import pytest
from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QApplication

from gridplayer.dialogs import favourites_covers
from gridplayer.dialogs.favourites import COLUMN_COVER, ManageFavouritesDialog
from gridplayer.dialogs.favourites_covers import ITEM_SHOWN_KEY
from gridplayer.models.favourites import FavouriteFolder, Favourites
from gridplayer.params.static import FavouritesView
from gridplayer.utils import covers, frame_covers
from gridplayer.utils.covers import CoverFetcher, CoverRule, cover_key, look_for_cover
from tests.test_covers import RULE, _Client, _png
from tests.test_favourites import (
    _tree_item,
    _video,
    undated,  # noqa: F401 (autouse here too)
)

BIRTHDAY = Path("/mnt/a/Birthday")


@pytest.fixture(autouse=True)
def no_frames(monkeypatch):
    """Covers alone: frames taken by Find Covers too, with them wanted, in
    test_frame_covers."""

    monkeypatch.setattr(frame_covers, "is_on", lambda: False)


def _favourites():
    """emma, kept; a folder of zoe and of a file elsewhere; and emma again,
    in another folder."""

    return Favourites(
        [
            _video("Emma", path=BIRTHDAY / "emma.mp4"),
            FavouriteFolder(
                name="Party",
                items=[
                    _video("Zoe", path=BIRTHDAY / "zoe.mp4"),
                    _video("Holiday", path=Path("/mnt/a/Holiday/sea.mp4")),
                ],
            ),
            FavouriteFolder(
                name="Again", items=[_video("Emma 2", path=BIRTHDAY / "emma.mkv")]
            ),
        ]
    )


class _Fetcher(QObject):
    """Asked, and answered when told to."""

    found = pyqtSignal(str, object)
    searched = pyqtSignal(str, bool)
    not_set = pyqtSignal(str, str)

    def __init__(self):
        super().__init__()
        self.asked = []
        self.set_from = []
        self.cancelled = []
        self.others = set()

    def cover(self, rule, name, is_again=False):
        self.asked.append((name, is_again))
        return cover_key(rule, name)

    def set_from_url(self, rule, name, url):
        self.set_from.append((name, url))
        return cover_key(rule, name)

    def is_asked(self, key):
        return key in self.others or key in self._waiting()

    def cancel(self, key):
        if key in self.others:
            return False
        self.cancelled.append(key)
        return True

    def _waiting(self):
        return {cover_key(RULE, name) for name, _ in self.asked}

    def answer(self, name, is_found):
        self.searched.emit(cover_key(RULE, name), is_found)


@pytest.fixture
def kept(monkeypatch, tmp_path):
    folder = tmp_path / "covers"
    folder.mkdir()
    monkeypatch.setattr(covers, "covers_dir", lambda: folder)
    monkeypatch.setattr(covers, "rule_from_settings", lambda: RULE)

    def keep(name):
        (folder / cover_key(RULE, name)).write_bytes(_png())

    keep("emma")
    return keep


@pytest.fixture
def fetcher(monkeypatch, kept):
    fake = _Fetcher()
    monkeypatch.setattr(covers, "fetcher", lambda: fake)
    return fake


@pytest.fixture
def dialog(fetcher):
    return ManageFavouritesDialog(_favourites())


def _cover(dialog, *path):
    return _tree_item(dialog, *path).text(COLUMN_COVER)


def _is_cover_drawn(dialog, item) -> bool:
    key = item.data(COLUMN_COVER, ITEM_SHOWN_KEY)
    return key is not None and not dialog.covers.icons.icon(key).isNull()


class TestTheColumn:
    def test_said_for_each_video(self, dialog):
        assert _cover(dialog, 0) == "Found"
        assert _cover(dialog, 1, 0) == "No cover"
        # not one to have a cover
        assert _cover(dialog, 1, 1) == ""
        assert _cover(dialog, 1) == ""

    def test_the_cover_drawn_small_and_large(self, dialog):
        item = _tree_item(dialog, 0)

        assert _is_cover_drawn(dialog, item)
        assert "<img" in item.toolTip(COLUMN_COVER)
        assert not _is_cover_drawn(dialog, _tree_item(dialog, 1, 0))

    def test_read_only_once_the_list_is_shown(self, dialog, monkeypatch):
        read = []
        monkeypatch.setattr(
            favourites_covers,
            "_cover_icon",
            lambda key: read.append(key) or QIcon(),
        )

        dialog.show_view(FavouritesView.COVERS)
        dialog.show()
        QApplication.processEvents()
        assert read == []

        dialog.show_view(FavouritesView.LIST)
        dialog.tree.viewport().grab()
        dialog.tree.viewport().grab()
        # Emma, and Emma again: one cover, read once
        assert read == [cover_key(RULE, "emma")]
        dialog.reject()

    def test_hidden_with_covers_not_set_up(self, monkeypatch, fetcher):
        monkeypatch.setattr(covers, "rule_from_settings", lambda: CoverRule(""))
        dialog = ManageFavouritesDialog(_favourites())

        assert dialog.tree.isColumnHidden(COLUMN_COVER)
        assert not dialog.find_missing_button.isEnabled()
        _tree_item(dialog, 0).setSelected(True)
        assert not dialog.find_cover_button.isEnabled()
        assert "Settings" in dialog.find_cover_button.toolTip()

    def test_shown_with_them(self, dialog):
        assert not dialog.tree.isColumnHidden(COLUMN_COVER)


class TestFindingTheMissing:
    def test_only_those_without_one(self, dialog, fetcher):
        assert dialog.find_missing_button.isEnabled()

        dialog.find_missing_covers()

        assert fetcher.asked == [("zoe", True)]
        assert _cover(dialog, 1, 0) == "Looking..."
        assert dialog.covers_progress.text() == "Looking for covers: 0 of 1"
        assert not dialog.stop_covers_button.isHidden()

    def test_found(self, dialog, fetcher, kept):
        dialog.find_missing_covers()
        kept("zoe")
        fetcher.answer("zoe", True)

        assert _cover(dialog, 1, 0) == "Found"
        assert dialog.covers_progress.text() == "Covers found: 1 of 1"
        assert dialog.stop_covers_button.isHidden()
        # none left to look for
        assert not dialog.find_missing_button.isEnabled()

    def test_none_found(self, dialog, fetcher):
        dialog.find_missing_covers()
        fetcher.answer("zoe", False)

        assert _cover(dialog, 1, 0) == "None found"
        assert dialog.covers_progress.text() == "Covers found: 0 of 1"
        # still missing: may be looked for again
        assert dialog.find_missing_button.isEnabled()


class TestFindingThoseSelected:
    def test_not_with_no_video_selected(self, dialog):
        assert not dialog.find_cover_button.isEnabled()

    def test_one_outside_the_pattern_looked_for_all_the_same(self, dialog, fetcher):
        holiday = _tree_item(dialog, 1, 1)
        assert holiday.text(COLUMN_COVER) == ""
        holiday.setSelected(True)
        assert dialog.find_cover_button.isEnabled()

        dialog.find_selected_covers()

        assert fetcher.asked == [("sea", True)]
        assert holiday.text(COLUMN_COVER) == "Looking..."

    def test_one_outside_the_pattern_said_once_found(self, dialog, fetcher, kept):
        holiday = _tree_item(dialog, 1, 1)
        holiday.setSelected(True)
        dialog.find_selected_covers()

        kept("sea")
        fetcher.answer("sea", True)

        assert holiday.text(COLUMN_COVER) == "Found"
        assert _is_cover_drawn(dialog, holiday)

    def test_one_outside_the_pattern_said_none_found(self, dialog, fetcher):
        holiday = _tree_item(dialog, 1, 1)
        holiday.setSelected(True)
        dialog.find_selected_covers()

        fetcher.answer("sea", False)

        assert holiday.text(COLUMN_COVER) == "None found"

    def test_outside_the_pattern_not_among_the_missing(self, dialog, fetcher):
        dialog.find_missing_covers()

        assert ("sea", True) not in fetcher.asked

    def test_with_no_pattern_set(self, monkeypatch, fetcher):
        monkeypatch.setattr(
            covers, "rule_from_settings", lambda: CoverRule("", RULE.sources)
        )
        dialog = ManageFavouritesDialog(_favourites())

        # the column, for those looked for
        assert not dialog.tree.isColumnHidden(COLUMN_COVER)
        assert _cover(dialog, 1, 0) == ""
        assert not dialog.find_missing_button.isEnabled()

        _tree_item(dialog, 1, 0).setSelected(True)
        assert dialog.find_cover_button.isEnabled()
        dialog.find_selected_covers()
        assert fetcher.asked == [("zoe", True)]

    def test_a_video(self, dialog, fetcher):
        _tree_item(dialog, 1, 0).setSelected(True)
        assert dialog.find_cover_button.isEnabled()

        dialog.find_selected_covers()

        assert fetcher.asked == [("zoe", True)]

    def test_those_in_a_folder(self, dialog, fetcher):
        _tree_item(dialog, 1).setSelected(True)

        dialog.find_selected_covers()

        # sea too, outside the pattern
        assert fetcher.asked == [("zoe", True), ("sea", True)]

    def test_one_kept_looked_for_again(self, dialog, fetcher):
        _tree_item(dialog, 0).setSelected(True)

        dialog.find_selected_covers()

        assert fetcher.asked == [("emma", True)]
        # emma both times, and in both places
        assert _cover(dialog, 0) == "Looking..."
        assert _cover(dialog, 2, 0) == "Looking..."

    def test_one_kept_still_had_where_none_is_found(self, dialog, fetcher):
        _tree_item(dialog, 0).setSelected(True)
        dialog.find_selected_covers()

        fetcher.answer("emma", False)

        assert _cover(dialog, 0) == "None found, kept the one before"
        assert _is_cover_drawn(dialog, _tree_item(dialog, 0))

    def test_the_same_file_once(self, dialog, fetcher):
        _tree_item(dialog, 0).setSelected(True)
        _tree_item(dialog, 2, 0).setSelected(True)

        dialog.find_selected_covers()

        assert fetcher.asked == [("emma", True)]

    def test_one_being_looked_for_not_asked_again(self, dialog, fetcher):
        _tree_item(dialog, 1, 0).setSelected(True)
        dialog.find_selected_covers()
        dialog.find_missing_covers()

        assert fetcher.asked == [("zoe", True)]


class TestStopping:
    def test_those_waiting_taken_back(self, dialog, fetcher):
        dialog.find_missing_covers()

        dialog.stop_covers_button.click()

        assert fetcher.cancelled == [cover_key(RULE, "zoe")]
        assert _cover(dialog, 1, 0) == "No cover"
        assert dialog.stop_covers_button.isHidden()

    def test_not_those_a_cell_waits_for(self, dialog, fetcher):
        fetcher.others.add(cover_key(RULE, "zoe"))
        dialog.find_missing_covers()

        dialog.covers.stop()

        assert fetcher.cancelled == []

    def test_on_closing(self, dialog, fetcher):
        dialog.find_missing_covers()

        dialog.reject()

        assert fetcher.cancelled == [cover_key(RULE, "zoe")]
        assert fetcher.receivers(fetcher.searched) == 0


class TestLookingAgain:
    @pytest.fixture
    def site(self, monkeypatch, tmp_path):
        monkeypatch.setattr(covers, "covers_dir", lambda: tmp_path / "covers")
        return _Client(
            {
                "https://covers.example/search?q=emma": (
                    b'<div class="result"><img src="/c/emma.png"></div>'
                ),
                "https://covers.example/c/emma.png": _png("blue"),
            }
        )

    def _keep(self, tmp_path, name, color="red"):
        folder = tmp_path / "covers"
        folder.mkdir(exist_ok=True)
        (folder / cover_key(RULE, name)).write_bytes(_png(color))

    def test_the_one_found_kept_in_its_place(self, site, tmp_path):
        self._keep(tmp_path, "emma")

        data, is_new = look_for_cover(RULE, "emma", site, is_again=True)

        assert is_new
        assert data == _png("blue")
        assert (tmp_path / "covers" / cover_key(RULE, "emma")).read_bytes() == data

    def test_the_one_kept_had_where_none_is_found(self, site, tmp_path):
        self._keep(tmp_path, "nobody")

        data, is_new = look_for_cover(RULE, "nobody", site, is_again=True)

        assert not is_new
        assert data == _png("red")

    def test_not_again_the_one_kept_and_not_searched(self, site, tmp_path):
        self._keep(tmp_path, "emma")

        data, is_new = look_for_cover(RULE, "emma", site)

        assert (data, is_new) == (_png("red"), False)
        assert site.asked == []


class TestTheFetcher:
    @pytest.fixture
    def looked_up(self, monkeypatch):
        asked = []
        gate = threading.Event()

        def look_for(rule, name, client=None, is_again=False):
            asked.append((name, is_again))
            gate.wait(5)
            return None, False

        monkeypatch.setattr(covers, "look_for_cover", look_for)
        fetcher = CoverFetcher()
        yield fetcher, asked, gate
        gate.set()
        fetcher.stop()

    def _settle(self, fetcher, key):
        for _ in range(200):
            QApplication.processEvents()
            if not fetcher.is_asked(key):
                return
            threading.Event().wait(0.01)

    def test_found_before_searched_again_when_asked_to(self, looked_up):
        fetcher, asked, gate = looked_up
        gate.set()
        key = fetcher.cover(RULE, "emma")
        self._settle(fetcher, key)

        fetcher.cover(RULE, "emma")
        fetcher.cover(RULE, "emma", is_again=True)
        self._settle(fetcher, key)

        assert asked == [("emma", False), ("emma", True)]

    def test_one_waiting_cancelled(self, looked_up):
        fetcher, asked, gate = looked_up
        # two at a time: the third waits
        fetcher.cover(RULE, "a")
        fetcher.cover(RULE, "b")
        key = fetcher.cover(RULE, "c")

        assert fetcher.cancel(key)
        assert not fetcher.is_asked(key)

        gate.set()
        self._settle(fetcher, cover_key(RULE, "b"))
        assert ("c", False) not in asked
