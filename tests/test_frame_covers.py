"""Frame covers: a frame from a random point of a video with no cover of its
own, taken by ffmpeg, kept once, and shown where a cover is: over the cell
opened paused, small in its corner while paused, and in Manage Favourites;
and another taken when asked."""

import random
import shutil
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from PyQt5.QtGui import QColor, QImage, QPainter
from PyQt5.QtWidgets import QApplication

from gridplayer.dialogs.favourites import COLUMN_COVER, ManageFavouritesDialog
from gridplayer.models.favourites import FavouriteFolder, Favourites
from gridplayer.params.actions import ACTIONS
from gridplayer.params.menu import SECTIONS
from gridplayer.params.static import FavouritesView, VideoInitialState
from gridplayer.settings import default_value
from gridplayer.utils import covers, frame_covers
from gridplayer.utils.covers import CoverRule, cover_key
from gridplayer.utils.frame_covers import (
    FrameFetcher,
    frame_key,
    grab_command,
    is_flat,
    random_point_ms,
    take_frame,
)
from gridplayer.widgets import video_block_cover
from tests.conftest import is_block_command
from tests.test_covers import RULE, _png
from tests.test_favourites import (
    _tree_item,
    _video,
    undated,  # noqa: F401 (autouse here too)
)
from tests.test_video_block_bookmarks import make_block  # noqa: F401 (fixture)

FFMPEG = shutil.which("ffmpeg")


def _jpeg(image: QImage) -> bytes:
    from PyQt5.QtCore import QBuffer, QIODevice

    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    image.save(buffer, "JPG")
    return bytes(buffer.data())


def _flat(color="black") -> QImage:
    image = QImage(64, 36, QImage.Format_RGB32)
    image.fill(QColor(color))
    return image


def _busy() -> QImage:
    """Half black, half white, with a square in it: varies plenty."""

    image = _flat("white")
    painter = QPainter(image)
    painter.fillRect(0, 0, 32, 36, QColor("black"))
    painter.fillRect(40, 10, 10, 10, QColor("red"))
    painter.end()
    return image


def _wait_for(condition, timeout=20.0):
    end = time.monotonic() + timeout
    while not condition():
        if time.monotonic() > end:
            raise AssertionError("not in time")
        QApplication.processEvents()
        time.sleep(0.01)


class TestTheSetting:
    def test_on_out_of_the_box(self):
        assert default_value("covers/random_frame") is True


class TestWhere:
    def test_between_a_tenth_and_nine_tenths(self):
        rng = random.Random(7)
        points = [random_point_ms(100_000, rng) for _ in range(500)]

        assert min(points) >= 10_000
        assert max(points) <= 90_000
        # spread over it, not always the same
        assert max(points) - min(points) > 60_000

    @pytest.mark.parametrize("length", [None, 0, -5])
    def test_the_start_for_a_length_not_known(self, length):
        assert random_point_ms(length) is None

    def test_seeked_to_before_the_input(self):
        command = grab_command(Path("ffmpeg"), Path("/v/a.mkv"), 12_345)

        assert command[command.index("-ss") + 1] == "12.345"
        assert command.index("-ss") < command.index("-i")
        assert command[command.index("-frames:v") + 1] == "1"
        assert command[-1] == "pipe:1"

    def test_not_seeked_with_no_point(self):
        assert "-ss" not in grab_command(Path("ffmpeg"), Path("/v/a.mkv"), None)


class TestKeptUnder:
    def test_its_path_in_a_folder_of_its_own(self):
        key = frame_key(Path("/v/a.mkv"))

        assert key.startswith("frames/")
        assert key == frame_key(Path("/v/a.mkv"))

    def test_another_for_a_file_of_the_same_name_elsewhere(self):
        assert frame_key(Path("/v/a.mkv")) != frame_key(Path("/w/a.mkv"))

    def test_kept_and_read_as_a_cover_is(self, monkeypatch, tmp_path):
        monkeypatch.setattr(covers, "covers_dir", lambda: tmp_path / "covers")
        key = frame_key(Path("/v/a.mkv"))

        covers.keep_cover(key, _png())

        assert covers.is_kept(key)
        assert covers.kept_cover(key) == _png()


