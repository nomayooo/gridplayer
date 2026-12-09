"""Set Cover from URL: a video's cover set to the picture at a link pasted
in, for one video, in the Library (Manage Favourites, Open Playlist Folder)
or from a cell's Video menu: the picture's own link, a page's that has one
to share, or a picture file on this computer; kept as a cover found is, in
place of one kept before or a frame."""

import time
from pathlib import Path

import pytest
from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtGui import QImage
from PyQt6.QtWidgets import QApplication

from gridplayer.dialogs import favourites as dialogs
from gridplayer.dialogs.favourites import COLUMN_COVER, ManageFavouritesDialog
from gridplayer.models.favourites import FavouriteFolder, Favourites
from gridplayer.params.actions import ACTIONS
from gridplayer.params.menu import SECTIONS
from gridplayer.params.static import VideoInitialState
from gridplayer.utils import covers, frame_covers
from gridplayer.utils.covers import CoverFetcher, CoverRule, cover_key, picture_at
from tests.conftest import is_block_command
from tests.test_covers import RULE, _Client, _png
from tests.test_favourites import (
    _tree_item,
    _video,
    undated,  # noqa: F401 (autouse here too)
)
from tests.test_video_block_bookmarks import make_block  # noqa: F401 (fixture)

PAGE = (
    b'<html><head><meta property="og:image" content="/pics/cover.png">'
    b"</head><body>A film</body></html>"
)


class TestThePicture:
    def test_at_its_own_link(self):
        client = _Client({"https://pics.example/a.png": _png()})

        data, why = picture_at("  https://pics.example/a.png ", client)

        assert data == _png()
        assert why == ""

    def test_a_page_s_own_to_share(self):
        client = _Client(
            {
                "https://films.example/a": PAGE,
                "https://films.example/pics/cover.png": _png("green"),
            }
        )

        data, _ = picture_at("https://films.example/a", client)

        assert data == _png("green")

    def test_none_on_a_page_without_one(self):
        client = _Client({"https://films.example/a": b"<html>nothing</html>"})

        data, why = picture_at("https://films.example/a", client)

        assert data is None
        assert "not a picture" in why

    def test_none_where_the_link_fails(self):
        data, why = picture_at("https://films.example/gone", _Client({}))

        assert data is None
        assert why == "answered 404"

    def test_a_file_on_this_computer(self, tmp_path):
        picture = tmp_path / "cover.png"
        picture.write_bytes(_png())

        assert picture_at(str(picture), _Client({}))[0] == _png()
        assert picture_at(picture.as_uri(), _Client({}))[0] == _png()
        assert picture_at(f'"{picture}"', _Client({}))[0] == _png()

    def test_not_a_file_that_is_not_a_picture(self, tmp_path):
        text = tmp_path / "notes.txt"
        text.write_text("hello")

        assert picture_at(str(text), _Client({})) == (None, "not a picture")

    def test_none_for_no_link(self):
        assert picture_at("   ", _Client({})) == (None, "no link")


def _wait_for(condition, timeout=10.0):
    end = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < end, "not in time"
        QApplication.processEvents()
        time.sleep(0.01)


class TestTheFetcher:
    @pytest.fixture
    def fetcher(self, monkeypatch, tmp_path):
        monkeypatch.setattr(covers, "covers_dir", lambda: tmp_path / "covers")
        made = CoverFetcher()
        came = []
        made.found.connect(lambda key, image: came.append(("found", key)))
        made.searched.connect(lambda key, ok: came.append(("searched", key, ok)))
        made.not_set.connect(lambda key, why: came.append(("not_set", key, why)))
        yield made, came
        made.stop()

    def test_kept_in_place_of_the_one_before(self, fetcher, monkeypatch):
        made, came = fetcher
        key = cover_key(RULE, "emma")
        covers.keep_cover(key, _png("red"))
        monkeypatch.setattr(covers, "picture_at", lambda url: (_png("green"), ""))

        made.set_from_url(RULE, "emma", "https://pics.example/a.png")
        _wait_for(lambda: len(came) == 2)

        assert came == [("found", key), ("searched", key, True)]
        assert covers.kept_cover(key) == _png("green")

    def test_said_not_set_the_one_before_kept(self, fetcher, monkeypatch):
        made, came = fetcher
        key = cover_key(RULE, "emma")
        covers.keep_cover(key, _png("red"))
        monkeypatch.setattr(covers, "picture_at", lambda url: (None, "answered 404"))

        made.set_from_url(RULE, "emma", "https://pics.example/gone.png")
        _wait_for(lambda: len(came) == 2)

        assert came == [("not_set", key, "answered 404"), ("searched", key, False)]
        assert covers.kept_cover(key) == _png("red")


# the Library

HOLIDAY = Path("/mnt/a/Holiday")


class _Fetcher(QObject):
    found = pyqtSignal(str, object)
    searched = pyqtSignal(str, bool)
    not_set = pyqtSignal(str, str)

    def __init__(self):
        super().__init__()
        self.set_from = []

    def set_from_url(self, rule, name, url):
        self.set_from.append((name, url))
        return cover_key(rule, name)

    def cover(self, rule, name, is_again=False):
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
def library(monkeypatch, tmp_path, fetcher):
    monkeypatch.setattr(covers, "covers_dir", lambda: tmp_path / "covers")
    # no sites set: a cover set from a link is had all the same
    monkeypatch.setattr(covers, "rule_from_settings", lambda: CoverRule(""))
    monkeypatch.setattr(frame_covers, "is_on", lambda: True)

    made = ManageFavouritesDialog(
        Favourites(
            [
                _video("Sea", path=HOLIDAY / "sea.mp4"),
                FavouriteFolder(
                    name="Beach", items=[_video("Sun", path=HOLIDAY / "sun.mp4")]
                ),
            ]
        )
    )
    monkeypatch.setattr(
        made, "ask_cover_url", lambda name: "https://pics.example/sea.png"
    )
    return made


