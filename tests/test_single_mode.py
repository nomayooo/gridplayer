from types import SimpleNamespace

import pytest
from PyQt6.QtCore import QPoint, QPointF, QSettings, Qt
from PyQt6.QtGui import QRegion
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QWidget

from gridplayer.models.grid_state import GridState
from gridplayer.params.static import NO_FILL_LIMIT, GridMode, StripMode, StripSide
from gridplayer.player.managers.grid import GridManager
from gridplayer.player.managers.single_mode import SingleModeManager
from gridplayer.playlist_settings import PlaylistSettings
from gridplayer.settings import Settings
from gridplayer.utils.drop_zone import DropIndicator
from gridplayer.utils.layout.boxes import Weights
from gridplayer.utils.layout.strip import strip_weights
from gridplayer.widgets.strip_handle import StripHandle


@pytest.fixture(scope="module", autouse=True)
def _qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def _isolated_settings(tmp_path):
    settings = Settings()
    settings.settings = QSettings(
        str(tmp_path / "test.ini"), QSettings.Format.IniFormat
    )


def _block(mocker, *, block_id, is_paused, is_stopped=False):
    vb = mocker.Mock()
    vb.id = block_id
    vb.video_id = block_id
    vb.video_params.is_paused = is_paused
    vb.is_stopped = is_stopped
    return vb


def _manager(mocker, blocks, active, pause_background=True):
    ctx = SimpleNamespace(
        is_single_mode=False,
        is_pause_background_videos=pause_background,
        active_block=active,
        video_blocks=_Cells(blocks),
        commands=SimpleNamespace(
            grid_cell_count=lambda: len(blocks),
            layout_order=lambda: [vb.video_id for vb in blocks],
        ),
    )
    manager = SingleModeManager(context=ctx)
    manager._ctx.is_pause_background_videos = pause_background
    return manager


def test_single_mode_pauses_only_playing_background(mocker):
    active = _block(mocker, block_id="a", is_paused=False)
    playing = _block(mocker, block_id="b", is_paused=False)
    paused = _block(mocker, block_id="c", is_paused=True)
    stopped = _block(mocker, block_id="d", is_paused=True, is_stopped=True)
    manager = _manager(mocker, [active, playing, paused, stopped], active)

    manager.single_mode_on()

    playing.set_pause.assert_called_once_with(True)
    paused.set_pause.assert_not_called()
    stopped.set_pause.assert_not_called()
    stopped.stop_playback.assert_not_called()
    playing.hide.assert_called_once()
    paused.hide.assert_called_once()
    stopped.hide.assert_called_once()


def test_single_mode_off_resumes_only_paused_playing(mocker):
    active = _block(mocker, block_id="a", is_paused=False)
    playing = _block(mocker, block_id="b", is_paused=False)
    stopped = _block(mocker, block_id="d", is_paused=True, is_stopped=True)
    manager = _manager(mocker, [active, playing, stopped], active)
    manager.single_mode_on()
    playing.set_pause.reset_mock()

    manager.single_mode_off()

    playing.set_pause.assert_called_once_with(False)
    stopped.set_pause.assert_not_called()
    stopped.stop_playback.assert_not_called()


def test_single_mode_does_not_pause_when_setting_off(mocker):
    active = _block(mocker, block_id="a", is_paused=False)
    playing = _block(mocker, block_id="b", is_paused=False)
    manager = _manager(mocker, [active, playing], active, pause_background=False)

    manager.single_mode_on()

    playing.set_pause.assert_not_called()
    playing.hide.assert_called_once()