class TestFlat:
    @pytest.mark.parametrize("color", ["black", "#202020", "white", "#3060a0"])
    def test_one_colour(self, color):
        assert is_flat(_flat(color))

    def test_not_one_that_varies(self):
        assert not is_flat(_busy())


class TestTaking:
    @pytest.fixture
    def grabs(self, monkeypatch):
        """The frames ffmpeg gives, in turn, and where it was asked for
        each."""

        given = []
        asked = []

        monkeypatch.setattr(frame_covers, "length_ms_of", lambda *_: 60_000)

        def grab_at(_ffmpeg, _source, at_ms):
            asked.append(at_ms)
            return given.pop(0) if given else None

        monkeypatch.setattr(frame_covers, "grab_at", grab_at)

        return given, asked

    def test_the_first_that_is_not_flat(self, grabs):
        given, asked = grabs
        busy = _jpeg(_busy())
        given.extend([_jpeg(_flat()), busy, _jpeg(_flat("white"))])

        assert take_frame(Path("ffmpeg"), Path("a.mkv")) == busy
        assert len(asked) == 2
        assert all(6_000 <= at <= 54_000 for at in asked)

    def test_the_one_that_varies_most_where_all_are_flat(self, grabs):
        given, asked = grabs
        grey = _flat("#404040")
        painter = QPainter(grey)
        painter.fillRect(0, 0, 4, 4, QColor("#4c4c4c"))
        painter.end()
        least_flat = _jpeg(grey)
        given.extend([_jpeg(_flat()), least_flat, _jpeg(_flat("#404040"))])

        assert take_frame(Path("ffmpeg"), Path("a.mkv")) == least_flat
        assert len(asked) == frame_covers.TRIES

    def test_none_where_none_came(self, grabs):
        assert take_frame(Path("ffmpeg"), Path("a.mkv")) is None

    def test_the_start_once_for_a_length_not_known(self, grabs, monkeypatch):
        given, asked = grabs
        monkeypatch.setattr(frame_covers, "length_ms_of", lambda *_: None)
        given.append(_jpeg(_flat()))

        assert take_frame(Path("ffmpeg"), Path("a.mkv")) is not None
        assert asked == [None]


@pytest.fixture(scope="module")
def clip(tmp_path_factory):
    path = tmp_path_factory.mktemp("clip") / "clip.mp4"
    subprocess.run(
        [
            FFMPEG,
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=1920x1080:rate=10:duration=6",
            "-pix_fmt",
            "yuv420p",
            str(path),
        ],
        check=True,
    )
    return path


@pytest.mark.skipif(FFMPEG is None, reason="no ffmpeg")
class TestByFfmpeg:
    def test_its_length(self, clip):
        length = frame_covers.length_ms_of(Path(FFMPEG), clip)

        assert length is not None
        assert abs(length - 6_000) < 300

    def test_a_frame_from_it_no_wider_than_kept(self, clip):
        data = take_frame(Path(FFMPEG), clip)

        image = QImage.fromData(data)
        assert not image.isNull()
        assert image.width() == frame_covers.MAX_WIDTH
        assert image.height() == 720
        assert not is_flat(image)

    def test_none_from_one_that_is_not_a_video(self, tmp_path):
        bad = tmp_path / "bad.mp4"
        bad.write_bytes(b"not a video")

        assert take_frame(Path(FFMPEG), bad) is None


