"""A video dragged from Single Mode's strip by the desktop's own drag, as on
Windows and macOS: it stays this window's, and drops where the pointer is."""

from types import SimpleNamespace

import pytest
from PyQt6.QtCore import QMimeData, QPoint, QPointF
from PyQt6.QtWidgets import QApplication, QWidget

from gridplayer.player.managers.drag_n_drop import DragNDropManager
from gridplayer.player.managers.grid import BigDrop
from gridplayer.utils.drop_zone import DropIndicator
from gridplayer.utils.files import extract_mime_uris, mime_has_video


@pytest.fixture(scope="module", autouse=True)
def _qapp():
    return QApplication.instance() or QApplication([])


class _Block:
    def __init__(self):
        self.indicators = []

    def set_drop_indicator(self, indicator):
        self.indicators.append(indicator)


class _Event:
    def __init__(self, mime_data):
        self._mime_data = mime_data
        self.is_accepted = False

    def mimeData(self):
        return self._mime_data

    def position(self):
        return QPointF(5, 5)

    def acceptProposedAction(self):
        self.is_accepted = True


@pytest.fixture
def dragged(mocker):
    window = QWidget()
    big, small = _Block(), _Block()
    commands = mocker.MagicMock()
    ctx = SimpleNamespace(
        is_single_mode=True,
        is_drag_ui=True,
        active_block=small,
        video_blocks=[big, small],
        commands=commands,
    )
    manager = DragNDropManager(context=ctx, parent=window)
    drag = manager._make_qdrag(small)
    return SimpleNamespace(
        manager=manager,
        mime=drag.mimeData(),
        window=window,
        ctx=ctx,
        big=big,
        small=small,
        commands=commands,
    )


def _over_and_dropped(dragged, drop):
    dragged.commands.big_drop_at.return_value = drop
    event = _Event(dragged.mime)
    assert dragged.manager.dragEnterEvent(event, dragged.window)
    assert event.is_accepted
    dragged.manager.dropEvent(_Event(dragged.mime), dragged.window)
    # the desktop's drag is over before what it did
    dragged.manager._strip_drag = None
    QApplication.processEvents()


def test_no_other_window_takes_it(dragged):
    assert not extract_mime_uris(dragged.mime)
    assert not mime_has_video(dragged.mime)


def test_dropped_beside_the_big_one_it_is_big_too(dragged):
    _over_and_dropped(dragged, BigDrop(dragged.big, DropIndicator.ARROW_RIGHT, 1))

    point = dragged.window.mapToGlobal(QPoint(5, 5))
    dragged.commands.big_drop_at.assert_called_with(dragged.small, point)
    dragged.commands.enlarge.assert_called_once_with(dragged.small, 1)
    dragged.commands.layout_drop.assert_not_called()
    assert dragged.big.indicators == [DropIndicator.ARROW_RIGHT, DropIndicator.NONE]


def test_dropped_on_the_strip_it_is_put_back(dragged):
    _over_and_dropped(dragged, BigDrop(None, DropIndicator.DOT, None))

    dragged.commands.put_back_in_strip.assert_called_once_with(dragged.small)
    dragged.commands.enlarge.assert_not_called()


@pytest.mark.parametrize("is_closed", [True, False])
def test_dropped_nowhere_or_closed_meanwhile_nothing_is_done(dragged, is_closed):
    drop = BigDrop(dragged.big, DropIndicator.ARROW_RIGHT, 1) if is_closed else None
    if is_closed:
        dragged.ctx.video_blocks.remove(dragged.small)

    _over_and_dropped(dragged, drop)

    dragged.commands.enlarge.assert_not_called()
    dragged.commands.put_back_in_strip.assert_not_called()
    dragged.commands.layout_drop.assert_not_called()


def test_a_drag_out_of_single_mode_is_a_video_of_the_grid(dragged, mocker):
    dragged.manager._strip_drag = None
    dragged.ctx.is_single_mode = False
    mocker.patch(
        "gridplayer.player.managers.drag_n_drop.cell_mime_data",
        return_value=QMimeData(),
    )
    block = SimpleNamespace(drag_data=None, media_list=None)

    dragged.manager._make_qdrag(block)

    assert dragged.manager._strip_drag is None
