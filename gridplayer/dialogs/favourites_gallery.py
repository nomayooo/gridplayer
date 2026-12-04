"""Manage Favourites' cover view: the favourites as covers, a grid of them
for each folder, so many across, all of it shown, the gallery scrolled
down through them, as a streaming service shows its shelves, and a pane beside them showing the one picked moving,
its cover and what it is.

It is a view of the dialog's tree, which stays what is kept: built from it
again as it changes, and what is picked here picked there, for the dialog's
buttons to work on (dialogs.favourites)."""

import math
from pathlib import Path

from PyQt5.QtCore import QEvent, QRect, QSize, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QIcon, QImage, QPainter, QPixmap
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

# how many covers across a folder shows, unless set otherwise
GRID_COLUMNS = 4

# what a video without a cover is shown as, a tile of its name
TILE_BACKGROUND = QColor("#2b2b2b")
TILE_TEXT = QColor("#e6e6e6")

# the tree item of a tile, by its place in the gallery's list of them
TILE_INDEX = Qt.UserRole

# between a folder's name and those of the folders it is in, in a title
FOLDER_SEPARATOR = " \u203a "

# how wide the pane is, to begin with
PANE_WIDTH = 360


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
    in one of their own; each titled, the folder picked by its title. So
    many covers across as are set, each as big as is set, fewer where the
    width has no room for so many; every row of them shown, the
    gallery scrolled through them."""

    # a video or a folder picked, None for nothing
    picked = pyqtSignal(object)
    # a video opened (a double click)
    opened = pyqtSignal(object)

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
        self._drawn_with: dict[int, str | None] = {}
        # tiles drawn, by cover kept and name, not to draw them again
        self._pictures: dict[tuple, QPixmap] = {}

        self._is_showing = False

        self.columns = GRID_COLUMNS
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

    def set_columns(self, columns: int) -> None:
        """So many covers across."""

        self.columns = max(1, columns)
        self.lay_out()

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
        """As many covers across as are set, or as fit
        where the width has no room for so many."""

        fitting = self._room() // (self._cover_size.width() + TILE_SPACE.width())

        return max(1, min(self.columns, fitting))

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

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)

        title_button = QToolButton(box)
        title_button.setText(title)
        title_button.setAutoRaise(True)
        title_button.setCheckable(True)
        font = QFont(title_button.font())
        font.setBold(True)
        font.setPointSizeF(font.pointSizeF() * 1.2)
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

        count = QLabel(count_text, box)
        count.setEnabled(False)
        header.addWidget(count)
        header.addStretch(1)

        box_layout.addLayout(header)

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

        icon = QIcon(picture)
        # as bright picked, framed instead
        icon.addPixmap(picture, QIcon.Selected)
        tile.setIcon(icon)
        self._drawn_with[id(video_item)] = kept

    def update_covers(self, found: set[str] | None = None) -> None:
        """The tiles whose cover has come, or gone, drawn again; those
        found anew (found) read again, the one kept before replaced."""

        if found:
            self._pictures = {
                key: picture
                for key, picture in self._pictures.items()
                if key[0] not in found
            }

        for video_item in self._items:
            _row, tile = self._tiles[id(video_item)]
            key = self._covers.key_of(video_item, is_any=True)
            kept = key if key is not None and self._covers.is_kept_key(key) else None

            if kept != self._drawn_with.get(id(video_item)) or (
                found and kept in found
            ):
                self._draw(tile, video_item)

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
        if event.type() == QEvent.FocusIn and isinstance(watched, CoverGrid):
            # the row taken to: its tile picked anew, for the pane to follow
            selected = watched.selectedItems()
            if selected and not self._is_showing:
                self.picked.emit(self._item_of(selected[0]))

        return super().eventFilter(watched, event)


class PreviewPane(QWidget):
    """The one picked: moving, as Manage Favourites shows a video under the
    mouse in its list; its cover; and what it is."""

    def __init__(self, parent=None):
        super().__init__(parent)

        self.frame = QLabel(self)
        self.frame.setAlignment(Qt.AlignCenter)
        self.frame.setMinimumHeight(120)
        self.frame.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.frame.setStyleSheet("background: black;")

        self.cover = QLabel(self)
        self.cover.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        # fitted to the room left, not making room for itself
        self.cover.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)

        self.title = QLabel(self)
        self.title.setWordWrap(True)
        font = QFont(self.title.font())
        font.setBold(True)
        font.setPointSizeF(font.pointSizeF() * 1.3)
        self.title.setFont(font)

        self.details = QLabel(self)
        self.details.setWordWrap(True)
        self.details.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.details.setAlignment(Qt.AlignLeft | Qt.AlignTop)

        self.note = QLabel(self)
        self.note.setWordWrap(True)
        self.note.setAlignment(Qt.AlignCenter)
        self.note.setEnabled(False)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.addWidget(self.frame)
        layout.addWidget(self.title)
        layout.addWidget(self.details)
        layout.addWidget(self.cover, 1)
        layout.addWidget(self.note)

        self._cover_picture: QPixmap | None = None
        self._frame_picture: QPixmap | None = None

        # the cover fitted again as the room left for it changes
        self.cover.installEventFilter(self)

        self.clear()

    @property
    def frame_width(self) -> int:
        """How wide a frame can be shown."""

        return max(160, self.width() - 16)

    def clear(self) -> None:
        self.frame.clear()
        self.frame.hide()
        self.title.clear()
        self.details.clear()
        self.cover.clear()
        self._cover_picture = None
        self._frame_picture = None
        self.note.setText(
            translate("Favourites", "Click a cover to see it moving here.")
        )
        self.note.show()

    def show_video(self, video, cover: QPixmap | None) -> None:
        self.frame.clear()
        self._frame_picture = None
        self.frame.hide()

        self.title.setText(video.name)

        path = Path(video.path)
        lines = [path.name, str(path.parent)]
        if not path.is_file():
            lines.append(translate("Favourites", "The file is not there."))
        self.details.setText("\n".join(lines))

        self._cover_picture = cover
        self._show_cover()

        self.note.setVisible(cover is None)
        self.note.setText(
            translate("Favourites", "No cover yet.") if cover is None else ""
        )

    def show_folder(self, name: str, count: int) -> None:
        self.clear()
        self.title.setText(name)
        self.details.setText(
            translate(
                "Favourites", "{COUNT} videos, in this folder and those in it"
            ).format(COUNT=count_txt(count))
        )
        self.note.setText(
            translate("Favourites", "Open shows them, a window for each folder.")
        )

    def set_cover(self, cover: QPixmap | None) -> None:
        self._cover_picture = cover
        self._show_cover()
        if cover is not None:
            self.note.hide()

    def show_frame(self, pixmap: QPixmap) -> None:
        self._frame_picture = pixmap
        self._show_frame()
        self.frame.show()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._show_frame()
        self._show_cover()

    def showEvent(self, event):
        super().showEvent(event)
        self._show_cover()

    def eventFilter(self, watched, event):
        if watched is self.cover and event.type() == QEvent.Resize:
            self._show_cover()

        return super().eventFilter(watched, event)

    def _show_frame(self) -> None:
        if self._frame_picture is None:
            return

        # as wide as the pane, a small video made bigger to fill it
        width = max(1, self.width() - 16)
        picture = self._frame_picture
        if picture.width() != width:
            picture = picture.scaledToWidth(width, Qt.SmoothTransformation)

        self.frame.setPixmap(picture)
        self.frame.setFixedHeight(picture.height())

    def _show_cover(self) -> None:
        if self._cover_picture is None:
            self.cover.clear()
            return

        width = max(1, self.cover.width() or self.width() - 16)
        # as tall as there is room for, once laid out
        height = max(120, self.cover.height())
        picture = self._cover_picture.scaled(
            QSize(width, height), Qt.KeepAspectRatio, Qt.SmoothTransformation
        )
        self.cover.setPixmap(picture)
