"""Single Mode with a strip: the video shown big, and the others small in a
strip beside it, on the side picked; on Auto, along the right of a wide
window or the bottom of a tall one (see strip_layout).

The strip's videos are in lines along it, each tile of the videos' shape,
as many lines as it takes for them all to fit its length, the strip
getting wider for more rather than the videos smaller; or in as many as
the viewer has set, as near the same number in each as can be (called its
columns, though along the bottom they are rows). The line between
the big video and the strip is moved by hand as the grid's are (see
StripLines), and where it is is kept as the strip's share of the window.

The Vertical Strip has them in one column instead, or in as many as are
set, together as wide as the strip, scrolled where they are too long for
the window (see column_layout).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import NamedTuple

from gridplayer.params.static import STRIP_MOST, StripSide
from gridplayer.utils.layout.boxes import Box, Weights
from gridplayer.utils.layout.flow_layout import DEFAULT_SHAPE
from gridplayer.utils.layout.lines import Line, SnapKind, Target, merged_targets

# how many videos go along a line of the strip as it is at first: so big
# they are
STRIP_PER_LINE = 4

# the least of the window the strip takes across it, and the most as it is
# at first, the big video keeping the most of it (STRIP_MOST, set or moved
# by hand)
STRIP_LEAST = 0.05
STRIP_MOST_AT_FIRST = 0.4


class Strip(NamedTuple):
    """Where the big video goes, and the strip's videos in their order;
    whether the strip is beside the big one, else under or over it, and
    whether before it (on its left, or over it); and its share of the
    window, across."""

    main: Box
    boxes: list[Box]
    is_side: bool
    share: float
    is_before: bool


class StripVideos(NamedTuple):
    """In Single Mode with the strip, the videos shown big, in their order,
    none once the last is put back; the videos in the strip in its order,
    and its side; and whether it is the Vertical Strip, scrolled. In the
    Fixed Strip, the big ones are in the strip too, their places held there.
    And the columns it is in, 0 for as many as it takes, its share of the
    window until moved by hand, None for as it takes, and whether it is
    hidden."""

    big: list
    strip: list
    side: StripSide
    is_column: bool = False
    columns: int = 0
    share: float | None = None
    is_collapsed: bool = False


class ColumnStrip(NamedTuple):
    """As Strip, for the Vertical Strip: with where its scroll bar goes, no
    wider than nothing where all of it is in sight, how tall each video is,
    how far it is scrolled and how far it can be, in pixels."""

    main: Box
    boxes: list[Box]
    bar: Box
    share: float
    is_before: bool
    tile_height: int
    scrolled: int
    most_scrolled: int
    is_side: bool = True


def strip_place(side: StripSide, width: int, height: int) -> tuple[bool, bool]:
    """Whether the strip is beside the big video (else under or over it),
    and whether before it (on its left, or over it), on this side."""

    if side == StripSide.AUTO:
        return width >= height, False
    return side in {StripSide.RIGHT, StripSide.LEFT}, side in {
        StripSide.LEFT,
        StripSide.TOP,
    }


def strip_side(
    side: StripSide, width: int, height: int, is_column: bool = False
) -> StripSide:
    """The side the strip is on in a window of this size, Auto being one or
    another; the Vertical Strip's, always beside the big video."""

    if is_column:
        return StripSide.LEFT if side == StripSide.LEFT else StripSide.RIGHT
    if side == StripSide.AUTO:
        return StripSide.RIGHT if width >= height else StripSide.BOTTOM
    return side


def without_handle(
    side: StripSide, width: int, height: int, handle: int
) -> tuple[Box, Box]:
    """The window less the strip's handle, along the edge on its side, and
    the handle."""

    across = handle / max(width, 1)
    down = handle / max(height, 1)
    return {
        StripSide.RIGHT: (Box(0, 0, 1 - across, 1), Box(1 - across, 0, 1, 1)),
        StripSide.LEFT: (Box(across, 0, 1, 1), Box(0, 0, across, 1)),
        StripSide.BOTTOM: (Box(0, 0, 1, 1 - down), Box(0, 1 - down, 1, 1)),
        StripSide.TOP: (Box(0, down, 1, 1), Box(0, 0, 1, down)),
    }[side]


def within(outer: Box, box: Box) -> Box:
    """A box given in shares of another, in what that one is in shares of."""

    left, top, right, bottom = outer
    width, height = right - left, bottom - top
    return Box(
        left + box[0] * width,
        top + box[1] * height,
        left + box[2] * width,
        top + box[3] * height,
    )


