from PyQt6.QtCore import QPointF, Qt, pyqtSignal
from PyQt6.QtGui import QPainter, QPen
from PyQt6.QtWidgets import QWidget

from gridplayer.params.static import StripSide
from gridplayer.utils.qt import translate
from gridplayer.widgets.canvas import take_canvas_color
from gridplayer.widgets.cell_chrome import TEXT_ALPHA, chrome_color

# the chevron's half length, along the handle, and its half width
CHEVRON_LENGTH = 6
CHEVRON_WIDTH = 3


class StripHandle(QWidget):
    """The bar along the window's edge, past the strip: a click hides the
    strip, or shows it again. Its arrow points the way the strip goes."""

    clicked = pyqtSignal()

    # in the colour picked for behind the videos, see widgets/canvas.py
    is_on_canvas = True

    bar_width = 14

    def __init__(self, **kwargs):
        super().__init__(**kwargs)

        take_canvas_color(self)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setAutoFillBackground(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        self._side = StripSide.RIGHT
        self._is_collapsed = False
        self._is_pressed = False

    def set_strip(self, side: StripSide, is_collapsed: bool) -> None:
        self._side = side
        self._is_collapsed = is_collapsed
        self.setToolTip(
            translate("Actions", "Show Strip")
            if is_collapsed
            else translate("Actions", "Hide Strip")
        )
        self.update()

    # Taken here, all of them: gone on to the player, a click would play or
    # pause the big video, and a double one leave Single Mode.

    def mousePressEvent(self, event):
        self._is_pressed = event.button() == Qt.MouseButton.LeftButton
        event.setAccepted(event.button() != Qt.MouseButton.RightButton)

    def mouseDoubleClickEvent(self, event):
        self.mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        is_click = self._is_pressed and self.rect().contains(event.position().toPoint())
        self._is_pressed = False
        event.accept()
        if is_click:
            self.clicked.emit()

    def paintEvent(self, event):
        super().paintEvent(event)

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        color = chrome_color(self, TEXT_ALPHA)
        if self.underMouse():
            hover = chrome_color(self)
            hover.setAlpha(hover.alpha() // 2)
            painter.fillRect(self.rect(), hover)

        is_across = self._side in {StripSide.RIGHT, StripSide.LEFT}
        is_to_end = self._side in {StripSide.RIGHT, StripSide.BOTTOM}
        # towards the edge the strip is hidden at, or back from it
        tip = CHEVRON_WIDTH if is_to_end != self._is_collapsed else -CHEVRON_WIDTH
        points = [(-tip, -CHEVRON_LENGTH), (tip, 0), (-tip, CHEVRON_LENGTH)]
        middle = self.rect().toRectF().center()

        pen = QPen(color, 2)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.drawPolyline(
            [
                middle + (QPointF(x, y) if is_across else QPointF(y, x))
                for x, y in points
            ]
        )
