"""Find Cover, in a cell's Video menu: the video's cover looked for anew,
whatever its path, as Manage Favourites' Find Covers for Selected does; a
frame taken of it where none is found, if frames are wanted."""

import pytest
from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtGui import QImage

from gridplayer.params.actions import ACTIONS
from gridplayer.params.menu import SECTIONS
from gridplayer.params.static import VideoInitialState
from gridplayer.utils import covers, frame_covers
from gridplayer.utils.covers import CoverRule, cover_key
from gridplayer.widgets import video_block_cover
from tests.conftest import is_block_command
from tests.test_covers import RULE, _png
from tests.test_video_block_bookmarks import make_block  # noqa: F401 (fixture)

# no pattern: a video outside it looked for all the same
ANY_PATH = CoverRule("", sources=RULE.sources)


class _Fetcher(QObject):
    found = pyqtSignal(str, object)
    searched = pyqtSignal(str, bool)
    not_set = pyqtSignal(str, str)

    def __init__(self):
        super().__init__()
        self.asked = []

    def cover(self, rule, name, is_again=False):
        self.asked.append((name, is_again))
        return cover_key(rule, name)

    def is_asked(self, key):
        return False

    def cancel(self, key):
        return True


@pytest.fixture
def fetcher(monkeypatch):
    fake = _Fetcher()
    monkeypatch.setattr(covers, "fetcher", lambda: fake)
    return fake


@pytest.fixture
def frames_wanted(monkeypatch):
    def _set(is_wanted):
        monkeypatch.setattr(
            video_block_cover.CoverControl,
            "is_frame_wanted",
            property(lambda _self: is_wanted),
        )

    _set(True)
    return _set


@pytest.fixture
def cell(make_block, tmp_path, monkeypatch, fetcher, frames_wanted):  # noqa: F811
    monkeypatch.setattr(covers, "covers_dir", lambda: tmp_path / "kept")
    monkeypatch.setattr(covers, "rule_from_settings", lambda: ANY_PATH)

    def _open(is_cover_wanted=True):
        block = make_block(bookmarks=())
        video_file = tmp_path / "sea.mkv"
        video_file.touch()
        block.set_video(
            block.video_params.model_copy(
                update={
                    "uri": video_file,
                    "playback_state": VideoInitialState.PAUSED,
                    "is_cover_wanted": is_cover_wanted or None,
                }
            )
        )
        fetcher.asked.clear()
        return block

    return _open


def _key():
    return cover_key(ANY_PATH, "sea")


class TestLookedFor:
    def test_anew_by_its_name(self, cell, fetcher):
        block = cell()

        block.cover.find()

        assert fetcher.asked == [("sea", True)]
        assert block.overlay.cover_note == "Looking for cover..."

    def test_found_shown_over_one_waiting_to_be_played(self, cell, fetcher):
        block = cell()

        block.cover.find()
        fetcher.found.emit(_key(), QImage.fromData(_png()))

        assert block.cover.is_shown
        assert block.overlay.cover_note is None

    def test_found_said_for_one_played(self, cell, fetcher):
        block = cell(is_cover_wanted=False)

        block.cover.find()
        fetcher.found.emit(_key(), QImage.fromData(_png()))

        assert not block.cover.is_shown
        assert block.overlay.cover_note == "Cover found"

    def test_said_where_no_site_is_set(self, cell, fetcher, monkeypatch):
        monkeypatch.setattr(covers, "rule_from_settings", lambda: CoverRule(""))
        block = cell()

        block.cover.find()

        assert fetcher.asked == []
        assert block.overlay.cover_note == "Set where covers are looked for in Settings"

    def test_another_video_s_cover_not_taken(self, cell, fetcher):
        block = cell()

        block.cover.find()
        fetcher.found.emit(cover_key(ANY_PATH, "other"), QImage.fromData(_png("green")))

        assert not block.cover.is_shown
        assert block.overlay.cover_note == "Looking for cover..."


class TestNoneFound:
    def test_a_frame_taken_and_shown(self, cell, fetcher, frame_fetcher):
        block = cell()
        uri = block.video_params.uri

        block.cover.find()
        fetcher.found.emit(_key(), None)

        assert frame_fetcher.asked == [(uri, True)]
        assert block.overlay.cover_note == "No cover found, taking a frame..."

        frame_fetcher.answer(uri, QImage.fromData(_png("green")))

        assert block.cover.is_shown
        assert block.overlay.cover_note is None

    def test_a_frame_kept_shown_not_taken_again(self, cell, fetcher, frame_fetcher):
        block = cell()
        uri = block.video_params.uri
        covers.keep_cover(frame_covers.frame_key(uri), _png("green"))
        frame_fetcher.asked.clear()

        block.cover.find()
        fetcher.found.emit(_key(), None)

        assert frame_fetcher.asked == []
        assert block.cover.is_shown

    def test_no_frame_where_frames_are_not_wanted(
        self, cell, fetcher, frame_fetcher, frames_wanted
    ):
        frames_wanted(False)
        block = cell()

        block.cover.find()
        fetcher.found.emit(_key(), None)

        assert frame_fetcher.asked == []
        assert block.overlay.cover_note == "No cover found"

    def test_a_frame_taken_for_one_played_said_kept(self, cell, fetcher, frame_fetcher):
        block = cell(is_cover_wanted=False)
        uri = block.video_params.uri

        block.cover.find()
        fetcher.found.emit(_key(), None)
        frame_fetcher.answer(uri, QImage.fromData(_png("green")))

        assert not block.cover.is_shown
        assert block.overlay.cover_note == "New frame kept"


class TestInTheMenu:
    def test_a_command_of_the_video_menu(self):
        action = ACTIONS["Find Cover"]
        video_menu = next(
            item
            for item in SECTIONS["video_active"]
            if isinstance(item, tuple) and item[0] == "Video"
        )

        assert action["func"] == ("active", "cover.find")
        assert action["show_if"] == "is_active_local_file"
        assert is_block_command("cover.find")
        assert "Find Cover" in video_menu
        assert video_menu.index("Find Cover") < video_menu.index("New Random Frame")
