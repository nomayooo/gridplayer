from itertools import pairwise

import pytest

from gridplayer.params.static import StripSide
from gridplayer.utils.layout.boxes import Weights, box_rect
from gridplayer.utils.layout.lines import Line, SnapKind
from gridplayer.utils.layout.strip import (
    STRIP_MOST_AT_FIRST,
    STRIP_PER_LINE,
    StripLines,
    big_boxes,
    big_columns,
    column_layout,
    strip_layout,
    strip_share,
    strip_weights,
)

WIDE = 16 / 9


def _px(box, width, height):
    return (
        round(box.left * width),
        round(box.top * height),
        round(box.right * width),
        round(box.bottom * height),
    )


def test_a_wide_window_has_the_strip_on_the_right():
    strip = strip_layout(3, 1920, 1080, WIDE)

    assert strip.is_side
    # four to a line at first, a quarter of the height each
    assert [_px(b, 1920, 1080) for b in strip.boxes] == [
        (1440, 135, 1920, 405),
        (1440, 405, 1920, 675),
        (1440, 675, 1920, 945),
    ]
    assert _px(strip.main, 1920, 1080) == (0, 0, 1440, 1080)


def test_a_tall_window_has_the_strip_along_the_bottom():
    strip = strip_layout(2, 1080, 1920, WIDE)

    assert not strip.is_side
    main = _px(strip.main, 1080, 1920)
    assert main[:3] == (0, 0, 1080)
    for box in strip.boxes:
        left, top, right, bottom = _px(box, 1080, 1920)
        assert top >= main[3]
        # tiles of the videos' shape
        assert (right - left) / (bottom - top) == pytest.approx(WIDE, rel=0.02)


def test_more_videos_take_more_lines_not_smaller_tiles():
    # a window wide enough for two lines
    one = strip_layout(STRIP_PER_LINE, 2560, 1080, WIDE)
    two = strip_layout(STRIP_PER_LINE + 1, 2560, 1080, WIDE)

    width_of = [b.right - b.left for b in one.boxes]
    assert {round(w, 6) for w in width_of} == {round(one.share, 6)}
    assert two.share == pytest.approx(2 * one.share)
    assert sorted({round(b.left, 6) for b in two.boxes}) == [
        round(1 - two.share, 6),
        round(1 - two.share / 2, 6),
    ]


def test_the_strip_takes_at_most_its_share_its_tiles_then_smaller():
    strip = strip_layout(20, 1920, 1080, WIDE)

    assert strip.share == STRIP_MOST_AT_FIRST
    # all in the strip, none over another
    for box in strip.boxes:
        assert box.left >= 1 - STRIP_MOST_AT_FIRST - 1e-9
        assert 0 <= box.top < box.bottom <= 1
    corners = {(round(b.left, 6), round(b.top, 6)) for b in strip.boxes}
    assert len(corners) == 20


def test_a_strip_moved_by_hand_keeps_its_share():
    strip = strip_layout(3, 1920, 1080, WIDE, share=0.3)

    assert strip.share == pytest.approx(0.3)
    assert strip_share(strip_weights(0.3)) == pytest.approx(0.3)
    assert strip_share(Weights()) is None


def test_the_strip_line_moves_and_snaps_where_the_big_video_fits():
    lines = StripLines(3, 1920, 1080, WIDE, main_shape=4 / 3)
    line = lines.line_at(1440, 500, 4)

    assert line == Line(True, 0)
    assert lines.line_at(1400, 500, 4) is None
    assert lines.position(line) == 1440
    assert lines.is_even()

    snaps = lines.snaps(line)
    # the 4:3 one fits 1440 wide; the three fill the height in one line
    assert (1440, SnapKind.FITS, -1) in [
        (round(t.position), t.kind, t.side) for t in snaps
    ]
    assert any(t.side == 1 for t in snaps)

    moved = lines.moved(line, 1200)
    assert lines.position(line, moved) == 1200
    assert strip_share(moved) == pytest.approx(0.375)
    # as at first
    assert lines.evened(line) == Weights()
    assert lines.weights() == Weights()