def big_columns(shapes: Sequence[float], width: float, height: float) -> int:
    """How many of the videos shown big go beside each other in an area of
    this size: so that they show the largest, more of them where it is all
    the same."""

    def shown(columns: int) -> float:
        total = 0.0
        for box, shape in zip(big_boxes(len(shapes), columns), shapes):
            wide = (box[2] - box[0]) * width
            tall = (box[3] - box[1]) * height
            total += min(wide, tall * shape) * min(tall, wide / shape)
        return total

    return max(range(len(shapes), 0, -1), key=shown, default=1)


def big_boxes(count: int, columns: int) -> list[Box]:
    """So many videos in rows of so many, the last row's as wide as it
    leaves room for."""

    rows = math.ceil(count / columns)
    boxes = []
    for index in range(count):
        row, column = divmod(index, columns)
        in_row = min(columns, count - row * columns)
        boxes.append(
            Box(column / in_row, row / rows, (column + 1) / in_row, (row + 1) / rows)
        )
    return boxes


def strip_share(weights: Weights) -> float | None:
    """The strip's share of the window that the lines' weights keep (see
    StripLines.moved), None where it is not moved by hand."""

    if len(weights.cols) != 2 or min(weights.cols) <= 0:
        return None
    return weights.cols[1] / sum(weights.cols)


def strip_weights(share: float | None) -> Weights:
    """The weights that keep the strip's share of the window (see
    strip_share)."""

    if share is None:
        return Weights()
    return Weights(cols=(1 - share, share))


def shape_of_strip(shapes: Sequence[float]) -> float:
    """The shape the strip's tiles have, width for height: in between the
    videos', each counting as much (their geometric mean)."""

    if not shapes:
        return DEFAULT_SHAPE
    return math.exp(sum(math.log(shape) for shape in shapes) / len(shapes))


def strip_layout(
    count: int,
    width: int,
    height: int,
    shape: float,
    share: float | None = None,
    side: StripSide = StripSide.AUTO,
    columns: int = 0,
) -> Strip:
    """The big video and a strip of count others, in an area of this size,
    the strip on this side; the strip's tiles of this shape. The strip
    takes the share of the window given, else as much as its videos take
    at STRIP_PER_LINE to a line, from STRIP_LEAST to STRIP_MOST_AT_FIRST of
    it; and is in so many lines, else as few as they fit in."""

    # an area with no size yet, laid out as one of a pixel
    width, height = max(width, 1), max(height, 1)
    is_side, is_before = strip_place(side, width, height)
    along, across = (height, width) if is_side else (width, height)
    thickness_for_length = _thickness_for_length(shape, is_side)

    share = _share(share, count, along, across, thickness_for_length, columns)
    thickness = share * across

    if columns:
        lines = min(columns, max(count, 1))
        # one more in each of the first, where they don't come out even
        fewest, more = divmod(count, lines)
        in_lines = [fewest + (line < more) for line in range(lines)]
    else:
        lines = _line_count(count, thickness, along, thickness_for_length)
        full = math.ceil(count / lines)
        in_lines = [max(min(full, count - line * full), 0) for line in range(lines)]
    per_line = in_lines[0]
    tile_across = thickness / lines
    tile_along = min(tile_across / thickness_for_length, along / max(per_line, 1))

    boxes = []
    places = [
        (line, place, in_line)
        for line, in_line in enumerate(in_lines)
        for place in range(in_line)
    ]
    for line, place, in_line in places:
        # each line in the middle of the strip's length; those set in line
        # with the first, as in a grid
        length = (per_line if columns else in_line) * tile_along
        start = (along - length) / 2 + place * tile_along
        low = across - thickness + line * tile_across
        boxes.append(
            _box(
                is_side,
                is_before,
                start / along,
                (start + tile_along) / along,
                low / across,
                (low + tile_across) / across,
            )
        )

    main = _box(is_side, is_before, 0.0, 1.0, 0.0, 1 - share)
    return Strip(main, boxes, is_side, share, is_before)


