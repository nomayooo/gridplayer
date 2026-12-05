"""Manage Favourites' cover view: the favourites as covers, a grid of them
for each folder, so many across, all of it shown, the gallery scrolled
down through them, as a streaming service shows its shelves, and a pane beside them showing the one picked moving,
its cover and what it is.

It is a view of the dialog's tree, which stays what is kept: built from it
again as it changes, and what is picked here picked there, for the dialog's
buttons to work on (dialogs.favourites)."""

import math

from PyQt5.QtCore import QEvent, QRect, QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QIcon, QImage, QPainter, QPen, QPixmap
from PyQt5.QtWidgets import (
    QAbstractItemView,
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

from gridplayer.utils.qt import count_txt, translate

# how big a cover is shown unless set otherwise, the whole of it fitted
# in; fewer across where the width has no room for so many this big
TILE_SIZE = QSize(321, 214)
# room round each, and for its name below it
TILE_SPACE = QSize(16, 30)

# how many covers across Manage Favourites opens with room for, the first
# time
GRID_COLUMNS = 4

# what a video without a cover is shown as, a tile of its name
TILE_BACKGROUND = QColor("#2b2b2b")
TILE_TEXT = QColor("#e6e6e6")

# the tree item of a tile, by its place in the gallery's list of them
TILE_INDEX = Qt.UserRole

# between a folder's name and those of the folders it is in, in a title
FOLDER_SEPARATOR = " \u203a "

# the spinner on a tile whose cover is being looked for: how often it
# turns, and how far each time
SPIN_INTERVAL_MS = 60
SPIN_STEP = 30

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
    painter.setRenderHint(QPainter.Antialiasing)

    faint = QColor(colour)
    faint.setAlpha(60)
    painter.setPen(QPen(faint, pen_width))
    painter.drawEllipse(box)

    pen = QPen(colour, pen_width)
    pen.setCapStyle(Qt.RoundCap)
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
    painter.setRenderHint(QPainter.SmoothPixmapTransform)

    if image is not None and not image.isNull():
        scaled = image.scaled(size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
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
            Qt.AlignCenter | Qt.TextWordWrap,
            name,
        )

    painter.end()

    return picture


class CoverGrid(QListWidget):
    """A folder's videos, so many covers across, as many rows of them as
    there are, all shown: not scrolled itself, the wheel left to the
    gallery."""

    def __init__(self, parent=None):
        super().__init__(parent)

        self.setViewMode(QListView.IconMode)
        self.setFlow(QListView.LeftToRight)
        self.setWrapping(True)
        self.setMovement(QListView.Static)
        self.setResizeMode(QListView.Adjust)
        self.setUniformItemSizes(True)
        self.setTextElideMode(Qt.ElideRight)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setFrameShape(QFrame.NoFrame)
        self.viewport().setAutoFillBackground(False)
        # the one picked framed, its cover left as it is
        self.setStyleSheet(
            "QListWidget::item { border: 3px solid transparent; }"
            "QListWidget::item:selected {"
            " border: 3px solid palette(highlight);"
            " background: transparent; color: palette(text); }"
        )

        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.lay_out(TILE_SIZE, GRID_COLUMNS)

    def lay_out(self, tile: QSize, columns: int) -> None:
        """Its covers so big, columns of them across, no more: as wide as
        those and as tall as all its rows of them."""

        self.setIconSize(tile)
        self.setGridSize(tile + TILE_SPACE)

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
    # a video opened (a double click)
    opened = pyqtSignal(object)
    # the video under the mouse, None once it has gone
    hovered = pyqtSignal(object)

    def __init__(self, tree, favourite_role: int, covers, parent=None):
        super().__init__(parent)

        self._tree = tree
        self._favourite_role = favourite_role
        self._covers = covers

        # the tree item of each tile, and the rows and titles shown
        self._items: list = []
        self._rows: list[CoverGrid] = []
        self._title_texts: list[str] = []
        self._titles: dict[int, QToolButton] = {}
        # the tile of each tree item, and the cover each was drawn with
        self._tiles: dict[int, tuple[CoverGrid, QListWidgetItem]] = {}
        self._drawn_with: dict[int, tuple[str | None, bool]] = {}
        # tiles drawn, by cover kept and name, not to draw them again
        self._pictures: dict[tuple, QPixmap] = {}

        self._is_showing = False

        # the one under the mouse, and the one shown moving in its tile
        self._hovered_item = None
        self._moving_item = None

        # turning the spinners on those being looked for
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
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setWidget(self._content)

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
        room -= self.style().pixelMetric(QStyle.PM_ScrollBarExtent)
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
            for video_item in self._items:
                _grid, tile_item = self._tiles[id(video_item)]
                self._draw(tile_item, video_item)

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
        self._hovered_item = None
        self._moving_item = None

        root = self._tree.invisibleRootItem()

        videos, folders = self._split(root)

        # the videos in no folder, at the top; a row for them even with
        # none, where there is nothing else
        if videos or not folders:
            self._add_row(translate("Favourites", "Favourites"), root, videos)

        self._add_folders(folders, [])

        self._layout.addStretch(1)

        self._tile = self._fitting_tile()
        for grid in self._rows:
            grid.lay_out(self._tile, self.across)

        self.show_selection()

        self.scroll.verticalScrollBar().setValue(scrolled)
        for row in self._rows:
            value = along.get(self._row_key(row))
            if value is not None:
                row.verticalScrollBar().setValue(value)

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

    def _add_folders(self, folders: list, path: list[str]) -> None:
        for folder in folders:
            names = [*path, folder.text(0).strip()]
            videos, subfolders = self._split(folder)

            # one holding only folders has no heading of its own, its
            # folders' titles naming it
            if videos or not subfolders:
                self._add_row(FOLDER_SEPARATOR.join(names), folder, videos)
            self._add_folders(subfolders, names)

    def _add_row(self, title: str, folder_item, videos: list) -> None:
        box = QWidget(self._content)
        box_layout = QVBoxLayout(box)
        box_layout.setContentsMargins(0, 6, 0, 0)
        box_layout.setSpacing(2)

        # a band across, to be seen scrolling past
        band = QFrame(box)
        band.setObjectName("folderHeading")
        band.setStyleSheet(
            "QFrame#folderHeading {"
            " background: palette(midlight);"
            " border-left: 5px solid palette(highlight);"
            " border-radius: 3px; }"
        )
        header = QHBoxLayout(band)
        header.setContentsMargins(6, 2, 8, 2)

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

        if not videos:
            count_text = translate("Favourites", "Empty")
        elif len(videos) == 1:
            count_text = translate("Favourites", "1 video")
        else:
            count_text = translate("Favourites", "{COUNT} videos").format(
                COUNT=count_txt(len(videos))
            )

        count = QLabel(count_text, band)
        count.setEnabled(False)
        header.addWidget(count)
        header.addStretch(1)

        box_layout.addWidget(band)

        is_root = folder_item is self._tree.invisibleRootItem()
        if not is_root:
            self._titles[id(folder_item)] = title_button

        if videos:
            row = CoverGrid(box)
            row.setProperty("folder_key", "" if is_root else title)

            for video_item in videos:
                self._add_tile(row, video_item)

            row.itemSelectionChanged.connect(lambda row=row: self._row_picked(row))
            # moved to by the keys: the gallery scrolled to it
            row.currentItemChanged.connect(
                lambda tile, _before, row=row: (
                    tile is not None and self.scroll_to(row, tile)
                )
            )
            row.itemDoubleClicked.connect(
                lambda tile: self.opened.emit(self._item_of(tile))
            )
            row.installEventFilter(self)
            # the tile under the mouse followed
            row.setMouseTracking(True)
            row.viewport().installEventFilter(self)

            box_layout.addWidget(row, 0, Qt.AlignLeft)
            self._rows.append(row)

        self._layout.addWidget(box)

    def _add_tile(self, row: CoverGrid, video_item) -> None:
        name = video_item.text(0).strip()

        tile = QListWidgetItem(name)
        tile.setToolTip(name)
        tile.setData(TILE_INDEX, len(self._items))

        self._items.append(video_item)
        self._tiles[id(video_item)] = (row, tile)

        self._draw(tile, video_item)

        row.addItem(tile)

    def _draw(self, tile: QListWidgetItem, video_item) -> None:
        key = self._covers.key_of(video_item, is_any=True)
        kept = key if key is not None and self._covers.is_kept_key(key) else None
        name = video_item.text(0).strip()

        size = QSize(self._tile)
        picture_key = (kept, name, size.width(), size.height())
        picture = self._pictures.get(picture_key)

        if picture is None:
            image = self._covers.read_cover(kept, size) if kept else None
            picture = tile_picture(image, name, size)
            self._pictures[picture_key] = picture

        is_looking = self._covers.is_looking_for(video_item)
        if is_looking:
            picture = looking_picture(picture, self._spin_angle)

        self._set_picture(tile, picture)
        self._drawn_with[id(video_item)] = (kept, is_looking)

    @staticmethod
    def _set_picture(tile: QListWidgetItem, picture: QPixmap) -> None:
        icon = QIcon(picture)
        # as bright picked, framed instead
        icon.addPixmap(picture, QIcon.Selected)
        tile.setIcon(icon)

    def update_covers(self, found: set[str] | None = None) -> None:
        """The tiles whose cover has come, or gone, drawn again; those
        found anew (found) read again, the one kept before replaced."""

        if found:
            self._pictures = {
                key: picture
                for key, picture in self._pictures.items()
                if key[0] not in found
            }

        is_any_looking = False

        for video_item in self._items:
            _row, tile = self._tiles[id(video_item)]
            key = self._covers.key_of(video_item, is_any=True)
            kept = key if key is not None and self._covers.is_kept_key(key) else None
            is_looking = self._covers.is_looking_for(video_item)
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
        for video_item in self._items:
            if not self._drawn_with.get(id(video_item), (None, False))[1]:
                continue
            is_any_looking = True
            if video_item is not self._moving_item:
                _row, tile = self._tiles[id(video_item)]
                self._draw(tile, video_item)

        self._keep_spinning(is_any_looking)

    # shown moving

    def show_frame(self, video_item, image: QImage) -> None:
        """A frame of the video shown in its tile, in place of its cover,
        fitted in as a cover is."""

        found = self._tiles.get(id(video_item))
        if found is None:
            return

        _row, tile = found
        self._moving_item = video_item
        self._set_picture(
            tile, tile_picture(image, video_item.text(0).strip(), QSize(self._tile))
        )

    def stop_frames(self) -> None:
        """Its cover shown again in the tile that was moving."""

        video_item, self._moving_item = self._moving_item, None

        found = None if video_item is None else self._tiles.get(id(video_item))
        if found is not None:
            self._draw(found[1], video_item)

    # under the mouse

    @property
    def hovered_item(self):
        return self._hovered_item

    def _hover(self, video_item) -> None:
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

        if not selected:
            return

        self._is_showing = True
        for other in self._rows:
            if other is not row:
                other.clearSelection()
        for button in self._titles.values():
            button.setChecked(False)
        self._is_showing = False

        self.picked.emit(self._item_of(selected[0]))

    def _title_clicked(self, folder_item) -> None:
        if folder_item is self._tree.invisibleRootItem():
            folder_item = None

        self.picked.emit(folder_item)
        self.show_selection()

    def show_selection(self) -> None:
        """The tree's pick shown: the video's tile, or the folder's title."""

        self._is_showing = True

        current = self._tree.currentItem()
        if current is not None and not current.isSelected():
            current = None

        for row in self._rows:
            row.clearSelection()
        for button in self._titles.values():
            button.setChecked(False)

        if current is not None:
            found = self._tiles.get(id(current))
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

    def eventFilter(self, watched, event):
        grid = watched.parent()

        if isinstance(grid, CoverGrid) and watched is grid.viewport():
            if event.type() == QEvent.MouseMove:
                self._hover(self._tile_under(grid, event.pos()))
            elif event.type() in {QEvent.Leave, QEvent.Wheel}:
                # scrolled: another under the mouse, once it moves
                self._hover(None)

        if event.type() == QEvent.FocusIn and isinstance(watched, CoverGrid):
            # the row taken to: its tile picked anew
            selected = watched.selectedItems()
            if selected and not self._is_showing:
                self.picked.emit(self._item_of(selected[0]))

        return super().eventFilter(watched, event)