def test_the_strip_goes_on_the_side_picked():
    right = strip_layout(3, 1920, 1080, WIDE)
    left = strip_layout(3, 1920, 1080, WIDE, side=StripSide.LEFT)

    # the right one turned round
    assert left.is_side
    assert left.is_before
    assert [_px(b, 1920, 1080) for b in left.boxes] == [
        (0, 135, 480, 405),
        (0, 405, 480, 675),
        (0, 675, 480, 945),
    ]
    assert _px(left.main, 1920, 1080) == (480, 0, 1920, 1080)
    assert left.share == right.share

    # along the bottom, or the top, of a wide window too
    bottom = strip_layout(3, 1920, 1080, WIDE, side=StripSide.BOTTOM)
    top = strip_layout(3, 1920, 1080, WIDE, side=StripSide.TOP)
    assert not bottom.is_side
    assert not top.is_side
    assert _px(bottom.main, 1920, 1080)[:2] == (0, 0)
    assert _px(top.main, 1920, 1080)[3] == 1080
    for box in top.boxes:
        assert _px(box, 1920, 1080)[3] <= _px(top.main, 1920, 1080)[1]

    # and on the right of a tall one
    assert strip_layout(3, 1080, 1920, WIDE, side=StripSide.RIGHT).is_side


def test_the_strip_line_on_the_left_moves_and_snaps_turned_round():
    lines = StripLines(3, 1920, 1080, WIDE, main_shape=4 / 3, side=StripSide.LEFT)
    line = lines.line_at(480, 500, 4)

    assert line == Line(True, 0)
    assert lines.position(line) == 480

    # the 4:3 one fits 1440 wide, on the right of the line now
    assert (480, SnapKind.FITS, 1) in [
        (round(t.position), t.kind, t.side) for t in lines.snaps(line)
    ]

    moved = lines.moved(line, 720)
    assert lines.position(line, moved) == 720
    # the same share as a right one's line moved to 1200
    assert strip_share(moved) == pytest.approx(0.375)


def test_an_area_with_no_size_yet_is_laid_out_all_the_same():
    for width, height in ((0, 0), (800, 0), (0, 600)):
        strip = strip_layout(3, width, height, WIDE)
        assert len(strip.boxes) == 3


def _pixels(strip, width, height):
    return [box_rect(box, width, height) for box in strip.boxes]


def test_a_column_too_long_is_scrolled_beside_a_bar():
    strip = column_layout(9, 1600, 800, WIDE, bar_width=12)
    tiles = _pixels(strip, 1600, 800)

    # four in sight at first, each as wide as the strip less the bar
    assert {t[3] for t in tiles} == {200}
    assert len({(t[0], t[2]) for t in tiles}) == 1
    assert [t[1] for t in tiles] == [200 * n for n in range(9)]
    assert strip.most_scrolled == 1000
    left, top, width, height = box_rect(strip.bar, 1600, 800)
    assert (left, top, width, height) == (1588, 0, 12, 800)
    assert tiles[0][0] + tiles[0][2] == left


def test_scrolled_no_video_of_the_column_changes_size():
    sizes = set()
    for scroll in (0, 0.13, 0.5, 1.77, 3.01, 99):
        strip = column_layout(9, 1601, 777, WIDE, bar_width=12, scroll=scroll)
        sizes |= {(t[2], t[3]) for t in _pixels(strip, 1601, 777)}

    assert len(sizes) == 1
    # no further than the last one at the bottom
    last = _pixels(strip, 1601, 777)[-1]
    assert last[1] + last[3] == 777


def test_a_column_all_in_sight_has_no_bar():
    strip = column_layout(2, 1600, 800, WIDE, bar_width=12, scroll=3)
    tiles = _pixels(strip, 1600, 800)

    assert [t[1] for t in tiles] == [200, 400]
    assert strip.most_scrolled == 0
    assert box_rect(strip.bar, 1600, 800)[2] == 0
    assert tiles[0][0] + tiles[0][2] == 1600


