"""The seek and the volume bars over a video: how their parts are painted."""

import pytest
from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtGui import QColor, QImage, QPainter

from gridplayer.widgets import video_overlay_elements as elements_module
from gridplayer.widgets.video_overlay_elements import (
    BAR_PROGRESS_COLOR,
    BAR_PROGRESS_COLOR_ON_RED,
    BAR_SELECT_COLOR,
    BOX_FILL_ALPHA,
    BOX_RADIUS,
    LOOP_COLORS,
    LOOP_MARK_EDGE_COLOR,
    LOOP_TINT_ALPHA,
    OTHER_LOOP_TINT_ALPHA,
    OverlayLabel,
    OverlayProgressBar,
    OverlayVolumeBar,
    loop_color,
    loop_mark_widths,
)
from tests.conftest import StoredSettings

# the widths out of the box: the loop playing, the others
LOOP_MARK_WIDTH, OTHER_LOOP_MARK_WIDTH = 3, 2

DARK_PICTURE = QColor("#101010")


@pytest.fixture(autouse=True)
def stored(monkeypatch):
    """The settings the bars are drawn by, kept apart from the user's."""

    stored = StoredSettings()
    monkeypatch.setattr(elements_module, "Settings", lambda: stored)
    return stored


def _over_dark_picture(bar):
    image = QImage(bar.size(), QImage.Format.Format_RGB32)
    image.fill(DARK_PICTURE)

    painter = QPainter(image)
    bar.render(painter, QPoint(0, 0))
    painter.end()

    return image


def _corner_pixels(image, corners):
    reach = int(BOX_RADIUS) + 1

    for corner_x, corner_y in corners:
        for dx in range(reach):
            for dy in range(reach):
                x = corner_x + dx if corner_x == 0 else corner_x - dx
                y = corner_y + dy if corner_y == 0 else corner_y - dy

                yield QColor(image.pixel(x, y))


def _assert_only_progress_and_picture(pixels, progress):
    """Each pixel the progress over the picture, partly or wholly, with none
    of the box's own fill showing round it."""

    for pixel in pixels:
        share = (pixel.red() - DARK_PICTURE.red()) / (
            progress.red() - DARK_PICTURE.red()
        )

        green = DARK_PICTURE.green() + share * (progress.green() - DARK_PICTURE.green())

        assert pixel.green() == pytest.approx(green, abs=3), pixel.name()


@pytest.fixture
def seek_bar():
    bar = OverlayProgressBar()
    bar.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    bar.resize(200, 23)
    bar.color = QColor(Qt.GlobalColor.white)

    yield bar

    bar.close()


@pytest.fixture
def volume_bar():
    bar = OverlayVolumeBar()
    bar.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    bar.resize(23, 100)
    bar.color = QColor(Qt.GlobalColor.white)

    yield bar

    bar.close()


class TestRoundedCorners:
    def test_the_seek_bar_has_no_pale_fringe_round_the_progress(self, seek_bar):
        seek_bar.position = 0.5

        image = _over_dark_picture(seek_bar)
        bottom = image.height() - 1

        _assert_only_progress_and_picture(
            _corner_pixels(image, [(0, 0), (0, bottom)]), seek_bar.color_progress
        )

    def test_the_volume_bar_has_no_pale_fringe_round_the_volume(self, volume_bar):
        volume_bar.set_volume(0.5, 1.0)

        image = _over_dark_picture(volume_bar)
        right = image.width() - 1
        bottom = image.height() - 1

        _assert_only_progress_and_picture(
            _corner_pixels(image, [(0, bottom), (right, bottom)]),
            volume_bar.color_progress,
        )


class TestAheadOfTheMouse:
    def test_it_stands_apart_from_the_bar_over_a_dark_picture(self, seek_bar):
        seek_bar.position = 0.2
        seek_bar.progress_select_x = 150
        seek_bar.underMouse = lambda: True

        image = _over_dark_picture(seek_bar)
        middle = image.height() // 2

        ahead = QColor(image.pixel(100, middle))
        rest = QColor(image.pixel(180, middle))

        assert ahead.name() == seek_bar.color_ahead.name()
        assert ahead.blue() - ahead.red() > 60
        assert abs(rest.blue() - rest.red()) < 5


def _line_at(image, x, y):
    """The colour at x, and how many pixels wide it runs there."""

    color = image.pixel(x, y)

    left = x
    while left > 0 and image.pixel(left - 1, y) == color:
        left -= 1

    right = x
    while right < image.width() - 1 and image.pixel(right + 1, y) == color:
        right += 1

    return QColor(color).name(), right - left + 1


WAITING_COLOR = LOOP_COLORS[1]


def _mixed(under, color, alpha):
    under, color = QColor(under), QColor(color)

    return tuple(
        round(u + (c - u) * alpha)
        for u, c in zip(
            (under.red(), under.green(), under.blue()),
            (color.red(), color.green(), color.blue()),
        )
    )


def _rgb(image, x, y):
    pixel = QColor(image.pixel(x, y))

    return pixel.red(), pixel.green(), pixel.blue()