class _Cell(QWidget):
    """A video as the grid sees one, noting every size it is given."""

    picture_shape = None

    def __init__(self, video_id, parent):
        super().__init__(parent)
        self.id = video_id
        self.video_id = video_id
        self.sizes = []
        # its overlay's buttons that size its cell, none here
        self.cell_size = SimpleNamespace(
            set_sizable=lambda *_args: None, forget_steps=lambda: None
        )
        # the fill limits it was given, shown big and not
        self.fill_limits = []
        self.view = SimpleNamespace(set_fill_limit=self.fill_limits.append)
        # how much of its overlay is cut away
        self.covered = QRegion()
        self.overlay = SimpleNamespace(
            set_covered=lambda region: setattr(self, "covered", region)
        )
        self.video_params = SimpleNamespace(is_paused=False)

    def set_pause(self, paused):
        self.video_params.is_paused = paused

    def set_pause_settled(self, paused):
        self.video_params.is_paused = paused

    def resizeEvent(self, event):
        self.sizes.append((event.size().width(), event.size().height()))


class _Cells:
    def __init__(self, cells):
        self._cells = cells

    @property
    def video_ids(self):
        return [c.video_id for c in self._cells]

    def __bool__(self):
        return bool(self._cells)

    def __iter__(self):
        return iter(self._cells)

    def __len__(self):
        return len(self._cells)

    def by_video_id(self, video_id):
        return next((c for c in self._cells if c.video_id == video_id), None)

    def blocks_for_ids(self, video_ids):
        return [self.by_video_id(i) for i in video_ids if self.by_video_id(i)]


@pytest.mark.parametrize(
    "grid_state",
    [
        GridState(mode=GridMode.AUTO_ROWS, is_fit=True, size=0),
        GridState(mode=GridMode.FIXED, rows=3, cols=3, preallocate=True),
    ],
    ids=["auto", "fixed_with_empty_cells"],
)
@pytest.mark.parametrize("single", [0, 4])
def test_leaving_single_mode_resizes_only_the_single_video_once(grid_state, single):
    """No video is laid out in a grid it is not going to end up in.

    A hardware video holds back a resize that comes right after another,
    so one shown at an in-between size stays drawn at that size for a while.
    """
    window, cells, _ctx, _grid, single_mode = _grid_and_single_mode(
        single, grid_state, is_pause_background=False
    )
    in_grid = [c.geometry() for c in cells]

    single_mode.single_mode_on()
    QApplication.processEvents()
    assert cells[single].size() == window.size()
    for cell in cells:
        cell.sizes.clear()

    single_mode.single_mode_off()

    assert [c.geometry() for c in cells] == in_grid
    assert all(c.isVisible() for c in cells)
    expected = in_grid[single].size()
    assert cells[single].sizes == [(expected.width(), expected.height())]
    assert [c.sizes for n, c in enumerate(cells) if n != single] == [[]] * 5

    window.close()


def _grid_and_single_mode(single, grid_state, *, is_pause_background):
    # six videos in a wide window
    window = QWidget()
    window.resize(1200 + StripHandle.bar_width, 700)
    cells = [_Cell(f"v{n}", window) for n in range(6)]
    ctx = SimpleNamespace(
        is_single_mode=False,
        is_shuffle_on_load=False,
        active_block=cells[single],
        video_blocks=_Cells(cells),
    )
    grid = GridManager(context=ctx, parent=window)
    single_mode = SingleModeManager(context=ctx)
    ctx.is_pause_background_videos = is_pause_background
    ctx.commands = SimpleNamespace(
        grid_cell_count=lambda: grid.grid_dimensions.max_size,
        remove_video_blocks=lambda *_a: None,
        single_mode_video=single_mode.single_mode_video,
        update_active_under_mouse=lambda: None,
        strip_videos=single_mode.strip_videos,
        forget_strip_share=grid.forget_strip_share,
        toggle_strip_collapsed=single_mode.toggle_collapsed,
        layout_order=lambda: grid._layout.order(),
    )
    grid.layout_changed.connect(grid.reload_video_grid)
    single_mode.mode_changed.connect(grid.on_single_mode_changed)

    grid.set_grid_state(grid_state)
    window.show()
    QApplication.processEvents()
    return window, cells, ctx, grid, single_mode


