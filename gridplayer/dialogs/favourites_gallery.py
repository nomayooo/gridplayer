"""Manage Favourites' cover view: the favourites as covers, a grid of them
for each folder, so many across, all of it shown, the gallery scrolled
down through them, as a streaming service shows its shelves, and a pane beside them showing the one picked moving,
its cover and what it is.

It is a view of the dialog's tree, which stays what is kept: built from it
again as it changes, and what is picked here picked there, for the dialog's
buttons to work on (dialogs.favourites)."""

import math
import time
from typing import NamedTuple

from PyQt6.QtCore import (
    QCoreApplication,
    QEvent,
    QPoint,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTimer,
    pyqtSignal,
)
from PyQt6.QtGui import (
    QColor,
    QFont,
    QIcon,
    QImage,
    QLinearGradient,
    QPainter,
    QPen,
    QPixmap,
)
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListView,
    QListWidget,
    QListWidgetItem,
    QScrollArea,
    QSizePolicy,
    QStyle,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from gridplayer.params.theme import set_secondary
from gridplayer.utils.qt import count_txt, translate

# how big a cover is shown unless set otherwise, the whole of it fitted
# in; fewer across where the width has no room for so many this big
TILE_SIZE = QSize(321, 214)
# room round each, and for its name below it
TILE_SPACE = QSize(16, 30)

# how much bigger the names under the covers are than the window's own
NAME_SCALE = 1.2

# how many covers across Manage Favourites opens with room for, the first
# time
GRID_COLUMNS = 4

# what a video without a cover is shown as, a tile of its name
TILE_BACKGROUND = QColor("#2b2b2b")
TILE_TEXT = QColor("#e6e6e6")

# the frame round those picked: blue, the theme's highlight being a grey
# hard to tell from the covers, in the light theme and the dark
PICKED_FRAME = QColor("#2f8cff")
PICKED_FRAME_WIDTH = 4

# how long tiles are drawn for at a time, in seconds, the rest left for once
# the events waiting are seen to: before the gallery is shown again, for it
# not to be seen without its covers; and as it is scrolled
DRAW_FIRST_S = 0.1
DRAW_AT_A_TIME_S = 0.012

# the tree item of a tile, by its place in the gallery's list of them
TILE_INDEX = Qt.ItemDataRole.UserRole

# between a folder's name and those of the folders it is in, in a title
FOLDER_SEPARATOR = " \u203a "

# the spinner on a tile whose cover is being looked for: how often it
# turns, and how far each time
SPIN_INTERVAL_MS = 60
SPIN_STEP = 30

# how long a video to be shown moving may take before a spinner turns on its
# tile: most show sooner, one on a drive asleep takes seconds
LOADING_DELAY_MS = 300

# between a cover's width and height, where they are set
COVER_SIZE_BY = "\u00d7"


