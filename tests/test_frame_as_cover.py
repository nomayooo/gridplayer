"""Set Current Frame as Cover, in a cell's Video menu: the frame shown now,
taken as a screenshot is, kept as the video's own cover, as one set from a
link is."""

import pytest
from PyQt6.QtGui import QColor, QImage

from gridplayer.params.actions import ACTIONS
from gridplayer.params.menu import SECTIONS
from gridplayer.params.static import VideoInitialState
from gridplayer.utils import covers, frame_covers
from gridplayer.utils.covers import CoverFetcher, CoverRule, cover_key
from gridplayer.widgets import video_block_screenshot
from tests.conftest import is_block_command
from tests.test_video_block_bookmarks import make_block  # noqa: F401 (fixture)

RULE = CoverRule("")


def _frame(width=320, height=180, color="red"):
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(QColor(color))
    return image


@pytest.fixture
def fetcher(monkeypatch, tmp_path):
    monkeypatch.setattr(covers, "covers_dir", lambda: tmp_path / "kept")
    monkeypatch.setattr(covers, "rule_from_settings", lambda: RULE)

    made = CoverFetcher()
    monkeypatch.setattr(covers, "fetcher", lambda: made)

    yield made

    made.stop()


@pytest.fixture
def cell(make_block, tmp_path, fetcher):  # noqa: F811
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


def _is(color: QColor, name: str) -> bool:
    """Near enough: a JPEG keeps colours only so far."""

    want = QColor(name)
    return all(
        abs(a - b) <= 12
        for a, b in zip(color.getRgb()[:3], want.getRgb()[:3], strict=True)
    )


def _kept():
    data = covers.kept_cover(cover_key(RULE, "sea"))
    return None if data is None else QImage.fromData(data)


class TestKept:
    def test_its_own_cover_shown_over_one_waiting(self, cell):
        block = cell()

        block.cover.set_from_frame(_frame(), None)

        kept = _kept()
        assert kept is not None
        assert kept.size() == _frame().size()
        assert block.cover.has_own_cover
        assert block.cover.is_shown
        assert block.overlay.cover_note is None

    def test_said_set_for_one_played(self, cell):
        block = cell(is_cover_wanted=False)

        block.cover.set_from_frame(_frame(), None)

        assert _kept() is not None
        assert not block.cover.is_shown
        assert block.overlay.cover_note == "Cover set"

    def test_in_place_of_one_found_before(self, cell):
        block = cell(is_cover_wanted=False)
        covers.keep_cover(cover_key(RULE, "sea"), b"not this")

        block.cover.set_from_frame(_frame(color="green"), None)

        assert _is(_kept().pixelColor(5, 5), "green")

    def test_from_the_file_vlc_wrote_and_the_file_gone(self, cell, tmp_path):
        block = cell(is_cover_wanted=False)
        folder = tmp_path / "shot"
        folder.mkdir()
        written = folder / "frame.png"
        _frame(color="blue").save(str(written))

        block.cover.set_from_frame(str(written), None)

        assert _is(_kept().pixelColor(5, 5), "blue")
        assert not written.exists()

    def test_no_wider_than_a_frame_cover(self, cell):
        block = cell(is_cover_wanted=False)
        wide = frame_covers.MAX_WIDTH * 2

        block.cover.set_from_frame(_frame(wide, wide // 2), None)

        assert _kept().width() == frame_covers.MAX_WIDTH

    @pytest.mark.parametrize("frame", [None, ""])
    def test_said_where_there_is_no_frame(self, cell, frame):
        block = cell()

        block.cover.set_from_frame(frame, None)

        assert _kept() is None
        assert block.overlay.cover_note == "No frame to set as the cover"


class _Driver:
    def __init__(self, asked):
        self._asked = asked

    def take_screenshot(self):
        self._asked.append("screenshot")


class TestTakenAsAScreenshot:
    @pytest.fixture
    def saved(self, monkeypatch):
        jobs = []

        class _Job:
            def __init__(self, source, **kwargs):
                jobs.append(source)
                self.saved = self.failed = _Signal()

            def start(self):
                pass

        class _Signal:
            def connect(self, slot):
                pass

        monkeypatch.setattr(video_block_screenshot, "ScreenshotJob", _Job)
        return jobs

    def test_the_cover_s_frame_not_saved(self, cell, saved):
        block = cell(is_cover_wanted=False)
        block.screenshot._is_for_cover.append(True)

        block.screenshot.taken(_frame(), None)

        assert saved == []
        assert _kept() is not None

    def test_each_frame_where_it_was_asked_for(self, cell, saved):
        block = cell(is_cover_wanted=False)
        first, second = _frame(color="green"), _frame(color="blue")
        block.screenshot._is_for_cover.extend([False, True])

        block.screenshot.taken(first, None)
        block.screenshot.taken(second, None)

        assert saved == [first]
        assert _is(_kept().pixelColor(5, 5), "blue")

    def test_asked_of_the_player(self, cell, mocker):
        block = cell()
        mocker.patch.object(
            type(block), "is_video_initialized", mocker.PropertyMock(return_value=True)
        )
        mocker.patch.object(
            type(block), "video_tracks", mocker.PropertyMock(return_value=[1])
        )
        # the screenshot asked of whatever plays it, and the cell's own
        # player left in place for the block to let go of
        asked = []
        own = block.video_driver
        block.video_driver = _Driver(asked)

        try:
            block.screenshot.take_for_cover()
        finally:
            block.video_driver = own
            # a block taken for one playing would be let go of as one
            mocker.stopall()

        assert asked == ["screenshot"]
        assert list(block.screenshot._is_for_cover) == [True]


class TestInTheMenu:
    def test_a_command_of_the_video_menu(self):
        action = ACTIONS["Set Current Frame as Cover"]
        video_menu = next(
            item
            for item in SECTIONS["video_active"]
            if isinstance(item, tuple) and item[0] == "Video"
        )

        assert action["func"] == ("active", "screenshot.take_for_cover")
        assert action["show_if"] == "is_active_local_file"
        assert is_block_command("screenshot.take_for_cover")
        assert (
            video_menu.index("Find Cover")
            < video_menu.index("Set Current Frame as Cover")
            < video_menu.index("New Random Frame")
        )


def test_the_frame_as_it_is_shown():
    from gridplayer.utils.screenshots import frame_image

    image = frame_image(_frame(40, 20), None)

    assert image.size() == _frame(40, 20).size()
    assert image.pixelColor(0, 0) == QColor("red")
