"""A video's cover shown small in a corner of its cell while it is paused,
once the whole cover has gone: where and how large, as the settings say,
and gone again while it plays."""

from types import SimpleNamespace

import pytest
from PyQt6.QtCore import QRect, QSize
from PyQt6.QtGui import QImage

from gridplayer.params.static import CellCorner
from gridplayer.utils import covers
from gridplayer.utils.covers import cover_key
from gridplayer.widgets import video_block_cover
from gridplayer.widgets.video_overlay import THUMBNAIL_MARGIN
from tests.test_covers import RULE, _png
from tests.test_video_block_bookmarks import make_block  # noqa: F401 (fixture)


@pytest.fixture
def settings(monkeypatch):
    values = {
        "covers/paused_thumbnail": True,
        "covers/thumbnail_corner": CellCorner.TOP_RIGHT,
        "covers/thumbnail_size": 30,
    }
    monkeypatch.setattr(
        video_block_cover, "Settings", lambda: SimpleNamespace(get=values.get)
    )
    return values


@pytest.fixture
def kept(monkeypatch, tmp_path):
    folder = tmp_path / "covers"
    folder.mkdir()
    monkeypatch.setattr(covers, "covers_dir", lambda: folder)
    monkeypatch.setattr(covers, "rule_from_settings", lambda: RULE)

    def keep(name="movie"):
        # tall, as a cover is
        (folder / cover_key(RULE, name)).write_bytes(_png(size=(40, 60)))

    return keep


@pytest.fixture
def block(make_block, settings, kept):  # noqa: F811
    kept()
    block = make_block(bookmarks=())
    block.resize(400, 300)
    block.overlay.resize(400, 300)
    return block


def _played_then_paused(block):
    block.playback_status_changed(False)
    block.playback_status_changed(True)


class TestShown:
    def test_while_paused(self, block):
        _played_then_paused(block)

        assert block.cover.is_thumbnail_shown

    def test_gone_while_playing(self, block):
        _played_then_paused(block)

        block.playback_status_changed(False)

        assert not block.cover.is_thumbnail_shown

    def test_held_up_with_the_overlay_hidden(self, block):
        _played_then_paused(block)

        block.overlay.hide()

        assert block.overlay.isVisibleTo(block.overlay.parentWidget())

    def test_not_with_the_whole_cover_wanted(self, block):
        block.video_params.is_cover_wanted = True

        block.playback_status_changed(True)

        assert not block.cover.is_thumbnail_shown

    def test_not_for_one_with_no_cover(self, make_block, settings, kept):  # noqa: F811
        block = make_block(bookmarks=())

        _played_then_paused(block)

        assert not block.cover.is_thumbnail_shown

    def test_not_when_switched_off(self, block, settings):
        settings["covers/paused_thumbnail"] = False

        _played_then_paused(block)

        assert not block.cover.is_thumbnail_shown

    def test_gone_for_another_file(self, block, tmp_path):
        _played_then_paused(block)
        other = tmp_path / "other.mkv"
        other.touch()

        block.set_video(block.video_params.model_copy(update={"uri": other}))

        assert not block.cover.is_thumbnail_shown


class TestWhereAndHowLarge:
    def _rect(self, block) -> QRect:
        return block.overlay.cover_thumbnail_rect()

    def test_top_right_by_default(self, block):
        _played_then_paused(block)
        rect = self._rect(block)

        assert rect.top() == THUMBNAIL_MARGIN
        assert rect.right() == 400 - THUMBNAIL_MARGIN - 1

    @pytest.mark.parametrize(
        ("corner", "is_left", "is_top"),
        [
            (CellCorner.TOP_LEFT, True, True),
            (CellCorner.BOTTOM_LEFT, True, False),
            (CellCorner.BOTTOM_RIGHT, False, False),
        ],
    )
    def test_in_the_corner_set(self, block, settings, corner, is_left, is_top):
        settings["covers/thumbnail_corner"] = corner
        _played_then_paused(block)
        rect = self._rect(block)

        if is_left:
            assert rect.left() == THUMBNAIL_MARGIN
        else:
            assert rect.right() == 400 - THUMBNAIL_MARGIN - 1
        if is_top:
            assert rect.top() == THUMBNAIL_MARGIN
        else:
            assert rect.bottom() == 300 - THUMBNAIL_MARGIN - 1

    def test_as_tall_as_the_share_set(self, block, settings):
        settings["covers/thumbnail_size"] = 50
        _played_then_paused(block)

        # 50% of 300, less the margin; its width as the picture's shape has it
        assert self._rect(block).size() == QSize(94, 142)

    def test_a_wide_one_kept_within_the_cell_s_width(self, block, settings, kept):
        image = QImage.fromData(_png(size=(400, 40)))
        settings["covers/thumbnail_size"] = 50

        block.overlay.set_cover_thumbnail(image, CellCorner.TOP_RIGHT, 50)

        assert self._rect(block).width() <= 200

    def test_changed_settings_followed(self, block, settings):
        _played_then_paused(block)
        before = self._rect(block)

        settings["covers/thumbnail_size"] = 60
        settings["covers/thumbnail_corner"] = CellCorner.BOTTOM_LEFT
        block.cover.apply_settings()

        after = self._rect(block)
        assert after.height() > before.height()
        assert after.left() == THUMBNAIL_MARGIN

    def test_switched_off_taken_away(self, block, settings):
        _played_then_paused(block)

        settings["covers/paused_thumbnail"] = False
        block.cover.apply_settings()

        assert not block.cover.is_thumbnail_shown


def test_a_cover_found_meanwhile_shown_once_the_settings_are_applied(
    make_block,  # noqa: F811
    settings,
    kept,
):
    block = make_block(bookmarks=())
    _played_then_paused(block)
    assert not block.cover.is_thumbnail_shown

    kept()
    block.cover.apply_settings()

    assert block.cover.is_thumbnail_shown