class TestTheFetcher:
    @pytest.fixture
    def fetcher(self, monkeypatch, tmp_path):
        monkeypatch.setattr(covers, "covers_dir", lambda: tmp_path / "covers")

        taken = []

        def take(_ffmpeg, path):
            taken.append(path)
            return _jpeg(_busy()) if "good" in path.name else None

        monkeypatch.setattr(frame_covers, "take_frame", take)
        monkeypatch.setattr(frame_covers._Ffmpeg, "path", lambda _self: Path("ff"))

        fetcher = FrameFetcher()
        came = []
        fetcher.found.connect(lambda key, image: came.append((key, image)))

        yield SimpleNamespace(fetcher=fetcher, came=came, taken=taken)

        fetcher.stop()

    def _file(self, tmp_path, name):
        path = tmp_path / name
        path.touch()
        return path

    def test_taken_and_kept(self, fetcher, tmp_path):
        path = self._file(tmp_path, "good.mkv")

        key = fetcher.fetcher.frame(path)
        _wait_for(lambda: fetcher.came)

        assert fetcher.came[0][0] == key
        assert not fetcher.came[0][1].isNull()
        assert covers.is_kept(key)

    def test_kept_comes_at_once_not_taken_again(self, fetcher, tmp_path):
        path = self._file(tmp_path, "good.mkv")
        covers.keep_cover(frame_key(path), _png())

        key = fetcher.fetcher.frame(path)

        assert [k for k, _ in fetcher.came] == [key]
        assert fetcher.taken == []

    def test_again_taken_anew(self, fetcher, tmp_path):
        path = self._file(tmp_path, "good.mkv")
        covers.keep_cover(frame_key(path), _png())

        fetcher.fetcher.frame(path, is_again=True)
        _wait_for(lambda: fetcher.came)

        assert fetcher.taken == [path]
        assert covers.kept_cover(frame_key(path)) != _png()

    def test_none_where_none_could_be_and_not_tried_again(self, fetcher, tmp_path):
        path = self._file(tmp_path, "bad.mkv")

        key = fetcher.fetcher.frame(path)
        _wait_for(lambda: fetcher.came)
        fetcher.fetcher.frame(path)

        assert fetcher.came == [(key, None), (key, None)]
        assert fetcher.taken == [path]
        assert not covers.is_kept(key)

    def test_not_for_a_file_that_is_not_there(self, fetcher, tmp_path):
        fetcher.fetcher.frame(tmp_path / "good-gone.mkv")
        _wait_for(lambda: fetcher.came)

        assert fetcher.came[0][1] is None
        assert fetcher.taken == []


class TestFfmpegHad:
    def test_fetched_once_on_windows(self, monkeypatch, tmp_path):
        from gridplayer.utils import ffmpeg_tool

        monkeypatch.setattr(ffmpeg_tool, "find_ffmpeg", lambda _d: None)
        monkeypatch.setattr(ffmpeg_tool, "can_fetch", lambda: True)
        fetched = []
        monkeypatch.setattr(
            frame_covers._Ffmpeg,
            "_fetched",
            staticmethod(lambda d: fetched.append(d) or None),
        )
        had = frame_covers._Ffmpeg()

        assert had.path() is None
        assert had.path() is None
        assert len(fetched) == 1

    def test_not_fetched_elsewhere(self, monkeypatch):
        from gridplayer.utils import ffmpeg_tool

        monkeypatch.setattr(ffmpeg_tool, "find_ffmpeg", lambda _d: None)
        monkeypatch.setattr(ffmpeg_tool, "can_fetch", lambda: False)
        monkeypatch.setattr(frame_covers._Ffmpeg, "_fetched", staticmethod(pytest.fail))

        assert frame_covers._Ffmpeg().path() is None


# the cell


@pytest.fixture
def frames_wanted(monkeypatch):
    values = {
        "covers/random_frame": True,
        "covers/paused_thumbnail": True,
        "covers/thumbnail_corner": default_value("covers/thumbnail_corner"),
        "covers/thumbnail_size": 30,
    }
    monkeypatch.setattr(
        video_block_cover, "Settings", lambda: SimpleNamespace(get=values.get)
    )
    return values


@pytest.fixture
def cover_fetcher(monkeypatch):
    from tests.test_covers import _Fetcher

    fake = _Fetcher(None)
    monkeypatch.setattr(covers, "fetcher", lambda: fake)
    return fake