def column_layout(
    count: int,
    width: int,
    height: int,
    shape: float,
    share: float | None = None,
    side: StripSide = StripSide.AUTO,
    bar_width: int = 0,
    scroll: float = 0.0,
    columns: int = 1,
) -> ColumnStrip:
    """The big video and count others beside it, on the right unless the side
    is Left, in so many columns, filled a row at a time: together as wide as
    the strip, each video of this shape. Too long for the area, they are
    scrolled by so many rows, with a scroll bar this wide along the area's
    edge.

    All in whole pixels: scrolled, the videos move and none changes size,
    which would have each drawn anew at every step."""

    width, height = max(width, 1), max(height, 1)
    is_before = side == StripSide.LEFT

    columns = min(max(columns, 1), max(count, 1))
    rows = math.ceil(count / columns)

    share = column_share(share, count, width, height, shape, bar_width, columns)
    strip_width = max(round(share * width), 1)

    bar = 0
    tile_height = max(int(strip_width / columns / shape), 1)
    if rows * tile_height > height:
        tile_height = max(int((strip_width - bar_width) / columns / shape), 1)
        if rows * tile_height > height:
            bar = min(bar_width, strip_width)
        else:
            # it is the bar alone there would be no room for
            tile_height = height // rows

    length = rows * tile_height
    most_scrolled = max(length - height, 0)
    scrolled = min(max(round(scroll * tile_height), 0), most_scrolled)
    # all in sight, in the middle of the strip's length
    start = max(height - length, 0) // 2 - scrolled

    def box(left: int, right: int, top: int, bottom: int) -> Box:
        if is_before:
            left, right = width - right, width - left
        return Box(left / width, top / height, right / width, bottom / height)

    line = width - strip_width
    # where each column starts, and the last ends
    edges = [
        line + round((strip_width - bar) * column / columns)
        for column in range(columns + 1)
    ]
    boxes = []
    for index in range(count):
        row, column = divmod(index, columns)
        if is_before:
            # turned round with the strip, still filled from the left
            column = columns - 1 - column
        boxes.append(
            box(
                edges[column],
                edges[column + 1],
                start + row * tile_height,
                start + (row + 1) * tile_height,
            )
        )

    return ColumnStrip(
        main=box(0, line, 0, height),
        boxes=boxes,
        bar=box(width - bar, width, 0, height),
        share=share,
        is_before=is_before,
        tile_height=tile_height,
        scrolled=scrolled,
        most_scrolled=most_scrolled,
    )


def column_share(
    share: float | None,
    count: int,
    width: int,
    height: int,
    shape: float,
    bar_width: int,
    columns: int = 1,
) -> float:
    """The Vertical Strip's share of the window: the one given, else, as it
    is at first, that with STRIP_PER_LINE rows in sight."""

    if share is None:
        strip_width = height / STRIP_PER_LINE * shape * columns
        if count > STRIP_PER_LINE * columns:
            strip_width += bar_width
        share = min(strip_width / width, STRIP_MOST_AT_FIRST)
    return min(max(share, STRIP_LEAST), STRIP_MOST)


def _thickness_for_length(shape: float, is_side: bool) -> float:
    # a tile's size across the strip, for its length along it
    return shape if is_side else 1 / shape


def _share(share, count, along, across, thickness_for_length, columns) -> float:
    # the share given, else as it is at first, from STRIP_LEAST to STRIP_MOST
    if share is None:
        share = default_share(count, along, across, thickness_for_length, columns)
    return min(max(share, STRIP_LEAST), STRIP_MOST)


def default_share(
    count: int,
    along: float,
    across: float,
    thickness_for_length: float,
    columns: int = 0,
) -> float:
    """The strip's share of the window, across, as it is at first: its
    videos STRIP_PER_LINE to a line along it, in as many lines as that
    takes, at most STRIP_MOST_AT_FIRST of it; set to be in fewer lines, as
    many to a line as there are."""

    per_line = STRIP_PER_LINE
    if columns:
        lines = min(columns, max(count, 1))
        per_line = max(per_line, math.ceil(count / lines))
    else:
        lines = max(math.ceil(count / per_line), 1)
    thickness = lines * along / per_line * thickness_for_length
    return min(max(thickness / across, STRIP_LEAST), STRIP_MOST_AT_FIRST)


def _line_count(count, thickness, along, thickness_for_length) -> int:
    # the fewest lines its videos fit along the strip in, at their shape
    for lines in range(1, max(count, 1) + 1):
        length = math.ceil(count / lines) * thickness / lines / thickness_for_length
        if length <= along * (1 + 1e-9):
            return lines
    return max(count, 1)


def _box(is_side, is_before, along_low, along_high, across_low, across_high):
    # laid out with the strip after the big one, turned round for one before
    if is_before:
        across_low, across_high = 1 - across_high, 1 - across_low
    if is_side:
        return Box(across_low, along_low, across_high, along_high)
    return Box(along_low, across_low, along_high, across_high)