def _strip_grid(single=0, mode=StripMode.SWAP):
    # six videos in a wide window, the strip on
    PlaylistSettings().set("playlist/single_mode_strip", mode)
    return _grid_and_single_mode(
        single, GridState(mode=GridMode.AUTO_ROWS, size=0), is_pause_background=True
    )


def test_the_strip_shows_the_others_small_beside_the_big_one():
    window, cells, _ctx, _grid, single_mode = _strip_grid(single=2)

    single_mode.single_mode_on()
    QApplication.processEvents()

    assert all(c.isVisible() for c in cells)
    big = cells[2].geometry()
    assert big.left() == 0
    assert big.height() == window.height()
    for cell in cells[:2] + cells[3:]:
        assert cell.geometry().left() >= big.right()
        assert cell.width() < big.width() / 2
    window.close()


def test_show_big_on_one_of_the_strip_shows_it_big():
    window, cells, ctx, _grid, single_mode = _strip_grid()
    single_mode.single_mode_on()

    ctx.active_block = cells[3]
    assert single_mode.is_active_in_strip()
    single_mode.show_big()
    QApplication.processEvents()

    assert ctx.is_single_mode
    assert single_mode.single_mode_video() is cells[3]
    assert cells[3].geometry().left() == 0
    assert cells[0].geometry().left() > 0
    window.close()


@pytest.mark.parametrize("is_paused", [True, False])
def test_shown_big_it_plays_paused_before_or_not(is_paused):
    window, cells, ctx, _grid, single_mode = _strip_grid()
    single_mode.single_mode_on()
    cells[1].video_params.is_paused = True
    cells[3].video_params.is_paused = is_paused

    ctx.active_block = cells[3]
    single_mode.show_big()

    assert not cells[3].video_params.is_paused
    # the one big till then paused, the others as they were
    assert cells[0].video_params.is_paused
    assert cells[1].video_params.is_paused
    assert not cells[2].video_params.is_paused
    window.close()


def test_only_the_big_one_is_cropped_as_far_as_the_playlist_allows():
    window, cells, ctx, _grid, single_mode = _strip_grid()

    single_mode.single_mode_on()

    assert cells[0].fill_limits == [20]
    assert all(not cell.fill_limits for cell in cells[1:])

    ctx.active_block = cells[3]
    single_mode.show_big()

    assert cells[0].fill_limits == [20, NO_FILL_LIMIT]
    assert cells[3].fill_limits == [20]

    PlaylistSettings().set("playlist/single_mode_crop", 50)
    single_mode.apply_crop()

    assert cells[3].fill_limits == [20, 50]

    single_mode.single_mode_off()

    assert cells[3].fill_limits == [20, 50, NO_FILL_LIMIT]
    assert all(not cell.fill_limits for cell in cells[1:3] + cells[4:])
    window.close()


def test_the_menu_picks_how_much_the_big_one_may_be_cut(mocker):
    first = _block(mocker, block_id="a", is_paused=False)
    second = _block(mocker, block_id="b", is_paused=False)
    manager = _manager(mocker, [first, second], first)
    commands = manager.commands
    manager.single_mode_on()

    assert commands["is_single_mode_crop_set_to"](20)

    commands["set_single_mode_crop"](NO_FILL_LIMIT)

    assert commands["is_single_mode_crop_set_to"](NO_FILL_LIMIT)
    assert PlaylistSettings().get("playlist/single_mode_crop") == NO_FILL_LIMIT
    first.view.set_fill_limit.assert_called_with(NO_FILL_LIMIT)
    second.view.set_fill_limit.assert_not_called()


def test_the_next_video_big_with_no_strip_takes_the_crop(mocker):
    first = _block(mocker, block_id="a", is_paused=False)
    second = _block(mocker, block_id="b", is_paused=False)
    manager = _manager(mocker, [first, second], first)
    manager.single_mode_on()

    manager.next_single_video()

    first.view.set_fill_limit.assert_has_calls(
        [mocker.call(20), mocker.call(NO_FILL_LIMIT)]
    )
    second.view.set_fill_limit.assert_called_once_with(20)