@pytest.fixture
def opened(make_block, tmp_path, monkeypatch, cover_fetcher, frames_wanted):  # noqa: F811
    """A block, as opened paused from Favourites with its cover wanted,
    whose file is in a folder of that name."""

    monkeypatch.setattr(covers, "covers_dir", lambda: tmp_path / "kept")
    monkeypatch.setattr(covers, "rule_from_settings", lambda: RULE)

    def _open(folder="Holiday", is_cover_wanted=True):
        block = make_block(bookmarks=())
        video_file = tmp_path / folder / "sea.mkv"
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


def _played_then_paused(block):
    block.playback_status_changed(False)
    block.playback_status_changed(True)


class TestTheCell:
    def test_none_taken_by_itself(self, opened, frame_fetcher, cover_fetcher):
        block = opened()

        assert frame_fetcher.asked == []
        assert cover_fetcher.asked == []
        assert not block.cover.is_shown
        assert block.overlay.cover_note is None

    def test_the_one_kept_shown(self, opened, tmp_path):
        covers.keep_cover(frame_key(tmp_path / "Holiday" / "sea.mkv"), _png())

        block = opened()

        assert block.cover.is_shown
        assert block.overlay.cover_note is None

    def test_the_one_kept_shown_for_one_looked_for_and_not_found(
        self, opened, frame_fetcher, cover_fetcher, tmp_path
    ):
        covers.keep_cover(frame_key(tmp_path / "Birthday" / "sea.mkv"), _png())
        cover_fetcher.is_answering = False
        block = opened(folder="Birthday")

        assert not block.cover.is_shown

        cover_fetcher.answer(None)

        assert block.cover.is_shown
        assert block.overlay.cover_note is None
        assert frame_fetcher.asked == []

    def test_not_found_said_with_none_kept(self, opened, frame_fetcher, cover_fetcher):
        cover_fetcher.is_answering = False
        block = opened(folder="Birthday")

        cover_fetcher.answer(None)

        assert block.overlay.cover_note == "No cover found"
        assert frame_fetcher.asked == []

    def test_its_own_cover_rather(self, opened, cover_fetcher, tmp_path):
        covers.keep_cover(frame_key(tmp_path / "Birthday" / "sea.mkv"), _png())
        cover_fetcher.image = QImage.fromData(_png("blue"))

        block = opened(folder="Birthday")

        assert block.cover.is_shown
        assert block.cover._frame_key is None

    def test_none_shown_when_switched_off(self, opened, frames_wanted, tmp_path):
        frames_wanted["covers/random_frame"] = False
        covers.keep_cover(frame_key(tmp_path / "Holiday" / "sea.mkv"), _png())

        block = opened()

        assert not block.cover.is_shown

    def test_none_for_one_not_opened_with_a_cover(self, opened, tmp_path):
        covers.keep_cover(frame_key(tmp_path / "Holiday" / "sea.mkv"), _png())

        block = opened(is_cover_wanted=False)

        assert not block.cover.is_shown

    def test_gone_once_played(self, opened, tmp_path):
        covers.keep_cover(frame_key(tmp_path / "Holiday" / "sea.mkv"), _png())
        block = opened()

        block.set_pause(False)

        assert not block.cover.is_shown