class TestLoopMarks:
    """On the 200px bar, 23px tall: the loop playing from 50px to 100px,
    another waiting from 150px to 180px. A marker hangs from the top of the
    bar, as a bookmark's does over it, pointing down at its time."""

    # a row through a marker's sides, and one under its point
    SIDES = 4
    UNDER = 20

    @pytest.fixture
    def image(self, seek_bar, bare):
        seek_bar.loop_start = 0.25
        seek_bar.loop_end = 0.5
        seek_bar.loop_color = loop_color(0)
        seek_bar.other_loops = ((0.75, 0.9, WAITING_COLOR),)

        return _over_dark_picture(seek_bar)

    @pytest.fixture
    def bare(self, seek_bar):
        """The same bar before its loops are set."""

        return _over_dark_picture(seek_bar)

    @pytest.mark.parametrize("x", [50, 100])
    def test_the_loop_playing_in_its_colour_and_widest(self, image, x):
        # within its rim
        assert _line_at(image, x, self.SIDES) == (loop_color(0), 7)

    @pytest.mark.parametrize("x", [150, 180])
    def test_one_waiting_in_its_own_colour_both_ends(self, image, x):
        assert _line_at(image, x, self.SIDES) == (WAITING_COLOR, 4)

    @pytest.mark.parametrize("x", [50, 100])
    def test_pointed_at_its_time(self, image, x):
        """Its point a pixel wide, where the line it replaced was centred."""

        tip = 13

        assert QColor(image.pixel(x, tip)).name() == loop_color(0)
        assert QColor(image.pixel(x - 1, tip)).name() != loop_color(0)
        assert QColor(image.pixel(x + 1, tip)).name() != loop_color(0)

    @pytest.mark.parametrize("x", [50, 150])
    def test_hangs_from_the_top_leaving_the_bottom_to_the_bar(self, image, x):
        assert QColor(image.pixel(x, self.UNDER)).name() not in (
            loop_color(0),
            WAITING_COLOR,
        )

    @pytest.mark.parametrize(("x", "half"), [(50, 4), (150, 3)])
    def test_rimmed_in_black(self, image, x, half):
        """Its sides and its top darker than the bar beside it."""

        bar = QColor(image.pixel(30, self.SIDES)).lightness()

        for side in (x - half, x + half):
            assert QColor(image.pixel(side, self.SIDES)).lightness() < bar / 2

        assert QColor(image.pixel(x, 0)).name() == LOOP_MARK_EDGE_COLOR

    def test_a_whole_loop_playing_tints_the_bar_between_its_ends(self, image, bare):
        for x in (60, 75, 95):
            assert _rgb(image, x, self.UNDER) == pytest.approx(
                _mixed(bare.pixel(x, self.UNDER), loop_color(0), LOOP_TINT_ALPHA),
                abs=2,
            )

    def test_one_waiting_less(self, image, bare):
        for x in (155, 175):
            assert _rgb(image, x, self.UNDER) == pytest.approx(
                _mixed(bare.pixel(x, self.UNDER), WAITING_COLOR, OTHER_LOOP_TINT_ALPHA),
                abs=2,
            )

    @pytest.mark.parametrize("x", [20, 49, 101, 140, 181, 199])
    def test_nothing_tinted_outside_them(self, image, bare, x):
        assert image.pixel(x, self.UNDER) == bare.pixel(x, self.UNDER)

    def test_a_loop_begun_is_not_tinted(self, seek_bar):
        """With its start alone set: the one playing, or one waiting with
        its end at the end of the video."""

        bare = _over_dark_picture(seek_bar)

        seek_bar.loop_start = 0.25
        seek_bar.loop_end = 100
        seek_bar.other_loops = ((0.75, 1.0, WAITING_COLOR),)

        image = _over_dark_picture(seek_bar)

        assert _line_at(image, 50, self.SIDES)[0] == seek_bar.loop_color
        assert _line_at(image, 150, self.SIDES)[0] == WAITING_COLOR

        for x in (60, 120, 160, 199):
            assert image.pixel(x, self.UNDER) == bare.pixel(x, self.UNDER)

    def test_the_loop_playing_to_the_very_end_is_tinted(self, seek_bar):
        bare = _over_dark_picture(seek_bar)

        seek_bar.loop_start = 0.5
        seek_bar.loop_end = 1.0

        image = _over_dark_picture(seek_bar)

        assert image.pixel(150, self.UNDER) != bare.pixel(150, self.UNDER)
        assert image.pixel(50, self.UNDER) == bare.pixel(50, self.UNDER)

    def test_no_loop_from_start_to_end_is_nothing_to_mark(self, seek_bar):
        """As the Bookmarks window has it with no loop set."""

        bare = _over_dark_picture(seek_bar)

        seek_bar.loop_start = 0
        seek_bar.loop_end = 1.0

        assert _over_dark_picture(seek_bar) == bare

    def test_the_widths_out_of_the_box_3_and_2(self):
        assert loop_mark_widths() == (LOOP_MARK_WIDTH, OTHER_LOOP_MARK_WIDTH)

    def test_as_wide_as_set(self, seek_bar, stored):
        stored.set("player/loop_mark_width", 6)
        seek_bar.loop_start = 0.25
        seek_bar.loop_end = 0.5
        seek_bar.loop_color = loop_color(0)
        seek_bar.other_loops = ((0.75, 0.9, WAITING_COLOR),)

        image = _over_dark_picture(seek_bar)

        assert _line_at(image, 50, self.SIDES) == (loop_color(0), 12)
        assert _line_at(image, 150, self.SIDES) == (WAITING_COLOR, 11)

    def test_one_pixel_wide_the_others_too(self, stored):
        stored.set("player/loop_mark_width", 1)

        assert loop_mark_widths() == (1, 1)


