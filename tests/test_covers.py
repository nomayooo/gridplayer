"""Covers: which files have one, the search asked, the picture's link on the
page that comes back, kept once found; and the cell showing it, opened
paused from Favourites or a playlist, until it is first played."""

import threading
from pathlib import Path

import pytest
from PyQt6.QtCore import QBuffer, QIODevice, QObject, pyqtSignal
from PyQt6.QtGui import QColor, QImage

from gridplayer.models.cover_sources import CoverSource
from gridplayer.models.favourites import FavouriteVideo
from gridplayer.params.static import VideoInitialState
from gridplayer.player.managers.add_videos import favourite_as_video
from gridplayer.utils import covers
from gridplayer.utils.covers import (
    CoverFetcher,
    CoverRule,
    cover_key,
    cover_link_in,
    find_cover,
    is_matching,
    search_url_for,
)
from gridplayer.widgets import video_block_cover
from tests.test_video_block_bookmarks import make_block  # noqa: F401 (fixture)

RULE = CoverRule(
    pattern="birthday",
    sources=(
        CoverSource(
            search_url="https://covers.example/search?q=",
            selector="div.result img",
        ),
    ),
)


def _png(color="red", size=(8, 8)) -> bytes:
    image = QImage(*size, QImage.Format.Format_RGB32)
    image.fill(QColor(color))
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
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

    def test_or_in_place_of_name_in_the_path(self):
        assert (
            search_url_for("https://s.example/find/{name}/covers", "a b/c")
            == "https://s.example/find/a%20b%2Fc/covers"
        )

    def test_or_in_place_of_name_in_the_query(self):
        assert (
            search_url_for("https://s.example/find?q={name}&kind=covers", "a b")
            == "https://s.example/find?q=a+b&kind=covers"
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


class _Client:
    """Pages and pictures, as a site would answer."""

    def __init__(self, answers):
        self.answers = answers
        self.asked = []

    def _answer(self, url):
        from gridplayer.utils.covers import Fetched

        self.asked.append(url)
        data = self.answers.get(url)
        return Fetched(status=200, data=data) if data else Fetched(status=404)

    def page(self, url):
        return self._answer(url)

    def get(self, url, _limit):
        return self._answer(url)


class TestFindingOne:
    @pytest.fixture
    def site(self, monkeypatch, tmp_path):
        monkeypatch.setattr(covers, "covers_dir", lambda: tmp_path / "covers")
        return _Client(
            {
                "https://covers.example/search?q=emma": (
                    b'<div class="result"><img src="/c/emma.png"></div>'
                ),
                "https://covers.example/c/emma.png": _png(),
            }
        )

    def test_searched_fetched_and_kept(self, site, tmp_path):
        data = find_cover(RULE, "emma", client=site)

        assert not QImage.fromData(data).isNull()
        assert site.asked == [
            "https://covers.example/search?q=emma",
            "https://covers.example/c/emma.png",
        ]
        assert (tmp_path / "covers" / cover_key(RULE, "emma")).read_bytes() == data

    def test_kept_not_fetched_again(self, site):
        find_cover(RULE, "emma", client=site)
        site.asked.clear()

        assert find_cover(RULE, "emma", client=site) is not None
        assert site.asked == []

    def test_none_for_none_on_the_page(self, site, tmp_path):
        assert find_cover(RULE, "nobody", client=site) is None
        assert not (tmp_path / "covers").exists()


class TestKeptWhileOthersAreSearched:
    """A cover kept comes at once, even with both lookups taken by searches
    that take their time: as when a playlist is opened again, its other
    videos never having had one found."""

    @pytest.fixture
    def busy(self, monkeypatch, tmp_path):
        monkeypatch.setattr(covers, "covers_dir", lambda: tmp_path / "covers")

        searched = []
        gate = threading.Event()

        def look_for(rule, name, client=None, is_again=False):
            searched.append((name, is_again))
            gate.wait(5)
            return None, False

        monkeypatch.setattr(covers, "look_for_cover", look_for)

        fetcher = CoverFetcher()
        came = []
        fetcher.found.connect(lambda key, image: came.append(("found", key, image)))
        fetcher.searched.connect(lambda key, is_new: came.append(("searched", key)))

        # both lookups taken
        for name in ("zoe", "mia"):
            fetcher.cover(RULE, name)

        yield fetcher, searched, came

        gate.set()
        fetcher.stop()

    def _keep(self, tmp_path, name, data):
        folder = tmp_path / "covers"
        folder.mkdir(exist_ok=True)
        (folder / cover_key(RULE, name)).write_bytes(data)

    def test_come_at_once(self, busy, tmp_path):
        fetcher, searched, came = busy
        self._keep(tmp_path, "emma", _png())

        key = fetcher.cover(RULE, "emma")

        assert [(what, k) for what, k, *_ in came] == [
            ("found", key),
            ("searched", key),
        ]
        assert not came[0][2].isNull()
        assert not fetcher.is_asked(key)
        assert ("emma", False) not in searched

    def test_again_at_once(self, busy, tmp_path):
        fetcher, _, came = busy
        self._keep(tmp_path, "emma", _png())
        fetcher.cover(RULE, "emma")
        came.clear()

        key = fetcher.cover(RULE, "emma")

        assert [what for what, *_ in came] == ["found"]
        assert came[0][1] == key

    def test_searched_when_asked_to(self, busy, tmp_path):
        fetcher, _, came = busy
        self._keep(tmp_path, "emma", _png())

        key = fetcher.cover(RULE, "emma", is_again=True)

        assert came == []
        assert fetcher.is_asked(key)

    def test_searched_if_not_a_picture(self, busy, tmp_path):
        fetcher, _, came = busy
        self._keep(tmp_path, "emma", b"not a picture")

        key = fetcher.cover(RULE, "emma")

        assert came == []
        assert fetcher.is_asked(key)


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

    def test_one_kept_shown_for_a_file_elsewhere(
        self, opened, fetcher, monkeypatch, tmp_path
    ):
        """Found from Manage Favourites, which looks for any picked."""

        kept = tmp_path / "kept"
        kept.mkdir()
        monkeypatch.setattr(covers, "covers_dir", lambda: kept)
        (kept / cover_key(RULE, "emma")).write_bytes(_png())

        block = opened(folder="Wedding")

        assert block.cover.is_shown
        assert block.overlay.cover_note is None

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

    def test_not_found_said_for_a_while(self, looking, fetcher, monkeypatch):
        # with frames wanted, a frame is taken instead (test_frame_covers)
        monkeypatch.setattr(video_block_cover.CoverControl, "is_frame_wanted", False)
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


class TestTheCheckup:
    """Test cover search in the Settings: each step, and which gives way."""

    @pytest.fixture
    def site(self, tmp_path, serving):
        from functools import partial
        from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

        class Quiet(SimpleHTTPRequestHandler):
            def log_message(self, *args):
                pass

        root = tmp_path / "site"
        (root / "search").mkdir(parents=True)
        (root / "search" / "emma.html").write_text(
            '<div class="result"><a href="/page"><img src="/c/emma.png"></a></div>'
        )
        (root / "search" / "page.html").write_text('<div class="result">no</div>')
        (root / "c").mkdir()
        (root / "c" / "emma.png").write_bytes(_png())
        (root / "page").write_text("<html>not a picture</html>")

        server = serving(
            ThreadingHTTPServer(("127.0.0.1", 0), partial(Quiet, directory=str(root)))
        )
        return f"http://127.0.0.1:{server.server_address[1]}"

    @staticmethod
    def _run(site, name="emma", selector="div.result img", url=None):
        from gridplayer.utils.covers_checkup import CoverCheckup

        rule = CoverRule(
            pattern="x",
            sources=(
                CoverSource(
                    search_url=url or f"{site}/search/{{name}}.html",
                    selector=selector,
                ),
            ),
        )
        checkup = CoverCheckup(rule, name)
        return [check.run() for check in checkup.checks]

    def test_a_picture_found(self, site):
        results = self._run(site)

        assert [r.status.value for r in results] == ["passed"] * 4
        assert results[2].summary == f"{site}/c/emma.png"
        assert results[3].summary == "Found a 8 x 8 picture (1 KB)"
        # shown in the checkup window
        assert not QImage.fromData(results[3].picture).isNull()
        assert all(r.picture is None for r in results[:3])

    def test_nothing_kept(self, site, monkeypatch, tmp_path):
        monkeypatch.setattr(covers, "covers_dir", lambda: tmp_path / "kept")

        self._run(site)

        assert not (tmp_path / "kept").exists()

    def test_settings_missing(self, site):
        results = self._run(site, selector=" ")

        assert results[0].status.value == "failed"
        assert "CSS selector" in results[0].summary
        # no site to try
        assert results[1:] == []

    def test_no_page(self, site):
        results = self._run(site, name="nobody")

        assert results[1].status.value == "failed"
        assert "404" in results[1].summary

    def test_nothing_matches(self, site):
        results = self._run(site, name="page")

        assert results[2].status.value == "failed"
        assert results[2].summary == "Nothing on the page matches div.result img"
        assert results[2].hint

    def test_a_selector_not_valid(self, site):
        results = self._run(site, selector="img[[")

        assert results[2].status.value == "failed"
        assert "isn't valid" in results[2].summary

    def test_the_picture_shown_under_its_step(self, site):
        from gridplayer.dialogs.checkup import CheckRow

        row = CheckRow("Cover picture")
        row.set_result(self._run(site)[3])

        assert not row.picture.isHidden()
        assert row.picture.pixmap().size().width() == 8

    def test_a_large_one_shown_smaller(self):
        from gridplayer.dialogs.checkup import PICTURE_MAX, CheckRow
        from gridplayer.utils.checkup import CheckResult, CheckStatus

        image = QImage(1200, 600, QImage.Format.Format_RGB32)
        image.fill(QColor("blue"))
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        image.save(buffer, "PNG")

        row = CheckRow("Cover picture")
        row.set_result(
            CheckResult(CheckStatus.PASSED, "", picture=bytes(buffer.data()))
        )

        assert row.picture.pixmap().width() == PICTURE_MAX[0]

    def test_no_picture_for_a_step_without_one(self, site):
        from gridplayer.dialogs.checkup import CheckRow

        row = CheckRow("Search page")
        row.set_result(self._run(site)[1])

        assert row.picture.isHidden()

    def test_a_link_to_a_page_not_a_picture(self, site):
        results = self._run(site, selector="div.result a")

        assert results[3].status.value == "failed"
        assert results[3].summary == "What it links to isn't a picture"

    def test_a_site_not_there(self):
        results = self._run("", url="http://127.0.0.1:9/search?q=")

        assert results[1].status.value == "failed"
        assert results[1].summary.startswith("Couldn't fetch the page")