class TestInTheLibrary:
    def test_for_one_video_only(self, library):
        button = library.url_cover_button
        assert not button.isEnabled()

        _tree_item(library, 0).setSelected(True)
        assert button.isEnabled()

        _tree_item(library, 1, 0).setSelected(True)
        assert not button.isEnabled()

        _tree_item(library, 0).setSelected(False)
        _tree_item(library, 1, 0).setSelected(False)
        _tree_item(library, 1).setSelected(True)
        assert not button.isEnabled()

    def test_asked_and_set(self, library, fetcher):
        _tree_item(library, 0).setSelected(True)

        library.url_cover_button.click()

        assert fetcher.set_from == [("sea", "https://pics.example/sea.png")]
        assert _tree_item(library, 0).text(COLUMN_COVER) == "Looking..."

        key = cover_key(CoverRule(""), "sea")
        covers.keep_cover(key, _png())
        fetcher.found.emit(key, QImage.fromData(_png()))
        fetcher.searched.emit(key, True)

        assert _tree_item(library, 0).text(COLUMN_COVER) == "Found"
        assert library.covers.shown_key(_tree_item(library, 0)) == key
        assert library.covers_progress.text() == "Covers found: 1 of 1"

    def test_in_place_of_a_frame(self, library, fetcher):
        covers.keep_cover(frame_covers.frame_key(HOLIDAY / "sea.mp4"), _png())
        key = cover_key(CoverRule(""), "sea")
        covers.keep_cover(key, _png("green"))

        assert library.covers.shown_key(_tree_item(library, 0)) == key

    def test_nothing_when_not_given(self, library, fetcher, monkeypatch):
        monkeypatch.setattr(library, "ask_cover_url", lambda name: None)
        _tree_item(library, 0).setSelected(True)

        library.url_cover_button.click()

        assert fetcher.set_from == []

    def test_said_when_not_set(self, library, fetcher, monkeypatch):
        said = []
        monkeypatch.setattr(
            dialogs.QCustomMessageBox,
            "warning",
            lambda parent, title, text: said.append(text),
        )
        _tree_item(library, 0).setSelected(True)
        library.url_cover_button.click()
        key = cover_key(CoverRule(""), "sea")

        fetcher.not_set.emit(key, "answered 404")
        fetcher.searched.emit(key, False)

        assert said == ["The cover of sea could not be set: answered 404"]
        assert _tree_item(library, 0).text(COLUMN_COVER) == "None found"


# the cell


@pytest.fixture
def cell(make_block, tmp_path, monkeypatch, fetcher):  # noqa: F811
    monkeypatch.setattr(covers, "covers_dir", lambda: tmp_path / "kept")
    monkeypatch.setattr(covers, "rule_from_settings", lambda: CoverRule(""))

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
        return block

    return _open


class TestInTheCell:
    def test_shown_over_one_waiting_to_be_played(self, cell, fetcher):
        block = cell()

        block.cover.set_from_url("https://pics.example/sea.png")

        assert fetcher.set_from == [("sea", "https://pics.example/sea.png")]
        assert block.overlay.cover_note == "Setting cover..."

        fetcher.found.emit(cover_key(CoverRule(""), "sea"), QImage.fromData(_png()))

        assert block.cover.is_shown
        assert block.overlay.cover_note is None

    def test_said_set_for_one_played(self, cell, fetcher):
        block = cell(is_cover_wanted=False)

        block.cover.set_from_url("https://pics.example/sea.png")
        fetcher.found.emit(cover_key(CoverRule(""), "sea"), QImage.fromData(_png()))

        assert not block.cover.is_shown
        assert block.overlay.cover_note == "Cover set"

    def test_said_not_set(self, cell, fetcher):
        block = cell()

        block.cover.set_from_url("https://pics.example/gone.png")
        fetcher.not_set.emit(cover_key(CoverRule(""), "sea"), "answered 404")

        assert not block.cover.is_shown
        assert block.overlay.cover_note == "Cover not set: answered 404"

    def test_asked_for_by_the_menu(self, cell, fetcher, monkeypatch):
        from gridplayer.dialogs import cover_url

        block = cell()
        monkeypatch.setattr(
            cover_url, "ask_cover_url", lambda parent, name: "https://p.example/x"
        )

        block.cover.set_from_url_dialog()

        assert fetcher.set_from == [("sea", "https://p.example/x")]

    def test_a_command_of_the_video_menu(self):
        action = ACTIONS["Set Cover from URL"]
        video_menu = next(
            item
            for item in SECTIONS["video_active"]
            if isinstance(item, tuple) and item[0] == "Video"
        )

        assert action["func"] == ("active", "cover.set_from_url_dialog")
        assert is_block_command("cover.set_from_url_dialog")
        assert "Set Cover from URL" in video_menu