def test_single_mode_is_left_from_one_of_the_strip_too():
    window, cells, ctx, _grid, single_mode = _strip_grid()
    single_mode.single_mode_on()

    ctx.active_block = cells[3]
    single_mode.toggle_single_video()

    assert not ctx.is_single_mode
    window.close()


def test_show_big_shows_one_of_the_strip_big_and_nothing_else():
    window, cells, ctx, _grid, single_mode = _strip_grid()
    single_mode.single_mode_on()

    # on the big one, nothing
    ctx.active_block = cells[0]
    assert not single_mode.is_active_in_strip()
    single_mode.show_big()
    assert single_mode.single_mode_video() is cells[0]

    ctx.active_block = cells[4]
    single_mode.show_big()
    QApplication.processEvents()
    assert ctx.is_single_mode
    assert single_mode.single_mode_video() is cells[4]
    assert cells[4].geometry().left() == 0

    # out of Single Mode, nothing
    single_mode.single_mode_off()
    ctx.active_block = cells[2]
    single_mode.show_big()
    assert not ctx.is_single_mode
    window.close()


def test_next_video_takes_the_big_place_and_the_rest_of_the_strip_plays_on(mocker):
    window, cells, _ctx, _grid, single_mode = _strip_grid()
    for cell in cells:
        cell.video_params = SimpleNamespace(is_paused=False)
        cell.set_pause = mocker.Mock()

    single_mode.single_mode_on()
    single_mode.next_single_video()
    QApplication.processEvents()

    assert single_mode.single_mode_video() is cells[1]
    assert cells[1].geometry().left() == 0
    # back in the strip, the one big before is paused; pause background
    # videos is on too, but none is out of sight
    assert [c.video_params.is_paused for c in cells] == [True] + [False] * 5
    for cell in cells:
        cell.set_pause.assert_not_called()

    # the strip off: the others out of sight, paused
    single_mode.choose_strip(StripMode.OFF)
    QApplication.processEvents()
    assert [c.isVisible() for c in cells] == [False, True, False, False, False, False]
    cells[0].set_pause.assert_not_called()
    cells[2].set_pause.assert_called_once_with(True)
    window.close()


def test_with_mixed_shapes_the_strip_stays_as_it_is_through_a_swap():
    window, cells, ctx, _grid, single_mode = _strip_grid()
    for cell, shape in zip(cells, (16 / 9, 9 / 16, 4 / 3, 9 / 16, 21 / 9, 1.0)):
        cell.picture_shape = shape
    single_mode.single_mode_on()
    QApplication.processEvents()
    before = {cell.video_id: cell.geometry() for cell in cells}

    # one of the strip shown big
    ctx.active_block = cells[3]
    single_mode.show_big()
    QApplication.processEvents()

    after = {cell.video_id: cell.geometry() for cell in cells}
    # the two trade places, the rest of the strip where it was
    assert after["v3"] == before["v0"]
    assert after["v0"] == before["v3"]
    for video_id in ("v1", "v2", "v4", "v5"):
        assert after[video_id] == before[video_id]

    # and back by Next Video in the grid's order: v4 from its own tile
    single_mode.next_single_video()
    QApplication.processEvents()
    again = {cell.video_id: cell.geometry() for cell in cells}
    assert again["v4"] == before["v0"]
    assert again["v3"] == before["v4"]
    window.close()


def _held_in_sight(grid):
    return [place for place in grid._held_places if place.isVisible()]


def _tiles(cells, grid):
    # where each video is, and the big one's place held
    held = grid._held_places[0]
    return {cell.video_id: cell.geometry() for cell in cells}, (
        held.geometry() if held.isVisible() else None,
        held.video_block,
    )


