"""A bookmark added goes where the video is when the key is pressed: VLC
tells the time only every half a second or so, and the video has played on
since. Playing, it goes a little before that, as set, for the time it takes
to press the key once the moment is seen. Paused, it goes where it is."""

import pytest

from gridplayer.params.static import VideoInitialState
from gridplayer.widgets import video_block as video_block_module
from gridplayer.widgets import video_block_bookmarker as bookmarker_module
from tests.conftest import StoredSettings
from tests.test_video_block_bookmarks import (  # noqa: F401 (fixture)
    LENGTH,
    _reported,
    make_block,
)


@pytest.fixture
def clock(monkeypatch):
    now = [100.0]
    monkeypatch.setattr(video_block_module, "monotonic", lambda: now[0])

    def wait(ms):
        now[0] += ms / 1000

    return wait


@pytest.fixture
def lead(monkeypatch):
    stored = StoredSettings()
    monkeypatch.setattr(bookmarker_module, "Settings", lambda: stored)

    def set_to(seconds):
        stored.values["player/bookmark_lead_s"] = seconds

    return set_to


@pytest.fixture
def playing(make_block, clock, lead):  # noqa: F811
    block = make_block(bookmarks=())
    block.video_params.playback_state = VideoInitialState.PLAYING
    _reported(block, 20000)
    return block


def _added(block):
    block.bookmarker.add()
    return [bookmark.time_ms for bookmark in block.bookmarks]


class TestWhereTheVideoIs:
    def test_on_from_the_last_time_told(self, playing, clock):
        clock(300)

        assert playing.time_now == 20300

    def test_as_fast_as_it_plays(self, playing, clock):
        playing.video_params.rate = 2.0
        clock(300)

        assert playing.time_now == 20600

    def test_no_further_than_a_while_for_one_that_stalls(self, playing, clock):
        clock(5000)

        assert playing.time_now == 20000 + video_block_module.TIME_GUESS_MAX_MS

    def test_paused_as_told(self, playing, clock):
        playing.video_params.playback_state = VideoInitialState.PAUSED
        clock(300)

        assert playing.time_now == 20000

    def test_a_seek_on_its_way_where_it_goes(self, playing, clock):
        playing.seek(40000)
        clock(300)

        assert playing.time_now == 40000


class TestTheBookmark:
    def test_playing_half_a_second_before_out_of_the_box(self, playing, clock):
        clock(300)

        assert _added(playing) == [20300 - 500]

    def test_as_far_before_as_set(self, playing, clock, lead):
        lead(1.5)
        clock(300)

        assert _added(playing) == [20300 - 1500]

    def test_not_at_all_if_set_so(self, playing, clock, lead):
        lead(0)
        clock(300)

        assert _added(playing) == [20300]

    def test_further_back_as_fast_as_it_plays(self, playing, clock):
        playing.video_params.rate = 2.0
        clock(300)

        assert _added(playing) == [20600 - 1000]

    def test_paused_where_it_is(self, playing, clock):
        playing.video_params.playback_state = VideoInitialState.PAUSED
        clock(300)

        assert _added(playing) == [20000]

    def test_never_before_the_start(self, playing, clock):
        _reported(playing, 200)

        assert _added(playing) == [0]

    def test_never_at_or_past_the_end(self, playing, clock, lead):
        lead(0)
        _reported(playing, LENGTH - 100)
        clock(900)

        assert _added(playing) == [LENGTH - 1]

    def test_the_bookmarks_window_shows_where_it_is(self, playing, clock):
        clock(300)

        assert playing.bookmarker.time_told == 20000
        assert playing.bookmarker.time_to_add == 20300


def test_half_a_second_out_of_the_box():
    from gridplayer.settings import default_value

    assert default_value("player/bookmark_lead_s") == 0.5