class TestANewOne:
    def test_taken_and_shown_for_one_with_none(self, opened, frame_fetcher):
        block = opened()
        uri = block.video_params.uri

        block.cover.new_frame()

        assert frame_fetcher.asked == [(uri, True)]
        assert block.overlay.cover_note == "Taking a new frame..."

        frame_fetcher.answer(uri, QImage.fromData(_png()))

        assert block.cover.is_shown
        assert block.overlay.cover_note is None

    def test_said_when_none_could_be_taken(self, opened, frame_fetcher):
        block = opened()

        block.cover.new_frame()
        frame_fetcher.answer(block.video_params.uri, None)

        assert not block.cover.is_shown
        assert block.overlay.cover_note == "No frame could be taken"

    def test_asked_again_and_shown_in_place_of_the_one_before(
        self, opened, frame_fetcher, tmp_path
    ):
        covers.keep_cover(frame_key(tmp_path / "Holiday" / "sea.mkv"), _png())
        block = opened()
        uri = block.video_params.uri

        block.cover.new_frame()

        assert frame_fetcher.asked == [(uri, True)]
        assert block.overlay.cover_note == "Taking a new frame..."

        frame_fetcher.answer(uri, QImage.fromData(_png("green")))

        assert block.cover.is_shown
        assert block.overlay.cover_note is None

    def test_said_kept_once_played(self, opened, frame_fetcher, tmp_path):
        block = opened()
        uri = block.video_params.uri
        block.set_pause(False)
        _played_then_paused(block)

        block.cover.new_frame()
        covers.keep_cover(frame_key(uri), _png("green", size=(40, 60)))
        frame_fetcher.answer(uri, QImage.fromData(_png("green")))

        assert not block.cover.is_shown
        assert block.overlay.cover_note == "New frame kept"
        # shown small, as its cover is, while paused
        assert block.cover.is_thumbnail_shown

    def test_is_a_command_of_the_cell(self):
        action = ACTIONS["New Random Frame"]

        assert action["func"] == ("active", "cover.new_frame")
        assert is_block_command("cover.new_frame")

    def test_in_the_video_menu(self):
        video_menu = next(
            item
            for item in SECTIONS["video_active"]
            if isinstance(item, tuple) and item[0] == "Video"
        )

        assert "New Random Frame" in video_menu


class TestSmallWhilePaused:
    def test_the_frame_kept_for_one_with_no_cover(self, opened, frame_fetcher):
        block = opened(is_cover_wanted=False)
        covers.keep_cover(frame_key(block.video_params.uri), _png(size=(40, 60)))

        _played_then_paused(block)

        assert block.cover.is_thumbnail_shown

    def test_none_taken_for_it(self, opened, frame_fetcher):
        block = opened(is_cover_wanted=False)

        _played_then_paused(block)

        assert not block.cover.is_thumbnail_shown
        assert frame_fetcher.asked == []

    def test_its_own_cover_rather(self, opened, frame_fetcher):
        block = opened(is_cover_wanted=False)
        uri = block.video_params.uri
        covers.keep_cover(frame_key(uri), _png("green", size=(40, 60)))
        covers.keep_cover(cover_key(RULE, uri.stem), _png("red", size=(40, 60)))

        _played_then_paused(block)

        assert block.cover._thumbnail_key == cover_key(RULE, uri.stem)

    def test_not_when_switched_off(self, opened, frame_fetcher, frames_wanted):
        frames_wanted["covers/random_frame"] = False
        block = opened(is_cover_wanted=False)
        covers.keep_cover(frame_key(block.video_params.uri), _png(size=(40, 60)))

        _played_then_paused(block)

        assert not block.cover.is_thumbnail_shown


class TestTheMenuItem:
    def test_for_one_with_no_cover_of_its_own(self, opened):
        block = opened(is_cover_wanted=False)

        assert block.cover.is_frame_wanted
        assert not block.cover.has_own_cover

    def test_not_for_one_with_a_cover(self, opened):
        block = opened(is_cover_wanted=False)
        covers.keep_cover(cover_key(RULE, block.video_params.uri.stem), _png())

        assert block.cover.has_own_cover


# Manage Favourites

HOLIDAY = Path("/mnt/a/Holiday")

NO_PATTERN = CoverRule("", sources=RULE.sources)
WITH_PATTERN = CoverRule("holiday", sources=RULE.sources)


def _favourites():
    """sea, with a cover of its own; a folder of sun and sand, with none."""

    return Favourites(
        [
            _video("Sea", path=HOLIDAY / "sea.mp4"),
            FavouriteFolder(
                name="Beach",
                items=[
                    _video("Sun", path=HOLIDAY / "sun.mp4"),
                    _video("Sand", path=HOLIDAY / "sand.mp4"),
                ],
            ),
        ]
    )


@pytest.fixture
def site(monkeypatch):
    """The cover searches, answered when told to."""

    from tests.test_favourites_covers import _Fetcher

    fake = _Fetcher()
    monkeypatch.setattr(covers, "fetcher", lambda: fake)
    return fake