def test_the_fixed_strip_keeps_every_video_in_its_place():
    window, cells, ctx, grid, single_mode = _strip_grid(mode=StripMode.FIXED)
    single_mode.single_mode_on()
    QApplication.processEvents()
    before, (held, held_video) = _tiles(cells, grid)

    # the big one's place held in the strip, first in the grid's order
    big = before["v0"]
    assert big.left() == 0
    assert held_video is cells[0]
    assert held.left() > big.right()
    strip = [held] + [before[f"v{n}"] for n in range(1, 6)]
    assert len({(r.left(), r.top()) for r in strip}) == 6
    assert all(r.width() == held.width() for r in strip)
    # pointing at it is pointing at the big one
    centre = window.mapToGlobal(held.center())
    assert grid.strip_held_video_at(centre) is cells[0]

    # one of the strip shown big: only the big one and the held place move
    ctx.active_block = cells[3]
    single_mode.show_big()
    QApplication.processEvents()
    after, (held_after, held_video) = _tiles(cells, grid)

    assert after["v3"] == big
    assert held_video is cells[3]
    assert held_after == before["v3"]
    assert after["v0"] == held
    for video_id in ("v1", "v2", "v4", "v5"):
        assert after[video_id] == before[video_id]

    # Next Video walks the strip in its order
    single_mode.next_single_video()
    QApplication.processEvents()
    again, (held_again, held_video) = _tiles(cells, grid)
    assert held_video is cells[4]
    assert held_again == before["v4"]
    assert again["v3"] == before["v3"]
    window.close()


def test_the_strip_mode_menu_switches_between_the_strips_and_off():
    window, cells, ctx, grid, single_mode = _strip_grid()
    ctx.is_pause_background_videos = False
    single_mode.single_mode_on()
    QApplication.processEvents()
    assert not _held_in_sight(grid)

    single_mode.choose_strip(StripMode.FIXED)
    QApplication.processEvents()
    assert single_mode.strip_mode() == StripMode.FIXED
    assert _held_in_sight(grid)
    assert all(c.isVisible() for c in cells)

    single_mode.choose_strip(StripMode.SWAP)
    QApplication.processEvents()
    assert single_mode.strip_mode() == StripMode.SWAP
    assert not _held_in_sight(grid)

    # the one that is on, picked again: still on
    single_mode.choose_strip(StripMode.SWAP)
    QApplication.processEvents()
    assert single_mode.strip_mode() == StripMode.SWAP

    single_mode.choose_strip(StripMode.OFF)
    QApplication.processEvents()
    assert single_mode.strip_mode() == StripMode.OFF
    assert [c.isVisible() for c in cells] == [True] + [False] * 5

    single_mode.choose_strip(StripMode.FIXED)
    single_mode.single_mode_off()
    QApplication.processEvents()
    assert not _held_in_sight(grid)
    assert all(c.isVisible() for c in cells)
    window.close()


def test_the_strip_side_menu_moves_the_strip():
    window, cells, _ctx, _grid, single_mode = _strip_grid()
    single_mode.single_mode_on()
    QApplication.processEvents()
    assert cells[0].geometry().left() == 0

    single_mode.choose_strip_side(StripSide.LEFT)
    QApplication.processEvents()
    assert cells[0].geometry().right() == window.width() - 1
    for cell in cells[1:]:
        assert cell.geometry().right() < cells[0].geometry().left()

    single_mode.choose_strip_side(StripSide.TOP)
    QApplication.processEvents()
    assert cells[0].geometry().bottom() == window.height() - 1
    for cell in cells[1:]:
        assert cell.geometry().bottom() < cells[0].geometry().top()
    window.close()


def test_with_no_video_under_the_pointer_single_mode_is_left():
    # a gap at the end of the strip
    window, _cells, ctx, _grid, single_mode = _strip_grid()
    single_mode.single_mode_on()
    ctx.active_block = None

    single_mode.toggle_single_video()

    assert not ctx.is_single_mode
    window.close()


