"""Covers: which files have one, the search asked, the picture's link on the
page that comes back, kept once found; and the cell showing it, opened
paused from Favourites or a playlist, until it is first played."""

from pathlib import Path

import pytest
from PyQt5.QtCore import QBuffer, QIODevice, QObject, pyqtSignal
from PyQt5.QtGui import QColor, QImage

from gridplayer.models.favourites import FavouriteVideo
from gridplayer.params.static import VideoInitialState
from gridplayer.player.managers.add_videos import favourite_as_video
from gridplayer.utils import covers
from gridplayer.utils.covers import (
    CoverRule,
    cover_key,
    cover_link_in,
    find_cover,
    is_matching,
    search_url_for,
)
from tests.test_video_block_bookmarks import make_block  # noqa: F401 (fixture)

RULE = CoverRule(
    pattern="birthday",
    search_url="https://covers.example/search?q=",
    selector="div.result img",
)


def _png(color="red") -> bytes:
    image = QImage(8, 8, QImage.Format_RGB32)
    image.fill(QColor(color))
    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(buffer.data())


class TestWhichFiles:
    @pytest.mark.parametrize(
        "path",
        [
            "/mnt/a/Birthday/emma.mp4",
            "/media/b/videos/birthday 2024/x.mkv",
            "D:/Family/BIRTHDAYS/clip.mp4",
        ],
    )
    def test_any_whose_path_contains_it_on_any_drive(self, path):
        assert is_matching(Path(path), "birthday")

    def test_not_one_that_does_not(self):
        assert not is_matching(Path("/mnt/a/wedding/x.mp4"), "birthday")

    def test_none_with_nothing_set(self):
        assert not is_matching(Path("/mnt/a/birthday/x.mp4"), "  ")

    def test_a_pattern_with_wildcards_against_the_whole_path(self):
        assert is_matching(Path("/mnt/a/Birthday/x.mp4"), "*/birthday/*.mp4")
        assert not is_matching(Path("/mnt/a/Birthday/x.mkv"), "*/birthday/*.mp4")
        assert not is_matching(Path("/mnt/a/birthdays/x.mp4"), "*/birthday/*.mp4")

    def test_a_windows_pattern_with_backslashes(self):
        assert is_matching(Path("D:/Videos/Birthday/x.mp4"), "*\\birthday\\*")


class TestTheSearch:
    def test_the_name_added_to_the_end(self):
        assert (
            search_url_for("https://s.example/search?q=", "Emma 5th & cake")
            == "https://s.example/search?q=Emma+5th+%26+cake"
        )

    def test_or_in_place_of_name(self):
        assert (
            search_url_for("https://s.example/find/{name}/covers", "a b")
            == "https://s.example/find/a+b/covers"
        )


class TestThePicturesLink:
    URL = "https://s.example/search?q=x"

    def test_the_first_picked_made_whole(self):
        page = """<html><body>
            <div class="result"><img src="/covers/1.jpg"></div>
            <div class="result"><img src="/covers/2.jpg"></div>
        </body></html>"""

        assert cover_link_in(page, "div.result img", self.URL) == (
            "https://s.example/covers/1.jpg"
        )

    def test_a_lazily_loaded_one(self):
        page = '<img class="c" src="data:image/gif;base64,AA" data-src="a.png">'

        assert cover_link_in(page, "img.c", self.URL) == "https://s.example/a.png"

    def test_the_first_of_a_srcset(self):
        page = '<img class="c" srcset="small.jpg 1x, big.jpg 2x">'

        assert cover_link_in(page, "img.c", self.URL) == "https://s.example/small.jpg"

    def test_a_meta_tags(self):
        page = (
            '<html><head><meta property="og:image" content="https://cdn/x.png">'
            "</head></html>"
        )

        assert cover_link_in(page, "meta[property='og:image']", self.URL) == (
            "https://cdn/x.png"
        )

    def test_none_picked(self):
        assert cover_link_in("<p>nothing</p>", "img", self.URL) is None

    def test_a_selector_not_understood(self):
        assert cover_link_in("<img src=a.png>", "img[[", self.URL) is None


class TestFindingOne:
    @pytest.fixture
    def site(self, monkeypatch, tmp_path):
        monkeypatch.setattr(covers, "covers_dir", lambda: tmp_path / "covers")
        pages = {
            "https://covers.example/search?q=emma": (
                b'<div class="result"><img src="/c/emma.png"></div>'
            ),
            "https://covers.example/c/emma.png": _png(),
        }
        asked = []

        def fetch(_session, url, _limit):
            asked.append(url)
            return pages.get(url)

        monkeypatch.setattr(covers, "_fetch", fetch)
        return asked

    def test_searched_fetched_and_kept(self, site, tmp_path):
        data = find_cover(RULE, "emma", session=object())

        assert not QImage.fromData(data).isNull()
        assert site == [
            "https://covers.example/search?q=emma",
            "https://covers.example/c/emma.png",
        ]
        assert (tmp_path / "covers" / cover_key(RULE, "emma")).read_bytes() == data

    def test_kept_not_fetched_again(self, site):
        find_cover(RULE, "emma", session=object())
        site.clear()

        assert find_cover(RULE, "emma", session=object()) is not None
        assert site == []

    def test_none_for_none_on_the_page(self, site, tmp_path):
        assert find_cover(RULE, "nobody", session=object()) is None
        assert not (tmp_path / "covers").exists()