@pytest.fixture
def make_dialog(monkeypatch, tmp_path, frame_fetcher, site):
    folder = tmp_path / "covers"
    monkeypatch.setattr(covers, "covers_dir", lambda: folder)
    monkeypatch.setattr(frame_covers, "is_on", lambda: True)

    def make(rule=NO_PATTERN):
        monkeypatch.setattr(covers, "rule_from_settings", lambda: rule)
        covers.keep_cover(cover_key(rule, "sea"), _png())
        return ManageFavouritesDialog(_favourites())

    return make


@pytest.fixture
def favourites_dialog(make_dialog):
    # a site to look on, but not which videos to look for
    return make_dialog()


def _answer_all(frame_fetcher, color="green"):
    for path, _ in list(frame_fetcher.asked):
        covers.keep_cover(frame_key(path), _png(color, size=(40, 30)))
        frame_fetcher.answer(path, QImage.fromData(_png(color)))


def _asked(frame_fetcher):
    return sorted((path.name, again) for path, again in frame_fetcher.asked)


class TestNotOnOpening:
    def test_none_taken(self, favourites_dialog, frame_fetcher):
        assert frame_fetcher.asked == []

    def test_the_column_shown_for_them(self, favourites_dialog):
        assert not favourites_dialog.tree.isColumnHidden(COLUMN_COVER)
        # outside the pattern: said once it has one, as with covers
        assert _tree_item(favourites_dialog, 1, 0).text(COLUMN_COVER) == ""

    def test_those_kept_shown(self, make_dialog):
        covers.keep_cover(frame_key(HOLIDAY / "sun.mp4"), _png())

        dialog = make_dialog()

        assert _tree_item(dialog, 1, 0).text(COLUMN_COVER) == "Random frame"


class TestFindingAllMissing:
    def test_frames_taken_of_those_not_looked_for(
        self, favourites_dialog, frame_fetcher, site
    ):
        button = favourites_dialog.find_missing_button
        assert button.isEnabled()

        button.click()

        assert site.asked == []
        assert _asked(frame_fetcher) == [("sand.mp4", False), ("sun.mp4", False)]
        assert favourites_dialog.covers.is_looking
        assert favourites_dialog.covers_progress.text() == (
            "Looking for covers: 0 of 2"
        )
        assert _tree_item(favourites_dialog, 1, 0).text(COLUMN_COVER) == (
            "Taking a frame..."
        )
        assert favourites_dialog.covers.is_looking_for(
            _tree_item(favourites_dialog, 1, 0)
        )

    def test_said_once_taken(self, favourites_dialog, frame_fetcher):
        favourites_dialog.find_missing_button.click()

        _answer_all(frame_fetcher)

        assert not favourites_dialog.covers.is_looking
        assert _tree_item(favourites_dialog, 1, 0).text(COLUMN_COVER) == (
            "Random frame"
        )
        assert favourites_dialog.covers_progress.text() == (
            "Random frames taken: 2 of 2"
        )
        # none missing now
        assert not favourites_dialog.find_missing_button.isEnabled()

    def test_not_taken_again_once_kept(self, make_dialog, frame_fetcher):
        covers.keep_cover(frame_key(HOLIDAY / "sun.mp4"), _png())
        dialog = make_dialog()

        dialog.find_missing_button.click()

        assert _asked(frame_fetcher) == [("sand.mp4", False)]

    def test_covers_looked_for_first(self, make_dialog, frame_fetcher, site):
        dialog = make_dialog(WITH_PATTERN)

        dialog.find_missing_button.click()

        assert sorted(name for name, _ in site.asked) == ["sand", "sun"]
        assert frame_fetcher.asked == []

        site.answer("sun", False)

        assert _asked(frame_fetcher) == [("sun.mp4", False)]

        covers.keep_cover(cover_key(WITH_PATTERN, "sand"), _png())
        site.answer("sand", True)

        assert _asked(frame_fetcher) == [("sun.mp4", False)]
        assert dialog.covers.is_looking

        _answer_all(frame_fetcher)

        assert dialog.covers_progress.text() == (
            "Covers found: 1 of 2; Random frames taken: 1 of 1"
        )

    def test_stopped(self, favourites_dialog, frame_fetcher):
        favourites_dialog.find_missing_button.click()

        favourites_dialog.stop_covers_button.click()

        assert frame_fetcher.asked == []
        assert not favourites_dialog.covers.is_looking
        # outside the pattern: said once it has one, as with covers
        assert _tree_item(favourites_dialog, 1, 0).text(COLUMN_COVER) == ""