def paint_spinner(painter: QPainter, rect: QRect, angle: int, colour: QColor) -> None:
    """A spinner, an arc turned so far, in the middle of rect."""

    side = min(rect.width(), rect.height())
    pen_width = max(2.0, side / 10)
    box = QRectF(
        rect.center().x() - side / 2 + pen_width,
        rect.center().y() - side / 2 + pen_width,
        side - 2 * pen_width,
        side - 2 * pen_width,
    )

    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)

    faint = QColor(colour)
    faint.setAlpha(60)
    painter.setPen(QPen(faint, pen_width))
    painter.drawEllipse(box)

    pen = QPen(colour, pen_width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(pen)
    # Qt counts in sixteenths of a degree, anticlockwise
    painter.drawArc(box, -angle * 16, 100 * 16)

    painter.restore()


def looking_picture(picture: QPixmap, angle: int) -> QPixmap:
    """A tile darkened, a spinner turning on it: its cover being looked
    for."""

    shown = QPixmap(picture)

    painter = QPainter(shown)
    painter.fillRect(shown.rect(), QColor(0, 0, 0, 170))
    side = max(24, min(shown.width(), shown.height()) // 3)
    spot = QRect(0, 0, side, side)
    spot.moveCenter(shown.rect().center())
    paint_spinner(painter, spot, angle, TILE_TEXT)
    painter.end()

    return shown


class Spinner(QWidget):
    """A small spinner, turning while shown."""

    def __init__(self, parent=None):
        super().__init__(parent)

        self._angle = 0

        side = self.fontMetrics().height()
        self.setFixedSize(side, side)

        self._timer = QTimer(self)
        self._timer.setInterval(SPIN_INTERVAL_MS)
        self._timer.timeout.connect(self._turn)

    @property
    def is_turning(self) -> bool:
        return self._timer.isActive()

    def showEvent(self, event):
        super().showEvent(event)
        self._timer.start()

    def hideEvent(self, event):
        super().hideEvent(event)
        self._timer.stop()

    def _turn(self):
        self._angle = (self._angle + SPIN_STEP) % 360
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        paint_spinner(
            painter, self.rect(), self._angle, self.palette().highlight().color()
        )
        painter.end()


def tile_picture(image: QImage | None, name: str, size: QSize = TILE_SIZE) -> QPixmap:
    """A tile: the whole cover fitted in it, in the middle, on a dark
    ground where it is shaped otherwise; or, with none, its name on that
    ground."""

    picture = QPixmap(size)
    picture.fill(TILE_BACKGROUND)

    painter = QPainter(picture)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

    if image is not None and not image.isNull():
        scaled = image.scaled(
            size,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        painter.drawImage(
            (size.width() - scaled.width()) // 2,
            (size.height() - scaled.height()) // 2,
            scaled,
        )
    else:
        font = QFont(painter.font())
        font.setPointSizeF(font.pointSizeF() * 1.15)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(TILE_TEXT)
        painter.drawText(
            QRect(8, 8, size.width() - 16, size.height() - 16),
            Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
            name,
        )

    painter.end()

    return picture


# a folder's tile: its back and tab, its front, and the edge round the
# covers shown in it
FOLDER_BACK = QColor("#e8a93a")
FOLDER_FRONT = QColor("#fbd165")
FOLDER_FRONT_TOP = QColor("#ffe48f")
FOLDER_EDGE = QColor("#f4f6f8")


class _Place(NamedTuple):
    """Where it was, to go back or forward to: the folder (None for the
    top) and how far down it was scrolled."""

    folder: object
    scrolled: int


# how many of the covers within it a folder's tile shows
FOLDER_PEEKS = 4


def folder_picture(images: list, size: QSize = TILE_SIZE) -> QPixmap:
    """A folder's tile: a folder, the first few covers of the videos in it
    laid on it straight, two by two, each in a white edge; a dark one for a
    video without a cover (None)."""

    picture = QPixmap(size)
    picture.fill(Qt.GlobalColor.transparent)

    painter = QPainter(picture)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

    width, height = size.width(), size.height()
    tab_height = max(6, height // 12)

    # the back, its tab at the top left
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(FOLDER_BACK)
    painter.drawRoundedRect(QRectF(0, tab_height, width, height - tab_height), 6, 6)
    painter.drawRoundedRect(QRectF(0, 0, width * 0.38, tab_height * 2), 5, 5)

    # the front, a little lower
    front = QRectF(0, tab_height * 2.2, width, height - tab_height * 2.2)
    # lit from above, as a Windows folder is
    shade = QLinearGradient(front.topLeft(), front.bottomLeft())
    shade.setColorAt(0, FOLDER_FRONT_TOP)
    shade.setColorAt(0.35, FOLDER_FRONT)
    shade.setColorAt(1, FOLDER_FRONT)
    painter.setBrush(shade)
    painter.drawRoundedRect(front, 6, 6)

    # the covers within it, two by two
    room = front.adjusted(width * 0.07, height * 0.06, -width * 0.07, -height * 0.06)
    cell_width, cell_height = room.width() / 2, room.height() / 2
    peek = QSize(int(cell_width * 0.86), int(cell_height * 0.86))

    for index, image in enumerate(images[:FOLDER_PEEKS]):
        tile = QPixmap(peek)
        tile.fill(FOLDER_EDGE)
        inner = QSize(max(1, peek.width() - 6), max(1, peek.height() - 6))

        tile_painter = QPainter(tile)
        tile_painter.fillRect(
            QRect(3, 3, inner.width(), inner.height()), TILE_BACKGROUND
        )
        if image is not None and not image.isNull():
            scaled = image.scaled(
                inner,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            tile_painter.drawImage(
                3 + (inner.width() - scaled.width()) // 2,
                3 + (inner.height() - scaled.height()) // 2,
                scaled,
            )
        tile_painter.end()

        column, row = index % 2, index // 2
        centre_x = room.left() + cell_width * (column + 0.5)
        centre_y = room.top() + cell_height * (row + 0.5)

        painter.save()
        painter.translate(centre_x, centre_y)
        painter.setBrush(QColor(0, 0, 0, 60))
        painter.drawRect(
            QRectF(
                -peek.width() / 2 + 2,
                -peek.height() / 2 + 3,
                peek.width(),
                peek.height(),
            )
        )
        painter.drawPixmap(-peek.width() // 2, -peek.height() // 2, tile)
        painter.restore()

    painter.end()

    return picture


def picked_style() -> str:
    """The tiles' style: those picked framed in blue, focused or not (a
    grid not focused would show the theme's paler inactive colour)."""

    frame = f"{PICKED_FRAME_WIDTH}px solid {PICKED_FRAME.name()}"

    return (
        f"QListWidget::item {{ border: {PICKED_FRAME_WIDTH}px solid transparent; }}"
        f"QListWidget::item:selected {{ border: {frame};"
        " background: transparent; color: palette(text); }"
    )


def heading_style() -> str:
    """The band with a folder's name on it: in the theme's own colours, for
    the name to be read in the dark one as in the light, its edge the
    yellow of the folders' tiles."""

    return (
        "QFrame#folderHeading {"
        " background: palette(base);"
        f" border-left: 4px solid {FOLDER_BACK.name()};"
        # square at the coloured edge, which round corners leave ragged
        " border-top-right-radius: 4px; border-bottom-right-radius: 4px; }"
        "QFrame#folderHeading QToolButton {"
        " background: transparent; color: palette(text);"
        " border: none; border-radius: 4px; padding: 3px 8px; }"
        "QFrame#folderHeading QToolButton:hover {"
        " background: palette(alternate-base); }"
        "QFrame#folderHeading QToolButton:checked {"
        " background: palette(highlight); color: palette(highlighted-text); }"
    )


class CoverGrid(QListWidget):
    """A folder's videos, so many covers across, as many rows of them as
    there are, all shown: not scrolled itself, the wheel left to the
    gallery."""

    def __init__(self, parent=None):
        super().__init__(parent)

        self.setViewMode(QListView.ViewMode.IconMode)
        self.setFlow(QListView.Flow.LeftToRight)
        self.setWrapping(True)
        self.setMovement(QListView.Movement.Static)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setUniformItemSizes(True)
        self.setTextElideMode(Qt.TextElideMode.ElideRight)
        # several picked with Ctrl or Shift, or by dragging round them
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.viewport().setAutoFillBackground(False)
        # those picked framed in blue, their covers left as they are
        self.setStyleSheet(picked_style())

        # the names under them a little bigger than the window's own
        font = QFont(self.font())
        font.setPointSizeF(font.pointSizeF() * NAME_SCALE)
        self.setFont(font)

        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.lay_out(TILE_SIZE, GRID_COLUMNS)

    def lay_out(self, tile: QSize, columns: int) -> None:
        """Its covers so big, columns of them across, no more: as wide as
        those and as tall as all its rows of them."""

        self.setIconSize(tile)
        name_room = max(TILE_SPACE.height(), self.fontMetrics().height() + 14)
        self.setGridSize(tile + QSize(TILE_SPACE.width(), name_room))

        columns = max(1, columns)
        rows = max(1, math.ceil(self.count() / columns))
        frame = 2 * self.frameWidth()

        # it wraps where its width ends; a little over, the way it lays
        # them out, for the last of them to be in the row
        self.setFixedWidth(columns * self.gridSize().width() + frame + 4)
        self.setFixedHeight(rows * self.gridSize().height() + frame)

    def wheelEvent(self, event):
        # the gallery scrolled, not this
        event.ignore()


class FavouritesGallery(QWidget):
    """A grid for each folder, as the tree has them, the videos at the top
    in one of their own; each titled, the folder picked by its title. Each
    cover as big as is set, as many across as the width has room for;
    every row of them shown, the gallery scrolled through them. The video
    under the mouse said (hovered), for it to be shown moving in its tile
    (show_frame); those whose covers are being looked for, a spinner
    turning on them."""

    # a video or a folder picked, None for nothing
    picked = pyqtSignal(object)
    # several picked, videos and folders, the one last picked last
    picked_many = pyqtSignal(list)
    # a video opened (a double click)
    opened = pyqtSignal(object)
    # the video under the mouse, None once it has gone
    hovered = pyqtSignal(object)
    # gone into a folder, or out to the top (None)
    entered = pyqtSignal(object)

    def __init__(self, tree, favourite_role: int, covers, parent=None):
        super().__init__(parent)

        self._tree = tree
        self._favourite_role = favourite_role
        self._covers = covers

        # the folder gone into, None for the top; where the top was
        # scrolled to, to come back to
        self._folder = None
        self._top_scrolled = 0
        # where it was before, and where it went back from, as a browser
        # keeps them (None for the top)
        self._back: list = []
        self._forward: list = []
        self.back_button = None

        # the tree item of each tile, and the rows and titles shown
        self._items: list = []
        # the folders' tiles, by their tree item, and the covers each shows
        self._folder_tiles: dict[int, tuple[CoverGrid, QListWidgetItem]] = {}
        self._folder_drawn_with: dict[int, tuple] = {}
        self._rows: list[CoverGrid] = []
        self._title_texts: list[str] = []
        self._titles: dict[int, QToolButton] = {}
        # the tile of each tree item, and the cover each was drawn with
        self._tiles: dict[int, tuple[CoverGrid, QListWidgetItem]] = {}
        self._drawn_with: dict[int, tuple[str | None, bool]] = {}
        # tiles drawn, by cover kept and name, not to draw them again
        self._pictures: dict[tuple, QPixmap] = {}
        # the tiles not drawn yet, by their tree item: drawn once scrolled
        # to or nearly, reading every cover there is taking seconds
        self._waiting: set[int] = set()
        self._draw_timer = QTimer(self)
        self._draw_timer.setSingleShot(True)
        self._draw_timer.setInterval(0)
        self._draw_timer.timeout.connect(self._draw_seen)

        self._is_showing = False

        # the one under the mouse, and the one shown moving in its tile
        self._hovered_item = None
        self._moving_item = None

        # the one to be shown moving, its first frame not here yet, and
        # whether it has taken long enough to say so
        self._loading_item = None
        self._loading_timer = QTimer(self)
        self._loading_timer.setSingleShot(True)
        self._loading_timer.setInterval(LOADING_DELAY_MS)
        self._loading_timer.timeout.connect(self._say_loading)

        # turning the spinners on those being looked for, and that one
        self._spin_angle = 0
        self._spin_timer = QTimer(self)
        self._spin_timer.setInterval(SPIN_INTERVAL_MS)
        self._spin_timer.timeout.connect(self._spin)

        self._tile = QSize(TILE_SIZE)
        self._cover_size = QSize(TILE_SIZE)

        # laid out again once a resize has settled, not at each step of it
        self._lay_out_timer = QTimer(self)
        self._lay_out_timer.setSingleShot(True)
        self._lay_out_timer.setInterval(80)
        self._lay_out_timer.timeout.connect(self.lay_out)

        self._content = QWidget()
        self._layout = QVBoxLayout(self._content)
        self._layout.setContentsMargins(8, 8, 8, 8)
        self._layout.setSpacing(2)

        self.scroll = QScrollArea(self)
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setWidget(self._content)
        # scrolled, or as tall as it is to be only now: others to be seen
        scroll_bar = self.scroll.verticalScrollBar()
        scroll_bar.valueChanged.connect(lambda _: self._draw_timer.start())
        scroll_bar.rangeChanged.connect(lambda *_: self._draw_timer.start())

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.scroll)

    # built from the tree

    @property
    def grids(self) -> list[CoverGrid]:
        return list(self._rows)

    @property
    def tile_size(self) -> QSize:
        return QSize(self._tile)

    def set_cover_size(self, size: QSize) -> None:
        """Each cover shown so big."""

        self._cover_size = QSize(max(1, size.width()), max(1, size.height()))
        self.lay_out()

    def _fitting_tile(self) -> QSize:
        """As big as a cover is shown."""

        return QSize(self._cover_size)

    def _room(self) -> int:
        """How wide the grids can be, room kept for the gallery's
        scrollbar, whether it is shown yet or not."""

        margins = self._layout.contentsMargins()
        room = self.scroll.width() - 2 * self.scroll.frameWidth()
        room -= self.style().pixelMetric(QStyle.PixelMetric.PM_ScrollBarExtent)
        room -= margins.left() + margins.right() + 4

        return room

    @property
    def across(self) -> int:
        """As many covers across as the width has room for."""

        fitting = self._room() // (self._cover_size.width() + TILE_SPACE.width())

        return max(1, fitting)

    def width_for(self, columns: int) -> int:
        """How wide the gallery needs to be for columns of covers."""

        return (
            self.scroll.width()
            - self._room()
            + columns * (self._cover_size.width() + TILE_SPACE.width())
        )

    def lay_out(self) -> None:
        """Each grid so many across, its covers drawn again at their size
        where it has changed."""

        tile = self._fitting_tile()
        is_resized = tile != self._tile
        self._tile = tile

        for grid in self._rows:
            grid.lay_out(tile, self.across)

        if is_resized:
            self._waiting = {id(tree_item) for tree_item in self._items}
            self._blank_tiles()

        self._draw_seen(DRAW_FIRST_S)

    # drawn as they are seen

    def _blank_tiles(self) -> None:
        """What the tiles have until they are drawn: a blank as big as their
        pictures will be, a grid laying them out by the pictures they have
        then, and cutting one that comes later down to that."""

        blank = self._icon_of(tile_picture(None, "", QSize(self._tile)))

        for grid in self._rows:
            for index in range(grid.count()):
                grid.item(index).setIcon(blank)

    def _draw_seen(self, seconds: float = DRAW_AT_A_TIME_S) -> None:
        """The tiles in view not drawn yet drawn, then those a view above
        and below it, to be there once scrolled to: for so long, then the
        rest of them once the events waiting are seen to."""

        if not self._waiting:
            return

        # where the grids are now, not before the last change
        self._layout.activate()

        top = self.scroll.verticalScrollBar().value()
        height = self.scroll.viewport().height()
        until = time.monotonic() + seconds

        for first, last in (
            (top, top + height),
            (top - height, top + 2 * height),
        ):
            for tile in self._tiles_between(first, last):
                tree_item = self._item_of(tile)

                if id(tree_item) not in self._waiting:
                    continue

                if time.monotonic() >= until:
                    self._draw_timer.start()
                    return

                if id(tree_item) in self._folder_tiles:
                    self._draw_folder(tile, tree_item)
                else:
                    self._draw(tile, tree_item)

    def _tiles_between(self, top: int, bottom: int):
        """The tiles between two heights of the gallery's content."""

        for grid in self._rows:
            grid_top = grid.mapTo(self._content, QPoint(0, 0)).y()

            if grid_top > bottom or grid_top + grid.height() < top:
                continue

            row_height = grid.gridSize().height()
            first = max(0, (top - grid_top) // row_height) * self.across
            last = ((bottom - grid_top) // row_height + 1) * self.across

            for index in range(first, min(last, grid.count())):
                yield grid.item(index)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._lay_out_timer.start()

    def titles(self) -> list[str]:
        """The rows' titles, as shown."""

        return list(self._title_texts)

    def rebuild(self) -> None:
        """The rows made again, as the tree is now; where it was scrolled,
        and what is picked, kept."""

        scrolled = self.scroll.verticalScrollBar().value()
        along = {
            self._row_key(row): row.verticalScrollBar().value() for row in self._rows
        }

        while self._layout.count():
            child = self._layout.takeAt(0)
            if child.widget() is not None:
                child.widget().deleteLater()

        self._items = []
        self._rows = []
        self._title_texts = []
        self._titles = {}
        self._tiles = {}
        self._drawn_with = {}
        self._folder_tiles = {}
        self._folder_drawn_with = {}
        self._waiting = set()
        self.back_button = None
        self._hovered_item = None
        self._moving_item = None
        self._loading_item = None
        self._loading_timer.stop()

        if self._folder is not None and not self._is_in_tree(self._folder):
            # gone, removed or moved away: back to the top
            self._folder = None

        self._tile = self._fitting_tile()

        if self._folder is None:
            self._add_top()
        else:
            self._add_row(
                FOLDER_SEPARATOR.join(self._path_of(self._folder)),
                self._folder,
                *self._split(self._folder),
                is_back=True,
            )

        self._layout.addStretch(1)

        self._blank_tiles()

        # shown now, not once the events waiting are seen to, for the
        # scroll bar to reach as far as they do at once
        for index in range(self._layout.count()):
            widget = self._layout.itemAt(index).widget()
            if widget is not None and not widget.testAttribute(
                Qt.WidgetAttribute.WA_WState_ExplicitShowHide
            ):
                widget.show()

        for grid in self._rows:
            grid.lay_out(self._tile, self.across)

        self.show_selection()

        self.scroll.verticalScrollBar().setValue(scrolled)
        for row in self._rows:
            value = along.get(self._row_key(row))
            if value is not None:
                row.verticalScrollBar().setValue(value)

        self._draw_seen(DRAW_FIRST_S)

    def _row_key(self, row: CoverGrid):
        return row.property("folder_key")

    def _split(self, parent_item) -> tuple[list, list]:
        videos, folders = [], []

        for index in range(parent_item.childCount()):
            child = parent_item.child(index)
            if child.data(0, self._favourite_role) is None:
                folders.append(child)
            else:
                videos.append(child)

        return videos, folders

    def _add_top(self) -> None:
        """At the top: the videos in no folder, then a row for each folder,
        the folders within it shown in it as folders."""

        root = self._tree.invisibleRootItem()
        videos, folders = self._split(root)

        # a row for them even with none, where there is nothing else
        if videos or not folders:
            self._add_row(translate("Favourites", "Favourites"), root, videos, [])

        for folder in folders:
            self._add_row(folder.text(0).strip(), folder, *self._split(folder))

    def _is_in_tree(self, tree_item) -> bool:
        try:
            return tree_item.treeWidget() is self._tree
        except RuntimeError:
            # its C++ side gone with it
            return False

    @staticmethod
    def _path_of(folder_item) -> list[str]:
        names = []
        while folder_item is not None:
            names.insert(0, folder_item.text(0).strip())
            folder_item = folder_item.parent()
        return names

    # gone into

    @property
    def folder(self):
        """The folder gone into, None for the top."""

        return self._folder

    def enter(self, folder_item) -> None:
        """Gone into a folder, its videos and its folders shown; None, out
        to the top. Where it was before kept, to go back to, as a browser
        keeps the pages before; those gone back from forgotten."""

        if folder_item is self._tree.invisibleRootItem():
            folder_item = None

        if folder_item is self._folder:
            return

        self._back.append(self._here())
        self._forward.clear()
        self._show_folder(folder_item)

    def go_back(self) -> None:
        """Back to where it was before, as a browser goes back; up a folder
        with nowhere kept to go back to."""

        place = self._kept_place(self._back)

        if place is None:
            self._up_without_history()
            return

        self._forward.append(self._here())
        self._show_folder(place.folder, place.scrolled)

    def go_forward(self) -> None:
        """Forward again to where it was gone back from."""

        place = self._kept_place(self._forward)

        if place is None:
            return

        self._back.append(self._here())
        self._show_folder(place.folder, place.scrolled)

    @property
    def can_go_back(self) -> bool:
        return self._folder is not None or bool(self._back)

    @property
    def can_go_forward(self) -> bool:
        return bool(self._forward)

    def _here(self) -> "_Place":
        return _Place(self._folder, self.scroll.verticalScrollBar().value())

    def _kept_place(self, places: list) -> "_Place | None":
        """The last of them still in the tree, those gone forgotten."""

        while places:
            place = places.pop()
            if place.folder is None or self._is_in_tree(place.folder):
                if place.folder is not self._folder:
                    return place
        return None

    def _show_folder(self, folder_item, scrolled: int | None = None) -> None:
        """Shown, scrolled to where it was, as a browser goes back to where
        a page was scrolled to; a folder new to it from its start."""

        if self._folder is None and folder_item is not None:
            # where the top was scrolled to, to come back to
            self._top_scrolled = self.scroll.verticalScrollBar().value()

        if scrolled is None:
            scrolled = self._top_scrolled if folder_item is None else 0

        self._folder = folder_item
        self.rebuild()
        self._scroll_to(scrolled)
        self.entered.emit(folder_item)

    def _scroll_to(self, value: int) -> None:
        """Scrolled there once the rows just made are laid out: until then
        the scroll bar reaches only as far as the rows before did."""

        self._content.layout().activate()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.LayoutRequest)
        bar = self.scroll.verticalScrollBar()
        bar.setValue(value)

        if bar.value() != value:
            QTimer.singleShot(0, lambda: bar.setValue(value))

    def go_up(self) -> None:
        """Out to the folder it is in; out to the top from a folder in one
        of those shown there, each with a row of its own."""

        if self._folder is None:
            return

        self.enter(self._parent_shown(self._folder))

    def _up_without_history(self) -> None:
        if self._folder is not None:
            self._forward.append(self._here())
            self._show_folder(self._parent_shown(self._folder))

    @staticmethod
    def _parent_shown(folder_item):
        parent = folder_item.parent()
        if parent is not None and parent.parent() is None:
            return None
        return parent

    def _add_row(
        self,
        title: str,
        folder_item,
        videos: list,
        folders: list,
        is_back: bool = False,
    ) -> None:
        box = QWidget(self._content)
        box_layout = QVBoxLayout(box)
        box_layout.setContentsMargins(0, 6, 0, 0)
        box_layout.setSpacing(2)

        # a band across, to be seen scrolling past
        band = QFrame(box)
        band.setObjectName("folderHeading")
        band.setStyleSheet(heading_style())
        header = QHBoxLayout(band)
        header.setContentsMargins(8, 5, 12, 5)
        header.setSpacing(8)

        if is_back:
            back = QToolButton(band)
            back.setText(translate("Favourites", "Back"))
            back.setArrowType(Qt.ArrowType.LeftArrow)
            back.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            back.setAutoRaise(True)
            back.setToolTip(translate("Favourites", "Out of this folder"))
            back.clicked.connect(self.go_back)
            header.addWidget(back)
            self.back_button = back

        title_button = QToolButton(band)
        title_button.setText(title)
        title_button.setAutoRaise(True)
        title_button.setCheckable(True)
        font = QFont(title_button.font())
        font.setBold(True)
        font.setPointSizeF(font.pointSizeF() * 1.5)
        title_button.setFont(font)
        title_button.setToolTip(translate("Favourites", "Select this folder"))
        title_button.clicked.connect(
            lambda _=False, item=folder_item: self._title_clicked(item)
        )
        header.addWidget(title_button)
        self._title_texts.append(title)

        counts = []
        if len(folders) == 1:
            counts.append(translate("Favourites", "1 folder"))
        elif folders:
            counts.append(
                translate("Favourites", "{COUNT} folders").format(
                    COUNT=count_txt(len(folders))
                )
            )
        if len(videos) == 1:
            counts.append(translate("Favourites", "1 video"))
        elif videos:
            counts.append(
                translate("Favourites", "{COUNT} videos").format(
                    COUNT=count_txt(len(videos))
                )
            )
        count_text = ", ".join(counts) or translate("Favourites", "Empty")

        count = QLabel(count_text, band)
        set_secondary(count)
        header.addWidget(count)
        header.addStretch(1)

        box_layout.addWidget(band)

        is_root = folder_item is self._tree.invisibleRootItem()
        if not is_root:
            self._titles[id(folder_item)] = title_button

        if videos or folders:
            row = CoverGrid(box)
            row.setProperty("folder_key", "" if is_root else title)

            # the folders first, as a file manager has them
            for subfolder in folders:
                self._add_folder_tile(row, subfolder)
            for video_item in videos:
                self._add_tile(row, video_item)

            row.itemSelectionChanged.connect(lambda row=row: self._row_picked(row))
            # moved to by the keys: the gallery scrolled to it
            row.currentItemChanged.connect(
                lambda tile, _before, row=row: (
                    tile is not None and self.scroll_to(row, tile)
                )
            )
            row.itemDoubleClicked.connect(self._double_clicked)
            # a folder gone into with a click
            row.itemClicked.connect(self._clicked)
            row.installEventFilter(self)
            # the tile under the mouse followed
            row.setMouseTracking(True)
            row.viewport().installEventFilter(self)

            box_layout.addWidget(row, 0, Qt.AlignmentFlag.AlignLeft)
            self._rows.append(row)

        self._layout.addWidget(box)

    def _add_tile(self, row: CoverGrid, video_item) -> None:
        name = video_item.text(0).strip()

        tile = QListWidgetItem(name)
        tile.setData(TILE_INDEX, len(self._items))

        self._items.append(video_item)
        self._tiles[id(video_item)] = (row, tile)
        self._waiting.add(id(video_item))

        row.addItem(tile)

    def _add_folder_tile(self, row: CoverGrid, folder_item) -> None:
        tile = QListWidgetItem(folder_item.text(0).strip())
        tile.setData(TILE_INDEX, len(self._items))

        self._items.append(folder_item)
        self._folder_tiles[id(folder_item)] = (row, tile)
        self._waiting.add(id(folder_item))

        row.addItem(tile)

    def _videos(self) -> list:
        """The videos shown as tiles."""

        return [item for item in self._items if id(item) in self._tiles]

    def _shown_folders(self) -> list:
        """The folders shown as tiles."""

        return [item for item in self._items if id(item) in self._folder_tiles]

    def _within(self, folder_item) -> list:
        """The videos in a folder and the folders in it, in turn, as many as
        its tile shows."""

        found = []

        def walk(parent_item):
            for index in range(parent_item.childCount()):
                if len(found) >= FOLDER_PEEKS:
                    return
                child = parent_item.child(index)
                if child.data(0, self._favourite_role) is None:
                    walk(child)
                else:
                    found.append(child)

        walk(folder_item)
        return found

    def _peeks_of(self, folder_item) -> tuple:
        """The covers kept of the videos its tile shows, or the frames kept
        of them, None for those with neither."""

        return tuple(
            self._covers.shown_key(video_item)
            for video_item in self._within(folder_item)
        )

    def _draw_folder(self, tile: QListWidgetItem, folder_item) -> None:
        peeks = self._peeks_of(folder_item)
        size = QSize(self._tile)
        picture_key = ("folder", peeks, size.width(), size.height())
        picture = self._pictures.get(picture_key)

        if picture is None:
            peek_size = QSize(max(1, size.width() // 2), max(1, size.height() // 2))
            images = [
                self._covers.read_cover(kept, peek_size) if kept else None
                for kept in peeks
            ]
            picture = folder_picture(images, size)
            self._pictures[picture_key] = picture

        self._set_picture(tile, picture)
        self._folder_drawn_with[id(folder_item)] = peeks
        self._waiting.discard(id(folder_item))

    def _clicked(self, tile: QListWidgetItem) -> None:
        tree_item = self._item_of(tile)

        # picked among others, not gone into
        if QApplication.keyboardModifiers() & (
            Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier
        ):
            return

        if id(tree_item) in self._folder_tiles:
            # after this click is done with, its grid going with the rest
            QTimer.singleShot(0, lambda: self.enter(tree_item))

    def _double_clicked(self, tile: QListWidgetItem) -> None:
        tree_item = self._item_of(tile)

        if id(tree_item) in self._tiles:
            self.opened.emit(tree_item)

    def _draw(self, tile: QListWidgetItem, video_item) -> None:
        kept = self._covers.shown_key(video_item)
        name = video_item.text(0).strip()

        size = QSize(self._tile)
        picture_key = (kept, name, size.width(), size.height())
        picture = self._pictures.get(picture_key)

        if picture is None:
            image = self._covers.read_cover(kept, size) if kept else None
            picture = tile_picture(image, name, size)
            self._pictures[picture_key] = picture

        is_looking = self._is_busy(video_item)
        if is_looking:
            picture = looking_picture(picture, self._spin_angle)

        self._set_picture(tile, picture)
        self._drawn_with[id(video_item)] = (kept, is_looking)
        self._waiting.discard(id(video_item))

        if is_looking:
            # come into view: its spinner to turn too
            self._keep_spinning(True)

    @staticmethod
    def _icon_of(picture: QPixmap) -> QIcon:
        icon = QIcon(picture)
        # as bright picked, framed instead
        icon.addPixmap(picture, QIcon.Mode.Selected)
        return icon

    def _set_picture(self, tile: QListWidgetItem, picture: QPixmap) -> None:
        tile.setIcon(self._icon_of(picture))

    def update_covers(self, found: set[str] | None = None) -> None:
        """The tiles whose cover has come, or gone, drawn again; those
        found anew (found) read again, the one kept before replaced. Those
        not drawn yet left until they are seen."""

        if found:
            self._pictures = {
                key: picture
                for key, picture in self._pictures.items()
                if key[0] not in found
                and not (key[0] == "folder" and found.intersection(key[1]))
            }

        is_any_looking = False

        for folder_item in self._shown_folders():
            if id(folder_item) in self._waiting:
                continue

            peeks = self._peeks_of(folder_item)
            if peeks != self._folder_drawn_with.get(id(folder_item)) or (
                found and found.intersection(peeks)
            ):
                self._draw_folder(self._folder_tiles[id(folder_item)][1], folder_item)

        for video_item in self._videos():
            if id(video_item) in self._waiting:
                continue

            _row, tile = self._tiles[id(video_item)]
            kept = self._covers.shown_key(video_item)
            is_looking = self._is_busy(video_item)
            is_any_looking = is_any_looking or is_looking

            if video_item is self._moving_item:
                continue

            if (kept, is_looking) != self._drawn_with.get(id(video_item)) or (
                found and kept in found
            ):
                self._draw(tile, video_item)

        self._keep_spinning(is_any_looking)

    # being looked for

    @property
    def is_spinning(self) -> bool:
        return self._spin_timer.isActive()

    def _keep_spinning(self, is_any_looking: bool) -> None:
        if is_any_looking and not self._spin_timer.isActive():
            self._spin_timer.start()
        elif not is_any_looking:
            self._spin_timer.stop()

    def _spin(self) -> None:
        self._spin_angle = (self._spin_angle + SPIN_STEP) % 360

        is_any_looking = False
        for video_item in self._videos():
            if not self._drawn_with.get(id(video_item), (None, False))[1]:
                continue
            is_any_looking = True
            if video_item is not self._moving_item:
                _row, tile = self._tiles[id(video_item)]
                self._draw(tile, video_item)

        self._keep_spinning(is_any_looking)

    # shown moving

    def _is_busy(self, video_item) -> bool:
        """A spinner to turn on it: its cover being looked for, or the video
        itself taking its time to show."""

        return self._covers.is_looking_for(video_item) or (
            video_item is self._loading_item and not self._loading_timer.isActive()
        )

    def show_loading(self, video_item) -> None:
        """The video asked for: a spinner on its tile until its first frame
        comes (show_frame) or it is given up (stop_frames), if that takes
        more than a moment."""

        self._loading_item = video_item
        self._loading_timer.start()

    def _say_loading(self) -> None:
        found = self._tiles.get(id(self._loading_item))

        if found is not None:
            self._draw(found[1], self._loading_item)

    def _stop_loading(self):
        """No spinner for it any more: the one there was one for, if any."""

        loading, self._loading_item = self._loading_item, None
        self._loading_timer.stop()

        return loading

    def show_frame(self, video_item, image: QImage) -> None:
        """A frame of the video shown in its tile, in place of its cover,
        fitted in as a cover is."""

        found = self._tiles.get(id(video_item))
        if found is None:
            return

        self._stop_loading()

        _row, tile = found
        self._moving_item = video_item
        # no spinner to turn on it while it moves
        kept, _is_busy = self._drawn_with.get(id(video_item), (None, False))
        self._drawn_with[id(video_item)] = (kept, False)
        self._set_picture(
            tile, tile_picture(image, video_item.text(0).strip(), QSize(self._tile))
        )

    def stop_frames(self) -> None:
        """Its cover shown again in the tile that was moving, or was to."""

        loading = self._stop_loading()
        video_item, self._moving_item = self._moving_item or loading, None

        found = None if video_item is None else self._tiles.get(id(video_item))
        if found is not None:
            self._draw(found[1], video_item)

    # under the mouse

    @property
    def hovered_item(self):
        return self._hovered_item

    def _hover(self, video_item) -> None:
        if video_item is not None and id(video_item) not in self._tiles:
            # a folder: nothing to show moving
            video_item = None

        if video_item is self._hovered_item:
            return

        self._hovered_item = video_item
        self.hovered.emit(video_item)

    def _tile_under(self, grid: CoverGrid, pos):
        tile = grid.itemAt(pos)
        return None if tile is None else self._item_of(tile)

    def tile_of(self, video_item) -> QListWidgetItem | None:
        found = self._tiles.get(id(video_item))
        return None if found is None else found[1]

    def title_of(self, folder_item) -> QToolButton | None:
        return self._titles.get(id(folder_item))

    def _item_of(self, tile: QListWidgetItem):
        return self._items[tile.data(TILE_INDEX)]

    # picked

    def _row_picked(self, row: CoverGrid) -> None:
        if self._is_showing:
            return

        selected = row.selectedItems()
        # picked with Ctrl or Shift: added to those of the other rows
        is_adding = bool(
            QApplication.keyboardModifiers()
            & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
        )

        if not selected and not is_adding:
            return

        self._is_showing = True
        if not is_adding:
            for other in self._rows:
                if other is not row:
                    other.clearSelection()
        for button in self._titles.values():
            button.setChecked(False)
        self._is_showing = False

        self._say_picked(row)

    def _say_picked(self, row: CoverGrid | None = None) -> None:
        """Those picked said: one alone as picked, several as picked_many,
        the current tile of the row picked in last."""

        tiles = [tile for grid in self._rows for tile in grid.selectedItems()]

        if row is not None and row.currentItem() in tiles:
            # the one picked last, last
            tiles.remove(row.currentItem())
            tiles.append(row.currentItem())

        items = [self._item_of(tile) for tile in tiles]

        if len(items) == 1:
            self.picked.emit(items[0])
        elif items:
            self.picked_many.emit(items)
        else:
            self.picked.emit(None)

    def select_all(self) -> None:
        """Every tile shown picked: the videos and folders where it is."""

        self._is_showing = True
        for row in self._rows:
            row.selectAll()
        for button in self._titles.values():
            button.setChecked(False)
        self._is_showing = False

        self._say_picked()

    def _title_clicked(self, folder_item) -> None:
        if folder_item is self._tree.invisibleRootItem():
            folder_item = None

        self.picked.emit(folder_item)
        self.show_selection()

    def show_selection(self) -> None:
        """The tree's pick shown: the video's tile, or the folder's title;
        several picked, each of their tiles, the current one scrolled to."""

        self._is_showing = True

        current = self._tree.currentItem()
        if current is not None and not current.isSelected():
            current = None

        for row in self._rows:
            row.clearSelection()
        for button in self._titles.values():
            button.setChecked(False)

        for tree_item in self._tree.selectedItems():
            if tree_item is current:
                continue
            found = self._tiles.get(id(tree_item)) or self._folder_tiles.get(
                id(tree_item)
            )
            if found is not None:
                found[1].setSelected(True)

        if current is not None:
            found = self._tiles.get(id(current)) or self._folder_tiles.get(id(current))
            if found is not None:
                row, tile = found
                row.setCurrentItem(tile)
                tile.setSelected(True)
                self.scroll_to(row, tile)
            elif id(current) in self._titles:
                button = self._titles[id(current)]
                button.setChecked(True)
                self.scroll.ensureWidgetVisible(button, 0, 40)

        self._is_showing = False

    def scroll_to(self, grid: CoverGrid, tile: QListWidgetItem) -> None:
        """The gallery scrolled for a tile to be seen whole."""

        rect = grid.visualItemRect(tile)
        top = grid.viewport().mapTo(self._content, rect.topLeft())

        self.scroll.ensureVisible(
            top.x() + rect.width() // 2,
            top.y() + rect.height() // 2,
            0,
            rect.height() // 2 + 8,
        )

    def showEvent(self, event):
        # the mouse's back and forward buttons, wherever over it they are
        # pressed: the grids take every press for themselves
        QApplication.instance().installEventFilter(self)
        super().showEvent(event)

    def hideEvent(self, event):
        QApplication.instance().removeEventFilter(self)
        super().hideEvent(event)

    def _went_by_mouse(self, watched, event) -> bool:
        """Back or forward, with the mouse's own buttons pressed over it."""

        if event.type() != QEvent.Type.MouseButtonPress:
            return False

        if event.button() not in {
            Qt.MouseButton.BackButton,
            Qt.MouseButton.ForwardButton,
        }:
            return False

        if not isinstance(watched, QWidget) or not self.isVisible():
            return False

        if watched is not self and not self.isAncestorOf(watched):
            return False

        if event.button() == Qt.MouseButton.BackButton:
            self.go_back()
        else:
            self.go_forward()

        return True

    def eventFilter(self, watched, event):
        if self._went_by_mouse(watched, event):
            return True

        grid = watched.parent() if isinstance(watched, QWidget) else None

        if isinstance(grid, CoverGrid) and watched is grid.viewport():
            if event.type() == QEvent.Type.MouseMove:
                self._hover(self._tile_under(grid, event.pos()))
            elif event.type() in {QEvent.Type.Leave, QEvent.Type.Wheel}:
                # scrolled: another under the mouse, once it moves
                self._hover(None)

        if event.type() == QEvent.Type.FocusIn and isinstance(watched, CoverGrid):
            # the row taken to: those picked said anew
            if watched.selectedItems() and not self._is_showing:
                self._say_picked(watched)

        return super().eventFilter(watched, event)