def _contrast(a, b):
    def luminance(color):
        def channel(c):
            c /= 255
            return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

        q = QColor(color)
        return (
            0.2126 * channel(q.red())
            + 0.7152 * channel(q.green())
            + 0.0722 * channel(q.blue())
        )

    high, low = sorted((luminance(a), luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


class TestLoopColours:
    """Told apart from one another, and seen on any bar: the black edge
    against the bar at least 3:1, as WCAG asks of a graphic, and each colour
    against its edge."""

    BARS = (
        BAR_PROGRESS_COLOR,
        BAR_PROGRESS_COLOR_ON_RED,
        BAR_SELECT_COLOR,
        "#f2f2f2",
        "#ffffff",
    )

    @pytest.mark.parametrize("bar", BARS)
    def test_the_edge_stands_out_on_every_bar(self, bar):
        assert _contrast(LOOP_MARK_EDGE_COLOR, bar) >= 3

    @pytest.mark.parametrize("color", LOOP_COLORS)
    def test_each_colour_stands_out_on_its_edge(self, color):
        assert _contrast(color, LOOP_MARK_EDGE_COLOR) >= 4.5

    def test_none_red_pink_or_the_bookmarks_amber(self):
        for color in LOOP_COLORS:
            hue = QColor(color).hue()
            # white has none
            # red and pink round 0, the bookmarks amber at 40
            assert hue == -1 or 50 <= hue <= 290, color

    def test_all_apart(self):
        assert len(set(LOOP_COLORS)) == len(LOOP_COLORS) >= 5

    def test_round_again_past_the_last(self):
        assert loop_color(len(LOOP_COLORS)) == loop_color(0)


class TestSeeThrough:
    def test_the_title_lets_half_the_picture_through(self):
        title = OverlayLabel()

        assert title.fill_color.alphaF() == pytest.approx(0.5, abs=0.01)

        title.close()

    def test_the_parameters_button_beside_it_as_much(self):
        from gridplayer.widgets.video_overlay_buttons import (
            OverlayExitButton,
            OverlayParametersButton,
        )

        parameters = OverlayParametersButton()
        close = OverlayExitButton()

        assert parameters.fill_color.alphaF() == pytest.approx(0.5, abs=0.01)
        assert close.fill_color.alphaF() == pytest.approx(0.7, abs=0.01)

        parameters.close()
        close.close()

    def test_the_other_boxes_keep_theirs(self, seek_bar):
        assert BOX_FILL_ALPHA == 0.7
        assert seek_bar.fill_color.alphaF() == pytest.approx(0.7, abs=0.01)


class TestPastFull:
    """A video whose volume may go past 100%: the bar spans to its maximum."""

    def test_its_volume_over_the_whole_reach(self, volume_bar):
        volume_bar.set_volume(1.5, 2.0)

        assert volume_bar.position == 0.75

    def test_past_100_lighter_and_100_marked(self, volume_bar):
        volume_bar.set_volume(2.0, 2.0)

        image = _over_dark_picture(volume_bar)
        middle = image.width() // 2
        full = volume_bar._full_y()

        below = QColor(image.pixel(middle, full + 10))
        above = QColor(image.pixel(middle, full - 10))
        mark = QColor(image.pixel(middle, full))

        assert below.name() == volume_bar.color_progress.name()
        assert above.name() != below.name()
        assert above.lightness() > below.lightness()
        assert mark.name() == volume_bar.color_full_mark.name()

    def test_nothing_marked_with_nothing_past_100(self, volume_bar):
        volume_bar.set_volume(1.0, 1.0)

        image = _over_dark_picture(volume_bar)
        middle = image.width() // 2

        assert {QColor(image.pixel(middle, y)).name() for y in range(10, 80)} == {
            volume_bar.color_progress.name()
        }

    def test_a_drag_near_100_held_to_it(self, volume_bar):
        volume_bar.set_volume(0.5, 2.0)
        picked = []
        volume_bar.position_changed.connect(picked.append)

        full = volume_bar._full_y()
        volume_bar._update_position(full + 2)
        volume_bar._update_position(full - 23)

        assert picked == [1.0, pytest.approx(1.5, abs=0.01)]