def test_a_column_fits_where_only_the_bar_would_make_it_too_long():
    for share in [n / 1000 for n in range(50, 401)]:
        strip = column_layout(4, 1600, 800, WIDE, share, bar_width=12)
        has_bar = box_rect(strip.bar, 1600, 800)[2] > 0
        assert has_bar == (strip.most_scrolled > 0)


@pytest.mark.parametrize(
    ("side", "is_left"),
    [
        (StripSide.AUTO, False),
        (StripSide.RIGHT, False),
        (StripSide.LEFT, True),
        (StripSide.TOP, False),
        (StripSide.BOTTOM, False),
    ],
)
def test_a_column_is_beside_the_big_one_in_a_tall_window_too(side, is_left):
    strip = column_layout(9, 800, 1600, WIDE, side=side, bar_width=12)

    assert strip.is_before == is_left
    assert (strip.main.left > 0) == is_left
    assert (strip.main.top, strip.main.bottom) == (0, 1)


def test_the_column_s_line_snaps_where_so_many_are_in_sight():
    lines = StripLines(
        9, 1600, 800, WIDE, main_shape=None, is_column=True, bar_width=12
    )
    line = lines.line_at(lines.position(Line(True, 0)), 10, 3)

    for target in lines.snaps(line):
        share = strip_share(lines.moved(line, target.position))
        strip = column_layout(9, 1600, 800, WIDE, share, bar_width=12)
        in_sight = 800 / strip.tile_height
        # to the pixel
        assert in_sight == pytest.approx(round(in_sight), rel=0.02)


def _by_line(strip):
    """How many of the strip's videos are in each line, by where it is."""

    lines = {}
    for box in strip.boxes:
        low = round(box.left if strip.is_side else box.top, 6)
        lines[low] = lines.get(low, 0) + 1
    return [lines[low] for low in sorted(lines)]


@pytest.mark.parametrize("share", [None, 0.1, 0.6])
@pytest.mark.parametrize(
    ("count", "columns", "expected"),
    [
        (7, 3, [3, 2, 2]),
        (8, 2, [4, 4]),
        (10, 4, [3, 3, 2, 2]),
        (9, 1, [9]),
        # no more columns than videos
        (2, 5, [1, 1]),
    ],
)
def test_the_columns_set_have_the_videos_evenly(count, columns, expected, share):
    strip = strip_layout(count, 1920, 1080, WIDE, share, columns=columns)

    assert _by_line(strip) == expected
    assert len(strip.boxes) == count
    # level with one another
    tops = {}
    for box in strip.boxes:
        tops.setdefault(round(box.left, 6), round(box.top, 6))
    assert len(set(tops.values())) == 1
    for box in strip.boxes:
        assert box.left >= strip.main.right - 1e-9
        assert -1e-9 <= box.top < box.bottom <= 1 + 1e-9
        assert box.right <= 1 + 1e-9


def test_along_the_bottom_they_are_rows():
    strip = strip_layout(7, 1920, 1080, WIDE, side=StripSide.BOTTOM, columns=3)

    assert _by_line(strip) == [3, 2, 2]


def test_a_strip_set_as_wide_as_most_of_the_window():
    assert strip_layout(3, 1920, 1080, WIDE, 0.6).share == pytest.approx(0.6)
    assert column_layout(3, 1920, 1080, WIDE, 0.6).share == pytest.approx(0.6)