class StripLines:
    """The line between the big video and the strip, to move by hand, as
    GridLines has the grid's (see GridLinesManager): it snaps where the
    big video just fits beside it, and where the strip's videos just fill
    its length in so many lines; in the Vertical Strip, where so many of
    them are in sight. Its weights keep the strip's share (see
    strip_weights)."""

    def __init__(
        self,
        count: int,
        width: int,
        height: int,
        shape: float,
        main_shape: float | None,
        share: float | None = None,
        side: StripSide = StripSide.AUTO,
        is_column: bool = False,
        bar_width: int = 0,
        columns: int = 0,
        share_at_first: float | None = None,
        handle: int = 0,
    ):
        # the strip's handle, past it, is no part of what they share
        side = strip_side(side, width, height, is_column)
        is_beside = side in {StripSide.RIGHT, StripSide.LEFT}
        self._window_across = width if is_beside else height
        if is_beside:
            width = max(width - handle, 1)
        else:
            height = max(height - handle, 1)

        self.width = width
        self.height = height
        self._count = count
        self._shape = shape
        self._main_shape = main_shape
        self._side = side
        self._is_moved = share is not None

        self._is_column = is_column
        self._bar_width = bar_width
        self._columns = columns
        # the one set, None for as much as its videos take
        self._share_at_first = share_at_first
        if share is None:
            share = share_at_first

        self._strip: Strip | ColumnStrip
        if is_column:
            self._strip = column_layout(
                count,
                width,
                height,
                shape,
                share,
                side,
                bar_width,
                columns=columns,
            )
        else:
            self._strip = strip_layout(
                count, width, height, shape, share, side, columns
            )
        is_side = self._strip.is_side
        self._line = Line(is_side, 0)
        self._along, self._across = (height, width) if is_side else (width, height)
        self._thickness_for_length = _thickness_for_length(shape, is_side)

    def weights(self) -> Weights:
        """The strip's share, should it be moved by hand; none for one as
        it is at first, which is then put back so."""

        return strip_weights(self._strip.share if self._is_moved else None)

    def is_even(self) -> bool:
        """Whether the strip is as it is at first."""

        return not self._is_moved

    def evened(self, line: Line) -> Weights:
        # as it is at first
        return Weights()

    def position(self, line: Line, weights: Weights | None = None) -> int:
        """Where the line is, in pixels from the area's left (top): the big
        video's size across."""

        share = self._strip.share
        if weights is not None:
            share = self._share_for(strip_share(weights))
        return round(self._turned((1 - share) * self._across))

    def _share_for(self, share: float | None) -> float:
        if share is None:
            share = self._share_at_first
        if self._is_column:
            return column_share(
                share,
                self._count,
                self.width,
                self.height,
                self._shape,
                self._bar_width,
                self._column_count(),
            )
        return _share(
            share,
            self._count,
            self._along,
            self._across,
            self._thickness_for_length,
            self._columns,
        )

    def _column_count(self) -> int:
        # those set, or 1, but no more than there are videos
        return min(max(self._columns, 1), max(self._count, 1))

    def _turned(self, position: float) -> float:
        # where the line is with the strip after the big one, for this side
        return self._window_across - position if self._strip.is_before else position

    def span(self, line: Line) -> tuple[int, int]:
        return 0, self._along

    def line_at(self, x: float, y: float, reach: float) -> Line | None:
        along_line = x if self._line.is_column else y
        if abs(along_line - self.position(self._line)) > reach:
            return None
        return self._line

    def moved(self, line: Line, position: float) -> Weights:
        share = 1 - self._turned(position) / self._across
        return strip_weights(min(max(share, STRIP_LEAST), STRIP_MOST))

    def snaps(self, line: Line) -> list[Target]:
        """Where the big video just fits beside the strip, and where the
        strip's videos just fill its length, in one line or more."""

        low = (1 - STRIP_MOST) * self._across
        high = (1 - STRIP_LEAST) * self._across
        targets = []

        if self._main_shape:
            main_for_along = (
                self._main_shape if self._line.is_column else 1 / self._main_shape
            )
            targets.append(Target(self._along * main_for_along, SnapKind.FITS, -1))

        columns = self._column_count()
        rows = math.ceil(self._count / columns)
        lines_to_try = range(1, max(self._count, 1) + 1)
        if not self._is_column and self._columns:
            lines_to_try = [columns]

        for lines in lines_to_try:
            if self._is_column:
                # so many rows in sight, beside the bar where there are more
                thickness = self._along * self._thickness_for_length / lines * columns
                if lines < rows:
                    thickness += self._bar_width
            else:
                per_line = math.ceil(self._count / lines)
                thickness = self._along * self._thickness_for_length * lines / per_line
            targets.append(Target(self._across - thickness, SnapKind.FITS, 1))

        return sorted(
            self._turned_target(t)
            for t in merged_targets(targets)
            if low <= t.position <= high
        )

    def _turned_target(self, target: Target) -> Target:
        if not self._strip.is_before:
            return target
        return Target(self._window_across - target.position, target.kind, -target.side)