class _Fetcher(QObject):
    """The covers, answered at once, or when told to."""

    found = pyqtSignal(str, object)

    def __init__(self, image):
        super().__init__()
        self.image = image
        self.asked = []
        self.is_answering = True

    def cover(self, rule, name):
        self.asked.append(name)
        if self.is_answering:
            self.answer()
        return cover_key(rule, name)

    def answer(self, image=...):
        image = self.image if image is ... else image
        self.found.emit(cover_key(RULE, self.asked[-1]), image)


@pytest.fixture
def fetcher(monkeypatch):
    image = QImage.fromData(_png())
    fake = _Fetcher(image)
    monkeypatch.setattr(covers, "fetcher", lambda: fake)
    monkeypatch.setattr(covers, "rule_from_settings", lambda: RULE)
    return fake


@pytest.fixture
def opened(make_block, tmp_path, fetcher):  # noqa: F811
    """A block whose file is in a birthday folder, as opened from
    Favourites, paused with its cover wanted."""

    def _open(folder="Birthday", is_cover_wanted=True):
        block = make_block(bookmarks=())
        video_file = tmp_path / folder / "emma.mkv"
        video_file.parent.mkdir(exist_ok=True)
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


class TestTheCell:
    def test_shown_opened_paused_from_favourites(self, opened, fetcher):
        block = opened()

        assert block.cover.is_shown
        assert fetcher.asked == ["emma"]

    def test_gone_once_played(self, opened):
        block = opened()

        block.set_pause(False)

        assert not block.cover.is_shown
        assert not block.video_params.is_cover_wanted

    def test_not_back_when_paused_again(self, opened, fetcher):
        block = opened()
        block.set_pause(False)

        block.set_pause(True)
        fetcher.found.emit(cover_key(RULE, "emma"), fetcher.image)

        assert not block.cover.is_shown

    def test_none_for_a_file_elsewhere(self, opened, fetcher):
        block = opened(folder="Wedding")

        assert not block.cover.is_shown
        assert fetcher.asked == []

    def test_none_for_one_not_opened_so(self, opened, fetcher):
        block = opened(is_cover_wanted=False)

        assert not block.cover.is_shown

    def test_none_where_none_was_found(self, opened, fetcher):
        fetcher.image = None

        assert not opened().cover.is_shown

    def test_shown_with_the_overlay_hidden(self, opened):
        block = opened()

        block.overlay.hide()

        assert block.overlay.isVisibleTo(block)
        assert not block.overlay.control_widget.isVisibleTo(block.overlay)

    def test_the_overlay_hidden_once_played(self, opened):
        block = opened()
        block.overlay.hide()

        block.set_pause(False)

        assert not block.overlay.isVisibleTo(block)


class TestSaidMeanwhile:
    """Looking for it said on the cell while it is looked for, and not found
    said if it is not: shown with the overlay hidden too."""

    @pytest.fixture
    def looking(self, opened, fetcher, monkeypatch, tmp_path):
        monkeypatch.setattr(covers, "covers_dir", lambda: tmp_path / "kept")
        fetcher.is_answering = False
        block = opened()
        return block

    def test_looking_said(self, looking):
        assert looking.overlay.cover_note == "Looking for cover..."
        assert looking.overlay.label_cover_note.isVisibleTo(looking.overlay)

    def test_said_with_the_overlay_hidden(self, looking):
        looking.overlay.hide()

        assert looking.overlay.isVisibleTo(looking)
        assert looking.overlay.label_cover_note.isVisibleTo(looking.overlay)
        assert not looking.overlay.control_widget.isVisibleTo(looking.overlay)

    def test_gone_once_found(self, looking, fetcher):
        fetcher.answer()

        assert looking.overlay.cover_note is None
        assert looking.cover.is_shown

    def test_not_found_said_for_a_while(self, looking, fetcher):
        looking.overlay.hide()

        fetcher.answer(None)

        assert looking.overlay.cover_note == "No cover found"
        assert looking.overlay.isVisibleTo(looking)

        looking.overlay.cover_note_timer.timeout.emit()

        assert not looking.overlay.isVisibleTo(looking)

    def test_gone_once_played(self, looking):
        looking.overlay.hide()

        looking.set_pause(False)

        assert looking.overlay.cover_note is None
        assert not looking.overlay.isVisibleTo(looking)

    def test_not_said_for_one_kept(self, opened, fetcher, monkeypatch, tmp_path):
        kept = tmp_path / "kept"
        kept.mkdir()
        (kept / cover_key(RULE, "emma")).write_bytes(_png())
        monkeypatch.setattr(covers, "covers_dir", lambda: kept)
        fetcher.is_answering = False

        block = opened()

        assert block.overlay.cover_note is None


def test_a_favourite_opened_paused_wants_its_cover():
    favourite = FavouriteVideo(name="a", path=Path(__file__))

    assert favourite_as_video(favourite, is_paused=True).is_cover_wanted is True
    assert not favourite_as_video(favourite, is_paused=False).is_cover_wanted