class TestFindingThoseSelected:
    def test_looked_for_then_framed(self, favourites_dialog, frame_fetcher, site):
        _tree_item(favourites_dialog, 1).setSelected(True)

        favourites_dialog.find_cover_button.click()

        assert sorted(name for name, _ in site.asked) == [
            ("sand"),
            ("sun"),
        ]
        assert frame_fetcher.asked == []

        site.answer("sun", False)
        site.answer("sand", False)

        assert _asked(frame_fetcher) == [("sand.mp4", False), ("sun.mp4", False)]

    def test_framed_with_no_sites(self, make_dialog, frame_fetcher, site):
        dialog = make_dialog(CoverRule(""))
        _tree_item(dialog, 1).setSelected(True)

        assert dialog.find_cover_button.isEnabled()
        dialog.find_cover_button.click()

        assert site.asked == []
        # sea's own cover is not one there are sites for: framed too
        assert _asked(frame_fetcher) == [("sand.mp4", False), ("sun.mp4", False)]

    def test_none_for_one_with_its_own_cover(
        self, favourites_dialog, frame_fetcher, site
    ):
        _tree_item(favourites_dialog, 0).setSelected(True)

        favourites_dialog.find_cover_button.click()
        site.answer("sea", False)

        assert frame_fetcher.asked == []


class TestShown:
    def test_drawn_in_the_covers(self, favourites_dialog, frame_fetcher):
        favourites_dialog.show_view(FavouritesView.COVERS)
        favourites_dialog.gallery.enter(_tree_item(favourites_dialog, 1))

        favourites_dialog.find_missing_button.click()
        _answer_all(frame_fetcher)

        sun = _tree_item(favourites_dialog, 1, 0)
        assert favourites_dialog.covers.shown_key(sun) == frame_key(HOLIDAY / "sun.mp4")
        drawn = favourites_dialog.gallery._drawn_with[id(sun)]
        assert drawn == (frame_key(HOLIDAY / "sun.mp4"), False)

    def test_the_cover_beside_the_preview(self, favourites_dialog, frame_fetcher):
        favourites_dialog.find_missing_button.click()
        _answer_all(frame_fetcher)

        assert favourites_dialog.covers.kept_picture(
            _tree_item(favourites_dialog, 1, 1)
        )


class TestANewOneInFavourites:
    def test_for_those_selected(self, favourites_dialog, frame_fetcher):
        button = favourites_dialog.new_frame_button

        _tree_item(favourites_dialog, 0).setSelected(True)
        assert not button.isEnabled()

        _tree_item(favourites_dialog, 0).setSelected(False)
        _tree_item(favourites_dialog, 1).setSelected(True)
        assert button.isEnabled()

        button.click()

        assert _asked(frame_fetcher) == [("sand.mp4", True), ("sun.mp4", True)]


def test_none_when_switched_off(monkeypatch, tmp_path, frame_fetcher, site):
    monkeypatch.setattr(covers, "covers_dir", lambda: tmp_path / "covers")
    monkeypatch.setattr(covers, "rule_from_settings", lambda: CoverRule(""))
    monkeypatch.setattr(frame_covers, "is_on", lambda: False)

    dialog = ManageFavouritesDialog(_favourites())

    assert dialog.tree.isColumnHidden(COLUMN_COVER)
    assert dialog.new_frame_button.isHidden()
    assert not dialog.find_missing_button.isEnabled()