def test_a_closed_big_video_is_not_laid_out():
    window, cells, ctx, _grid, single_mode = _strip_grid(mode=StripMode.FIXED)
    single_mode.single_mode_on()
    assert single_mode.strip_videos() is not None

    ctx.video_blocks._cells.remove(cells[0])
    assert single_mode.strip_videos() is None
    window.close()


def test_undo_goes_past_a_step_that_changes_nothing_in_sight():
    window, _cells, _ctx, grid, single_mode = _strip_grid()
    grid.set_grid_state(GridState(mode=GridMode.FIXED, rows=2, cols=3))
    QApplication.processEvents()

    # the grid's lines moved, then the strip's edge in Single Mode
    grid.begin_grid_change()
    grid.set_grid_weights(Weights(cols=(2, 1, 1)))
    grid.end_grid_change()
    single_mode.single_mode_on()
    grid.begin_grid_change()
    grid.set_grid_weights(strip_weights(0.3))
    grid.end_grid_change()
    single_mode.single_mode_off()
    QApplication.processEvents()

    # back in the grid, one undo takes the grid's lines back
    grid.cmd_undo_grid()
    assert grid.grid_state().col_weights == []
    assert grid.grid_state().strip_share is None
    window.close()


def _wheel_at(widget, dy=-120):
    at = widget.mapToGlobal(widget.rect().center())
    return SimpleNamespace(
        globalPosition=lambda: QPointF(at), angleDelta=lambda: QPoint(0, dy)
    )


def test_the_vertical_strip_scrolls_by_the_wheel_over_it():
    window, cells, _ctx, grid, single_mode = _strip_grid(mode=StripMode.VERTICAL)
    single_mode.single_mode_on()
    QApplication.processEvents()

    tops = [c.geometry().top() for c in cells[1:]]
    height = cells[1].height()
    assert tops == [height * n for n in range(5)]
    assert grid._strip_bar.isVisible()

    assert grid.scroll_strip(_wheel_at(cells[1]))
    assert cells[1].geometry().top() == -round(height / 2)
    # its overlay cut at the window's edge
    above = QRegion(0, 0, cells[1].width(), round(height / 2))
    assert cells[1].covered == above
    assert cells[2].covered.isEmpty()
    # not over the big one
    assert not grid.scroll_strip(_wheel_at(cells[0]))

    # out of Single Mode and back, at the top again
    single_mode.single_mode_off()
    assert not grid._strip_bar.isVisible()
    assert all(c.covered.isEmpty() for c in cells)
    single_mode.single_mode_on()
    assert cells[1].geometry().top() == 0
    window.close()


def test_the_wheel_is_not_the_strip_s_where_all_of_it_is_in_sight():
    window, cells, _ctx, grid, single_mode = _strip_grid(mode=StripMode.SWAP)
    single_mode.single_mode_on()
    assert not grid.scroll_strip(_wheel_at(cells[1]))

    single_mode.choose_strip(StripMode.VERTICAL)
    # narrow enough for five in sight
    grid.set_grid_weights(strip_weights(0.15))
    QApplication.processEvents()
    assert not grid.scroll_strip(_wheel_at(cells[1]))
    window.close()


def test_the_vertical_strip_goes_on_the_left_or_right_alone():
    window, _cells, _ctx, _grid, single_mode = _strip_grid(mode=StripMode.VERTICAL)

    sides = {s for s in StripSide if single_mode.is_strip_side_available(s)}
    assert sides == {StripSide.AUTO, StripSide.RIGHT, StripSide.LEFT}

    PlaylistSettings().set("playlist/single_mode_strip", StripMode.SWAP)
    assert all(single_mode.is_strip_side_available(s) for s in StripSide)
    window.close()