@pytest.mark.parametrize("scroll", [0, 0.5, 99])
@pytest.mark.parametrize("side", [StripSide.RIGHT, StripSide.LEFT])
def test_the_vertical_strip_in_columns_is_filled_a_row_at_a_time(side, scroll):
    strip = column_layout(
        20, 1601, 777, WIDE, 0.5, side, bar_width=12, scroll=scroll, columns=3
    )
    tiles = _pixels(strip, 1601, 777)

    assert len({t[1] for t in tiles}) == 7
    for row in range(7):
        in_row = tiles[row * 3 : row * 3 + 3]
        assert len({t[1] for t in in_row}) == 1
        # from the left, on either side
        lefts = [t[0] for t in in_row]
        assert lefts == sorted(lefts)
        for one, two in pairwise(in_row):
            assert one[0] + one[2] == two[0]

    # the strip filled across, beside the bar, to the pixel
    first = tiles[:3]
    assert sum(t[2] for t in first) == round(0.5 * 1601) - 12
    assert max(t[2] for t in first) - min(t[2] for t in first) <= 1
    if scroll == 99:
        assert max(t[1] + t[3] for t in tiles) == 777


def test_more_columns_where_the_rows_all_fit_has_no_bar():
    one = column_layout(8, 1600, 800, WIDE, 0.3, bar_width=12, columns=1)
    four = column_layout(8, 1600, 800, WIDE, 0.3, bar_width=12, columns=4)

    assert one.most_scrolled > 0
    assert four.most_scrolled == 0


def test_the_line_put_back_goes_where_the_width_set_has_it():
    lines = StripLines(
        3, 1920, 1080, WIDE, main_shape=None, share=0.2, share_at_first=0.5
    )
    line = Line(True, 0)

    assert not lines.is_even()
    assert lines.position(line) == round(0.8 * 1920)
    assert lines.position(line, lines.evened(line)) == 960

    # not moved by hand: nothing for the grid to keep
    unmoved = StripLines(3, 1920, 1080, WIDE, main_shape=None, share_at_first=0.5)
    assert unmoved.is_even()
    assert unmoved.position(line) == 960
    assert unmoved.weights() == Weights()


@pytest.mark.parametrize("is_column", [True, False])
def test_the_line_snaps_with_columns_set(is_column):
    lines = StripLines(
        12,
        2400,
        800,
        WIDE,
        main_shape=None,
        is_column=is_column,
        bar_width=12,
        columns=3,
    )
    line = Line(True, 0)
    snaps = lines.snaps(line)

    assert snaps
    for target in snaps:
        share = strip_share(lines.moved(line, target.position))
        if is_column:
            strip = column_layout(12, 2400, 800, WIDE, share, bar_width=12, columns=3)
            in_sight = 800 / strip.tile_height
            assert in_sight == pytest.approx(round(in_sight), rel=0.02)
        else:
            strip = strip_layout(12, 2400, 800, WIDE, share, columns=3)
            # they just fill its length
            assert min(b.top for b in strip.boxes) == pytest.approx(0, abs=0.01)


@pytest.mark.parametrize(
    ("side", "line_at"), [(StripSide.RIGHT, 1440), (StripSide.LEFT, 14 + 480)]
)
def test_the_line_is_beside_the_strip_with_its_handle(side, line_at):
    lines = StripLines(3, 1934, 1080, WIDE, main_shape=4 / 3, side=side, handle=14)
    line = Line(True, 0)

    assert lines.position(line) == line_at
    assert lines.position(line, lines.moved(line, 700)) == 700 or side == (
        StripSide.RIGHT
    )
    assert line_at in [round(t.position) for t in lines.snaps(line)]


def test_big_videos_go_where_they_show_largest():
    # beside a strip, two wide ones over one another; in a wider area, or
    # tall ones, beside each other
    assert big_columns([WIDE, WIDE], 1440, 1080) == 1
    assert big_columns([WIDE, WIDE], 2560, 1080) == 2
    assert big_columns([1 / WIDE, 1 / WIDE], 1440, 1080) == 2
    assert big_columns([WIDE], 1440, 1080) == 1
    assert big_columns([WIDE] * 4, 1440, 1080) == 2

    # the last row's as wide as there is room for
    assert big_boxes(3, 2) == [
        (0, 0, 0.5, 0.5),
        (0.5, 0, 1, 0.5),
        (0, 0.5, 1, 1),
    ]
