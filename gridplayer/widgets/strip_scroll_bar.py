from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QScrollBar, QWidget

from gridplayer.params.theme import (
    SCROLL_HANDLE_INSET,
    SCROLL_HANDLE_WIDTH,
    THIN_SCROLL_BARS,
)
from gridplayer.widgets.canvas import take_canvas_color

# the arrow keys' step is no use here; the bar's own wheel turns three of
# them a notch, half a video, as over the strip itself
STEPS_PER_TILE = 6


class StripScrollBar(QWidget):
    """The Vertical Strip's scroll bar, on the window's edge beside its
    videos (see GridManager)."""

    # by hand, to so many videos down
    scrolled = pyqtSignal(float)

    # in the colour picked for behind the videos, see widgets/canvas.py
    is_on_canvas = True

    bar_width = SCROLL_HANDLE_WIDTH + 2 * SCROLL_HANDLE_INSET

    def __init__(self, **kwargs):
        super().__init__(**kwargs)

        take_canvas_color(self)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setAutoFillBackground(True)
        self.setProperty(THIN_SCROLL_BARS, "true")

        self._tile_height = 1

        self._bar = QScrollBar(Qt.Orientation.Vertical, self)
        self._bar.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        # the player's menu, not the bar's own
        self._bar.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self._bar.valueChanged.connect(
            lambda value: self.scrolled.emit(value / self._tile_height)
        )

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._bar)

    @property
    def is_needed(self) -> bool:
        """Whether there is any of the strip out of sight."""

        return self._bar.maximum() > 0

    @property
    def most(self) -> float:
        """By how many videos the strip can be scrolled."""

        return self._bar.maximum() / self._tile_height

    def set_scroll(self, value: int, most: int, page: int, tile_height: int) -> None:
        """As the strip is laid out, in pixels."""

        self._tile_height = tile_height

        # told, not moved by hand
        self._bar.blockSignals(True)
        self._bar.setRange(0, most)
        self._bar.setPageStep(page)
        self._bar.setSingleStep(max(tile_height // STEPS_PER_TILE, 1))
        self._bar.setValue(value)
        self._bar.blockSignals(False)