@pytest.mark.parametrize("mode", [StripMode.SWAP, StripMode.FIXED, StripMode.VERTICAL])
def test_the_strip_is_as_wide_as_set(mode):
    window, cells, _ctx, grid, single_mode = _strip_grid(mode=mode)
    single_mode.single_mode_on()

    PlaylistSettings().set("playlist/single_mode_strip_width", 50)
    single_mode.apply_strip()
    QApplication.processEvents()
    assert cells[0].width() == pytest.approx(600, abs=1)

    # moved by hand, kept through its other settings
    grid.set_grid_weights(strip_weights(0.2))
    PlaylistSettings().set("playlist/single_mode_strip_columns", 2)
    single_mode.apply_strip()
    QApplication.processEvents()
    assert cells[0].width() == pytest.approx(960, abs=1)

    # until another width is set
    PlaylistSettings().set("playlist/single_mode_strip_width", 30)
    single_mode.apply_strip()
    QApplication.processEvents()
    assert cells[0].width() == pytest.approx(840, abs=1)
    assert grid.grid_state().strip_share is None
    window.close()


@pytest.mark.parametrize("mode", [StripMode.SWAP, StripMode.VERTICAL])
def test_the_strip_is_in_the_columns_set(mode):
    window, cells, _ctx, _grid, single_mode = _strip_grid(mode=mode)
    single_mode.single_mode_on()

    PlaylistSettings().set("playlist/single_mode_strip_columns", 2)
    single_mode.apply_strip()
    QApplication.processEvents()

    lefts = [c.geometry().left() for c in cells[1:]]
    assert sorted(lefts.count(left) for left in set(lefts)) == [2, 3]
    window.close()


ALL_STRIPS = pytest.mark.parametrize(
    "mode", [StripMode.SWAP, StripMode.FIXED, StripMode.VERTICAL]
)


def _at(widget, x, y):
    # a point on the screen, in shares of the widget
    return widget.mapToGlobal(QPoint(int(widget.width() * x), int(widget.height() * y)))


