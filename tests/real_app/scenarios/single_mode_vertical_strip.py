"""Single Mode's Vertical Strip: the other videos in one column beside the
big one, each as wide as the strip, with a scroll bar where the column is
too long for the window. The wheel over it scrolls it rather than seeks; a
click shows a video big, the column staying where it is scrolled to.
"""

from PyQt6.QtCore import QPoint, QPointF, Qt
from PyQt6.QtGui import QCursor, QWheelEvent
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from gridplayer.widgets.strip_handle import StripHandle

WIDTH, HEIGHT = 800, 400
# the strip's handle, along the window's edge past it
HANDLE = StripHandle.bar_width


def _big(d):
    return d.ctx.commands.single_mode_video()


def _bar(d):
    return d.player._managers_inst["grid"]._strip_bar


def _column(d):
    return [c.geometry() for c in d.cells if c is not _big(d)]


def _wheel(d, cell, at, dy):
    pos = d.player.mapToGlobal(at)
    QCursor.setPos(pos)
    d.pump(0.1)
    QApplication.sendEvent(
        cell,
        QWheelEvent(
            QPointF(cell.mapFromGlobal(pos)),
            QPointF(pos),
            QPoint(0, 0),
            QPoint(0, dy),
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
            Qt.ScrollPhase.NoScrollPhase,
            False,
        ),
    )
    d.pump(0.2)


def scenario(d):
    d.player.resize(WIDTH + HANDLE, HEIGHT)
    d.pump(0.3)
    d.open(*d.media.clips)
    d.open(*d.media.clips)
    d.open(*d.media.clips)
    d.wait_until(lambda: len(d.cells) == 9, "nine cells")
    d.wait_until(lambda: all(c.picture_shape for c in d.cells), "shapes known")

    d.act(d.cells[0], "Single Mode ON / OFF")
    d.act(d.cells[0], "Single Mode Vertical Strip")
    d.pump(0.5)

    column = _column(d)
    d.check("one column", len({(g.x(), g.width()) for g in column}) == 1, column)
    d.check(
        "one under another, a quarter of the height each",
        [g.y() for g in column] == [100 * n for n in range(8)]
        and {g.height() for g in column} == {100},
        [(g.y(), g.height()) for g in column],
    )
    bar = _bar(d)
    d.check(
        "a scroll bar beside them, on the window's edge",
        bar.isVisible()
        and bar.geometry().x() == column[0].right() + 1
        and bar.geometry().right() == WIDTH - 1,
        bar.geometry(),
    )
    d.shot("1_top")

    # the wheel over it: scrolled, and the video not sought
    over = QPoint(column[0].center().x(), 50)
    first = d.cells[1]
    first.set_pause(True)
    d.wait_until(lambda: first.video_params.is_paused, "paused")
    time = first.time
    sizes = [c.size() for c in d.cells]
    _wheel(d, first, over, -120)
    d.check("half a video a notch", _column(d)[0].y() == -50, _column(d)[0])
    d.check("not sought", first.time == time, (time, first.time))
    d.check("none changed size", [c.size() for c in d.cells] == sizes)
    d.shot("2_scrolled")

    for _ in range(12):
        cell = d.ctx.commands.get_video_block_under_mouse()
        _wheel(d, cell, over, -120)
    d.check("no further than the end", _column(d)[-1].bottom() == HEIGHT - 1)
    d.shot("3_end")

    # a click on the last: big, the column staying there
    last = d.cells[-1]
    at = d.player.mapToGlobal(last.geometry().center())
    QCursor.setPos(at)
    d.pump(0.2)
    window = d.player.windowHandle()
    QTest.mouseClick(
        window,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        window.mapFromGlobal(at),
    )
    d.pump(0.4)
    d.check("the last big", _big(d) is last)
    d.check("it plays", not last.video_params.is_paused)
    d.check(
        "the one big before in its place",
        d.cells[0].geometry().bottom() == HEIGHT - 1,
        d.cells[0].geometry(),
    )

    # the bar moved by hand, back to the top
    bar._bar.setValue(0)
    d.pump(0.2)
    d.check("back at the top", d.cells[1].geometry().y() == 0)

    d.act(last, "Strip Side Left")
    d.pump(0.3)
    d.check("on the left", d.cells[1].geometry().x() == HANDLE + bar.bar_width)
    d.check("the bar too", bar.geometry().x() == HANDLE, bar.geometry())
    d.shot("4_left")
    d.act(last, "Strip Side Right")

    # tall enough for them all: no bar
    d.act(last, "Single Mode Strip")
    d.pump(0.3)
    d.check("no bar in the Strip", not bar.isVisible())
    d.act(last, "Single Mode Vertical Strip")
    d.pump(0.3)
    d.act(last, "Single Mode ON / OFF")
    d.pump(0.3)
    d.check("no bar out of Single Mode", not bar.isVisible())
    d.check(
        "the grid as ever",
        all(d.player.rect().contains(c.geometry()) for c in d.cells),
    )
