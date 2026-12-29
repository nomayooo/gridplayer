"""Asked to pause or play while still starting or pausing, a video does so
once that is over."""

from types import SimpleNamespace

import pytest

from gridplayer.widgets.video_block import VideoBlock


@pytest.fixture
def block(mocker):
    block = mocker.Mock()
    block.video_params = SimpleNamespace(is_paused=False)
    block._is_state_change_in_progress = False
    block._settled_pause = None
    return block


def test_settled_it_is_done_at_once(block):
    VideoBlock.set_pause_settled(block, True)
    block.set_pause.assert_called_once_with(True)


def test_one_starting_is_paused_once_it_has(block):
    block._is_state_change_in_progress = True
    VideoBlock.set_pause_settled(block, True)
    block.set_pause.assert_not_called()

    VideoBlock.playback_status_changed(block, False)
    block.set_pause.assert_called_once_with(True)

    # once only
    VideoBlock.playback_status_changed(block, True)
    block.set_pause.assert_called_once_with(True)


def test_the_last_asked_for_counts(block):
    block._is_state_change_in_progress = True
    VideoBlock.set_pause_settled(block, True)
    VideoBlock.set_pause_settled(block, False)

    VideoBlock.playback_status_changed(block, False)
    block.set_pause.assert_called_once_with(False)