@ALL_STRIPS
def test_the_strip_is_hidden_and_shown_again_by_its_handle(mode):
    window, cells, _ctx, grid, single_mode = _strip_grid(mode=mode)
    single_mode.single_mode_on()
    cells[2].video_params.is_paused = True
    handle = grid._strip_handle
    QApplication.processEvents()
    before = [c.geometry() for c in cells]
    assert handle.isVisible()
    assert handle.geometry().right() == window.width() - 1

    QTest.mouseClick(handle, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert [c.isVisible() for c in cells] == [True] + [False] * 5
    assert not _held_in_sight(grid)
    assert not grid._strip_bar.isVisible()
    assert cells[0].width() == 1200
    # out of sight, paused as those behind the one big video are
    assert all(c.video_params.is_paused for c in cells[1:])
    assert grid.movable_lines() is None

    QTest.mouseClick(handle, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert [c.geometry() for c in cells] == before
    assert all(c.isVisible() for c in (cells[0], cells[1]))
    # as they were
    assert [c.video_params.is_paused for c in cells] == [False, False, True] + [
        False
    ] * 3
    window.close()


@ALL_STRIPS
def test_one_dragged_from_the_strip_is_big_beside_the_big_one(mode):
    window, cells, ctx, grid, single_mode = _strip_grid(mode=mode)
    single_mode.single_mode_on()
    cells[3].video_params.is_paused = True
    QApplication.processEvents()

    # over the strip, nowhere to go
    assert grid.big_drop_at(cells[3], _at(cells[2], 0.5, 0.5)) is None

    # under it rather than beside it, where they show larger so
    drop = grid.big_drop_at(cells[3], _at(cells[0], 0.1, 0.9))
    assert (drop.cell, drop.place) == (cells[0], 1)
    assert drop.indicator == DropIndicator.ARROW_DOWN
    single_mode.enlarge(cells[3], drop.place)
    QApplication.processEvents()

    upper, lower = cells[0].geometry(), cells[3].geometry()
    assert upper.size() == lower.size()
    assert (upper.top(), lower.bottom()) == (0, window.height() - 1)
    assert not cells[0].video_params.is_paused
    assert not cells[3].video_params.is_paused
    assert len(_held_in_sight(grid)) == (2 if mode == StripMode.FIXED else 0)
    assert all(c.isVisible() for c in cells[:2])

    # one picked now takes the place of the last, the first staying
    ctx.active_block = cells[4]
    single_mode.show_big()
    assert single_mode.strip_videos().big == [cells[0], cells[4]]
    assert cells[3].video_params.is_paused
    # and Next Video goes past those big already
    single_mode.next_single_video()
    single_mode.next_single_video()
    assert single_mode.strip_videos().big == [cells[0], cells[1]]
    window.close()


@ALL_STRIPS
def test_a_big_one_closed_goes_back_in_the_strip(mode):
    window, cells, ctx, grid, single_mode = _strip_grid(mode=mode)
    single_mode.single_mode_on()
    QApplication.processEvents()
    before = [c.geometry() for c in cells]

    single_mode.enlarge(cells[3], 0)
    assert single_mode.strip_videos().big == [cells[3], cells[0]]
    # one in the strip is for closing
    assert not single_mode.put_back(cells[1])

    # dragged back, over the strip alone
    assert grid.big_drop_at(cells[3], _at(cells[0], 0.5, 0.5)) is None
    drop = grid.big_drop_at(cells[3], _at(cells[1], 0.5, 0.5))
    assert (drop.cell, drop.place) == (cells[1], None)

    assert single_mode.put_back(cells[3])
    QApplication.processEvents()
    assert [c.geometry() for c in cells] == before
    assert cells[3].video_params.is_paused
    assert not cells[0].video_params.is_paused

    # the last one too, the strip hidden till then
    single_mode.toggle_collapsed()
    assert single_mode.put_back(cells[0])
    QApplication.processEvents()
    assert ctx.is_single_mode
    assert single_mode.single_mode_video() is None
    assert grid._no_big.isVisible()
    assert all(c.isVisible() for c in cells) or mode == StripMode.VERTICAL
    assert single_mode.strip_videos().strip == cells

    # one dragged there, or picked, is big again
    drop = grid.big_drop_at(cells[2], _at(grid._no_big, 0.5, 0.5))
    assert (drop.cell, drop.place) == (grid._no_big, 0)
    ctx.active_block = cells[2]
    single_mode.show_big()
    QApplication.processEvents()
    assert not grid._no_big.isVisible()
    assert cells[2].geometry() == before[0]
    window.close()


def test_with_no_strip_a_big_one_is_closed():
    window, cells, _ctx, _grid, single_mode = _strip_grid(mode=StripMode.OFF)
    assert not single_mode.put_back(cells[0])
    single_mode.single_mode_on()
    assert not single_mode.put_back(cells[0])
    assert not single_mode.is_strip_there()
    window.close()


@pytest.mark.parametrize("is_any_big", [True, False])
def test_the_strip_turned_off_leaves_one_big(is_any_big):
    window, cells, _ctx, grid, single_mode = _strip_grid()
    single_mode.single_mode_on()
    if is_any_big:
        single_mode.enlarge(cells[3], 1)
    else:
        single_mode.put_back(cells[0])

    single_mode.choose_strip(StripMode.OFF)
    QApplication.processEvents()

    big = cells[3] if is_any_big else cells[0]
    assert [c for c in cells if c.isVisible()] == [big]
    assert big.size() == window.size()
    assert not grid._strip_handle.isVisible()
    assert not grid._no_big.isVisible()

    single_mode.single_mode_off()
    QApplication.processEvents()
    assert all(c.isVisible() for c in cells)
    assert all(c.fill_limits[-1:] in ([], [NO_FILL_LIMIT]) for c in cells)
    window.close()
