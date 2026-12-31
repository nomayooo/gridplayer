"""Single Mode's strip hidden and shown by its handle; a video dragged from
it to beside the big one, both playing; and a big one closed, by its action
or its button, put back in the strip rather than closed, the last one too.
"""

from PyQt6.QtCore import QEvent, QPoint, QPointF, Qt
from PyQt6.QtGui import QCursor, QMouseEvent
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from gridplayer.params import env


def _big(d):
    return d.ctx.commands.strip_videos().big


def _at(widget, x, y) -> QPoint:
    return widget.mapToGlobal(
        QPoint(round(widget.width() * x), round(widget.height() * y))
    )


def _drag(d, cell, to: QPoint, name=None):
    """By the mouse where a drag is the player's own; elsewhere the desktop's
    would wait for a real button, so the same one is begun by hand."""

    dnd = d.player._managers_inst["drag_n_drop"]
    start = _at(cell, 0.5, 0.5)
    QCursor.setPos(start)
    d.ctx.active_block = cell
    d.pump(0.2)
    target = QApplication.widgetAt(start) or cell

    def send(kind, at, button, buttons):
        QCursor.setPos(at)
        QApplication.sendEvent(
            target,
            QMouseEvent(
                kind,
                QPointF(target.mapFromGlobal(at)),
                QPointF(at),
                button,
                buttons,
                Qt.KeyboardModifier.NoModifier,
            ),
        )

    left, none = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton
    if env.IS_LINUX:
        send(QEvent.Type.MouseButtonPress, start, left, left)
        send(QEvent.Type.MouseMove, start + QPoint(40, 0), none, left)
        d.check("the drag began", dnd._is_fake_drag_active)
        send(QEvent.Type.MouseMove, to, none, left)
    else:
        dnd._start_fake_drag()
        QCursor.setPos(to)
        dnd._update_drop_target(to, is_internal=True)
    d.pump(0.2)
    if name:
        d.shot(name)
    if env.IS_LINUX:
        send(QEvent.Type.MouseButtonRelease, to, left, none)
    else:
        dnd._finish_fake_drag()
    d.pump(0.5)
    d.check("the drag is over", not d.ctx.is_drag_ui)


def _playing(cell):
    return not cell.video_params.is_paused


def scenario(d):
    d.player.resize(1000, 500)
    d.pump(0.3)
    d.open(*d.media.clips)
    d.wait_until(lambda: len(d.cells) == 3, "three cells")
    d.wait_until(lambda: all(c.is_playable for c in d.cells), "they play")
    first, second, third = d.cells

    d.act(first, "Single Mode ON / OFF")
    d.act(first, "Single Mode Vertical Strip")
    d.pump(0.5)

    # hidden and shown again
    handle = d.player._managers_inst["grid"]._strip_handle
    d.check("a handle", handle.isVisible())
    d.shot("1_strip")
    wide = first.width()
    QTest.mouseClick(handle, Qt.MouseButton.LeftButton)
    d.pump(0.5)
    d.check("the strip hidden", not second.isVisible() and not third.isVisible())
    d.check("the big one wider", first.width() > wide, (wide, first.width()))
    d.check("still playing", _playing(first) and d.ctx.is_single_mode)
    d.shot("2_hidden")
    d.act(first, "Hide / Show Strip")
    d.pump(0.5)
    d.check("shown again", second.isVisible() and first.width() == wide)

    # one dragged out, beside the first
    third.set_pause(True)
    d.wait_until(lambda: not _playing(third), "the third paused")
    _drag(d, third, _at(first, 0.8, 0.8), "3_dragged")
    d.check("both big", _big(d) == [first, third], len(_big(d)))
    d.check("the same size", first.size() == third.size())
    d.wait_until(lambda: _playing(first) and _playing(third), "both play")
    d.check("the second in the strip", second.width() < first.width())
    d.shot("4_both")

    # closed by its button, back in the strip
    third.overlay.exit()
    d.pump(0.5)
    d.check("still three", len(d.cells) == 3, len(d.cells))
    d.check("one big", _big(d) == [first] and first.width() == wide)
    d.wait_until(lambda: not _playing(third), "it is paused")
    d.check("in the strip", third.isVisible() and third.width() == second.width())

    # dragged out, and back
    _drag(d, third, _at(first, 0.2, 0.2))
    d.check("before the first", _big(d) == [third, first])
    _drag(d, third, _at(second, 0.5, 0.5))
    d.check("dragged back", _big(d) == [first] and len(d.cells) == 3)

    # the last one closed too, and another picked
    d.act(first, "Close")
    d.pump(0.5)
    d.check("none big, none closed", _big(d) == [] and len(d.cells) == 3)
    d.check("still single mode", d.ctx.is_single_mode)
    d.shot("5_none")
    d.act(second, "Show Big")
    d.pump(0.5)
    d.check("the second big", _big(d) == [second] and second.width() == wide)
    d.wait_until(lambda: _playing(second), "it plays")

    d.act(second, "Single Mode ON / OFF")
    d.pump(0.5)
    d.check(
        "the grid as ever",
        not handle.isVisible() and all(c.isVisible() for c in d.cells),
    )
