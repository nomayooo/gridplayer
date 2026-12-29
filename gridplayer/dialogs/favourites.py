"""The favourites' windows, as a web browser has them: one to make the active
video a favourite, in a folder of the viewer's picking, and one to put them
in order, in folders made, renamed, moved about and removed."""

from pathlib import Path

from PyQt6.QtCore import (
    QDateTime,
    QEvent,
    QItemSelectionModel,
    QLocale,
    QPoint,
    QSize,
    Qt,
    QTimer,
    pyqtSignal,
)
from PyQt6.QtGui import QColor, QCursor, QIcon, QKeySequence, QPixmap, QShortcut
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QStackedWidget,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from gridplayer.dialogs.favourites_covers import FavouriteCovers
from gridplayer.dialogs.favourites_gallery import (
    COVER_SIZE_BY,
    GRID_COLUMNS,
    TILE_SIZE,
    TILE_SPACE,
    FavouritesGallery,
    Spinner,
)
from gridplayer.dialogs.input_dialog import QCustomTextInput
from gridplayer.dialogs.messagebox import QCustomMessageBox
from gridplayer.models.favourites import (
    FavouriteFolder,
    Favourites,
    FavouriteVideo,
    FolderPath,
    FolderVideos,
    added_now,
    folders_within,
    newest,
    sorted_by,
    videos_in,
)
from gridplayer.params.static import FavouritesSort, FavouritesView
from gridplayer.settings import Settings
from gridplayer.utils.qt import count_txt, translate
from gridplayer.utils.time_txt import ms_time_txt

# how far in a folder is drawn in a list of them, its icon and name both,
# for each folder it is within, in pixels
FOLDER_INDENT = 20
# where a folder of such a list keeps how deep it is
ITEM_DEPTH = Qt.ItemDataRole.UserRole + 10

# what an item of the tree is: a video's favourite, or nothing for a folder
ITEM_FAVOURITE = Qt.ItemDataRole.UserRole
# when a folder was added, None for one added before favourites kept it
ITEM_ADDED = Qt.ItemDataRole.UserRole + 1
# where it is in the folder's own order, while they are shown sorted
ITEM_ORDER = Qt.ItemDataRole.UserRole + 2

COLUMN_ADDED = 4
COLUMN_COVER = 5


def _loop_start_txt(loop_start: int) -> str:
    return translate("Favourites", "start at {TIME}").format(
        TIME=ms_time_txt(loop_start, strip=True)
    )


def search_favourite_txt(search) -> str:
    """What a search favourite searches for, said where it is shown."""

    if not search.folders:
        #: WORDS is what file names are searched for, as "dandy"
        return translate(
            "Favourites", "Search for {WORDS} on the whole computer"
        ).format(WORDS=search.words)

    #: WORDS is what file names are searched for, as "dandy"; FOLDERS the
    #: folders searched, separated by commas
    return translate("Favourites", "Search for {WORDS} in {FOLDERS}").format(
        WORDS=search.words, FOLDERS=", ".join(map(str, search.folders))
    )


def _added_txt(added) -> str:
    if added is None:
        return ""

    return QLocale().toString(
        QDateTime.fromSecsSinceEpoch(int(added.timestamp())),
        QLocale.FormatType.ShortFormat,
    )


def _added_of(tree_item):
    """As the tree has it now: for a folder, the latest of it and all it
    holds (models.favourites.latest_added)."""

    video = tree_item.data(0, ITEM_FAVOURITE)

    if video is not None:
        return video.added

    return newest(
        [
            tree_item.data(0, ITEM_ADDED),
            *(_added_of(tree_item.child(i)) for i in range(tree_item.childCount())),
        ]
    )


def _all_within(parent_item) -> list:
    found = []

    for index in range(parent_item.childCount()):
        child = parent_item.child(index)
        found.append(child)
        found.extend(_all_within(child))

    return found


class _IndentedFolders(QStyledItemDelegate):
    """A list of folders, each drawn in from the left, its icon and its name
    together, by how deep it is: the folders within one under it, as in a
    tree. The row picked highlighted all the way across."""

    def paint(self, painter, option, index):
        depth = index.data(ITEM_DEPTH) or 0

        if option.state & QStyle.StateFlag.State_Selected:
            painter.fillRect(option.rect, option.palette.highlight())

        shifted = QStyleOptionViewItem(option)
        shifted.rect = option.rect.adjusted(FOLDER_INDENT * depth, 0, 0, 0)
        # no frame of its own around the part drawn in
        shifted.state &= ~QStyle.StateFlag.State_HasFocus

        super().paint(painter, shifted, index)

    def sizeHint(self, option, index):
        size = super().sizeHint(option, index)
        size.setWidth(size.width() + FOLDER_INDENT * (index.data(ITEM_DEPTH) or 0))
        return size


def _folder_box(parent) -> QComboBox:
    """A box to pick a folder from, its list showing them as a tree."""

    box = QComboBox(parent)
    box.setMinimumWidth(320)
    box.setItemDelegate(_IndentedFolders(box))

    return box


def _add_folder(box: QComboBox, depth: int, title: str, data) -> None:
    box.addItem(QIcon.fromTheme("favourites-folder"), title, data)
    box.setItemData(box.count() - 1, depth, ITEM_DEPTH)


def _new_folder_name(parent) -> str | None:
    name = QCustomTextInput.get_text(
        parent,
        translate("Favourites", "New Folder"),
        placeholder=translate("Favourites", "Folder name"),
    )

    name = (name or "").strip()

    return name or None


class _InFolderDialog(QDialog):
    """Favourites made in a folder of the viewer's picking, or of their
    making, to be put in on OK: the folder picked, and the buttons."""

    def __init__(self, favourites: Favourites, **kwargs):
        super().__init__(**kwargs)

        # a copy, which folders made here go into, kept only on OK
        self.favourites = favourites.model_copy(deep=True)

        self.folder = _folder_box(self)

        self.new_folder_button = QPushButton(
            translate("Favourites", "New Folder..."), self
        )
        self.new_folder_button.clicked.connect(self.new_folder)

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            Qt.Orientation.Horizontal,
            self,
        )
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        self.ok_button = self.buttons.button(QDialogButtonBox.StandardButton.Ok)

    def _folder_row(self) -> QHBoxLayout:
        folder_row = QHBoxLayout()
        folder_row.addWidget(self.folder, 1)
        folder_row.addWidget(self.new_folder_button)
        return folder_row

    def fill_folders(self, selected: FolderPath = ()):
        self.folder.clear()

        for path, names in self.favourites.folders():
            title = names[-1] if names else translate("Favourites", "Favourites")
            _add_folder(self.folder, len(path), title, path)

        # not findData, which goes by the tuple itself rather than its value
        folders = [self.folder.itemData(i) for i in range(self.folder.count())]
        self.folder.setCurrentIndex(
            folders.index(selected) if selected in folders else 0
        )

    @property
    def selected_folder(self) -> FolderPath:
        return self.folder.currentData() or ()

    def new_folder(self):
        name = _new_folder_name(self)

        if name is None:
            return

        parent = self.selected_folder
        self.favourites.add(parent, FavouriteFolder(name=name, added=added_now()))

        new_path = (*parent, len(self.favourites.items_at(parent)) - 1)
        self.fill_folders(selected=new_path)


class ImportPlaylistsDialog(_InFolderDialog):
    """Playlists imported, each as a folder of its videos named after it, in
    a folder of the viewer's picking: one under a name the viewer may
    change, several under their own."""

    def __init__(
        self,
        favourites: Favourites,
        names: list[str],
        folder: FolderPath = (),
        **kwargs,
    ):
        super().__init__(favourites, **kwargs)

        self._names = names

        form = QFormLayout()

        if len(names) == 1:
            self.setWindowTitle(translate("Favourites", "Import Playlist"))

            self.name = QLineEdit(names[0], self)
            self.name.setMinimumWidth(320)
            self.name.selectAll()
            self.name.setPlaceholderText(translate("Favourites", "Folder name"))
            self.name.textChanged.connect(
                lambda text: self.ok_button.setEnabled(bool(text.strip()))
            )

            form.addRow(translate("Favourites", "Name:"), self.name)
        else:
            self.setWindowTitle(translate("Favourites", "Import Playlists"))
            self.name = None

        form.addRow(translate("Favourites", "Into:"), self._folder_row())

        layout = QVBoxLayout(self)
        layout.addLayout(form)

        if self.name is None:
            self.count_note = QLabel(
                translate(
                    "Favourites",
                    "Playlists to import: {COUNT}, each into a folder of its name.",
                ).format(COUNT=count_txt(len(names))),
                self,
            )
            self.count_note.setWordWrap(True)
            layout.addWidget(self.count_note)

        # opened too, once imported, as Open Playlist opens one; kept for
        # the next time
        self.open_after = QCheckBox(
            translate("Favourites", "Open after importing"), self
        )
        self.open_after.setChecked(bool(Settings().get("favourites/open_after_import")))
        layout.addWidget(self.open_after)

        layout.addWidget(self.buttons)

        self.fill_folders(selected=folder)

    @property
    def names(self) -> list[str]:
        if self.name is None:
            return list(self._names)

        return [self.name.text().strip()]

    @classmethod
    def ask(
        cls,
        parent,
        favourites: Favourites,
        names: list[str],
        folder: FolderPath = (),
    ):
        """(the favourites with any folders made, the folder picked, the
        names of the folders the playlists go in), None for the viewer
        thinking better of it. The folder given picked to begin with."""

        dialog = cls(favourites=favourites, names=names, folder=folder, parent=parent)

        if not dialog.exec() or not all(dialog.names):
            return None

        Settings().set("favourites/open_after_import", dialog.open_after.isChecked())

        return dialog.favourites, dialog.selected_folder, dialog.names


class AddFavouriteDialog(_InFolderDialog):
    """The active video made a favourite: under what name, in which folder."""

    def __init__(
        self,
        favourites: Favourites,
        name: str,
        loops: int,
        loop_start: int | None = None,
        folder: FolderPath = (),
        kept_names: frozenset[str] = frozenset(),
        position: int | None = None,
        **kwargs,
    ):
        super().__init__(favourites, **kwargs)

        self.setWindowTitle(translate("Favourites", "Add to Favourites"))

        self.name = QLineEdit(name, self)
        self.name.setMinimumWidth(320)
        self.name.selectAll()

        self.loops_note = QLabel(self)
        self.loops_note.setVisible(loops > 0)
        self.loops_note.setText(
            translate("Favourites", "A-B loops kept with it: {COUNT}").format(
                COUNT=count_txt(loops)
            )
        )

        # a loop begun and not finished, kept with it too
        self.loop_start_note = QLabel(self)
        self.loop_start_note.setVisible(loop_start is not None)
        if loop_start is not None:
            self.loop_start_note.setText(
                translate("Favourites", "A-B loop start kept with it: {TIME}").format(
                    TIME=ms_time_txt(loop_start, strip=True)
                )
            )

        # where it opens, as it is now
        self.position_note = QLabel(self)
        self.position_note.setVisible(position is not None)
        if position is not None:
            self.position_note.setText(
                translate("Favourites", "Opens at {TIME}").format(
                    TIME=ms_time_txt(position, strip=True)
                )
            )

        # a favourite already under the name, which this one takes the place
        # of; under another name, one more
        self.kept_note = QLabel(
            translate("Favourites", "Already in your favourites: this replaces it."),
            self,
        )
        self._kept_names = kept_names

        self.name.textChanged.connect(self._name_changed)

        form = QFormLayout()
        form.addRow(translate("Favourites", "Name:"), self.name)
        form.addRow(translate("Favourites", "Folder:"), self._folder_row())

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.position_note)
        layout.addWidget(self.loops_note)
        layout.addWidget(self.loop_start_note)
        layout.addWidget(self.kept_note)
        layout.addWidget(self.buttons)

        self.fill_folders(selected=folder)

        self._name_changed(name)

    def _name_changed(self, text: str):
        self.ok_button.setEnabled(bool(text.strip()))
        self.kept_note.setVisible(text.strip() in self._kept_names)

    @classmethod
    def ask(
        cls,
        parent,
        favourites: Favourites,
        name: str,
        loops: int,
        loop_start: int | None = None,
        folder: FolderPath = (),
        kept_names: frozenset[str] = frozenset(),
        position: int | None = None,
    ):
        """(the favourites with any folders made, the folder picked, the
        name given), None for the viewer thinking better of it."""

        dialog = cls(
            favourites=favourites,
            name=name,
            loops=loops,
            loop_start=loop_start,
            folder=folder,
            kept_names=kept_names,
            position=position,
            parent=parent,
        )

        if not dialog.exec():
            return None

        name = dialog.name.text().strip()

        if not name:
            return None

        return dialog.favourites, dialog.selected_folder, name


class AddAllFavouritesDialog(_InFolderDialog):
    """All the videos open, or those picked out, made favourites, each under
    its own name, in a folder of the viewer's picking."""

    def __init__(
        self,
        favourites: Favourites,
        count: int,
        left_out: int,
        is_selected: bool = False,
        folder: FolderPath = (),
        **kwargs,
    ):
        super().__init__(favourites, **kwargs)

        if is_selected:
            self.setWindowTitle(translate("Favourites", "Add Selected to Favourites"))
        else:
            self.setWindowTitle(translate("Favourites", "Add All to Favourites"))

        self.count_note = QLabel(
            translate(
                "Favourites",
                "Videos to add: {COUNT}. Any already in your favourites are replaced.",
            ).format(COUNT=count_txt(count)),
            self,
        )
        self.count_note.setWordWrap(True)

        # streams and links, which favourites are not made of
        self.left_out_note = QLabel(
            translate("Favourites", "Left out, as not files on disk: {COUNT}").format(
                COUNT=count_txt(left_out)
            ),
            self,
        )
        self.left_out_note.setVisible(left_out > 0)

        form = QFormLayout()
        form.addRow(translate("Favourites", "Folder:"), self._folder_row())

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.count_note)
        layout.addWidget(self.left_out_note)
        layout.addWidget(self.buttons)

        self.fill_folders(selected=folder)

    @classmethod
    def ask(
        cls,
        parent,
        favourites: Favourites,
        count: int,
        left_out: int,
        is_selected: bool = False,
        folder: FolderPath = (),
    ):
        """(the favourites with any folders made, the folder picked), None
        for the viewer thinking better of it. The folder given picked to
        begin with."""

        dialog = cls(
            favourites=favourites,
            count=count,
            left_out=left_out,
            is_selected=is_selected,
            folder=folder,
            parent=parent,
        )

        if not dialog.exec():
            return None

        return dialog.favourites, dialog.selected_folder


class MoveToFolderDialog(QDialog):
    """The folder to move favourites into, picked from those of Manage
    Favourites as it shows them."""

    def __init__(self, folders: list, selected=None, **kwargs):
        super().__init__(**kwargs)

        self.setWindowTitle(translate("Favourites", "Move To Folder"))

        self.folder = _folder_box(self)

        for depth, title, tree_item in folders:
            _add_folder(self.folder, depth, title, tree_item)

        shown = [self.folder.itemData(i) for i in range(self.folder.count())]
        if selected in shown:
            self.folder.setCurrentIndex(shown.index(selected))

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            Qt.Orientation.Horizontal,
            self,
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(
            translate("Favourites", "Move")
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        form = QFormLayout()
        form.addRow(translate("Favourites", "Folder:"), self.folder)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

    @property
    def selected_folder(self):
        return self.folder.currentData()

    @classmethod
    def ask(cls, parent, folders: list, selected=None):
        """The tree item of the folder picked, the tree's own root for the
        top; None for the viewer thinking better of it."""

        dialog = cls(folders=folders, selected=selected, parent=parent)

        if not dialog.exec():
            return None

        return dialog.selected_folder


# how long the mouse rests on a video before it is shown moving
PREVIEW_DELAY_MS = 500
# how far from the mouse the box showing it is put
PREVIEW_OFFSET = QPoint(20, 20)


class HoverPreview(QWidget):
    """A box by the mouse showing a video moving, and its cover, if it has
    one kept, to the right of it, as tall: a frameless window of its own,
    over everything, taking neither the keys nor the mouse."""

    def __init__(self, parent=None):
        super().__init__(parent)

        self.setWindowFlags(Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setStyleSheet(
            "HoverPreview { background: black; border: 1px solid palette(mid); }"
        )

        self.frame = QLabel(self)
        self.frame.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.cover = QLabel(self)
        self.cover.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.cover.hide()

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.frame)
        layout.addWidget(self.cover)

        self._cover_picture: QPixmap | None = None
        # the height it was last scaled to, not to scale it each frame
        self._cover_height: int | None = None

        self.hide()

    def clear_frame(self):
        self.frame.clear()

    def set_cover(self, picture: QPixmap | None) -> None:
        """The cover shown beside the frames to come; None for none."""

        self._cover_picture = None if picture is None or picture.isNull() else picture
        self._cover_height = None
        self.cover.clear()
        self.cover.setVisible(self._cover_picture is not None)

    def show_frame(self, pixmap, cursor: QPoint):
        self.frame.setPixmap(pixmap)
        self.frame.setFixedSize(pixmap.size())

        height = pixmap.height()
        if self._cover_picture is not None and self._cover_height != height:
            cover = self._cover_picture.scaledToHeight(
                height, Qt.TransformationMode.SmoothTransformation
            )
            self.cover.setPixmap(cover)
            self.cover.setFixedSize(cover.size())
            self._cover_height = height

        size = self.frame.size()
        if self._cover_picture is not None:
            size.setWidth(size.width() + self.cover.width())

        if self.size() != size:
            self.setFixedSize(size)

        if not self.isVisible():
            self.move(self._place_by(cursor, size))
            self.show()

    def _place_by(self, cursor: QPoint, size) -> QPoint:
        """Below and to the right of the mouse; flipped to its other side
        where the screen ends."""

        place = cursor + PREVIEW_OFFSET

        screen = QApplication.screenAt(cursor)
        if screen is None:
            return place

        area = screen.availableGeometry()

        if place.x() + size.width() > area.right():
            place.setX(cursor.x() - PREVIEW_OFFSET.x() - size.width())
        if place.y() + size.height() > area.bottom():
            place.setY(cursor.y() - PREVIEW_OFFSET.y() - size.height())

        return place


# how strongly the row under the mouse is tinted with the colour picked
# rows have: enough to see, clearly not picked
HOVER_TINT_ALPHA = 60


class HoverTree(QTreeWidget):
    """A tree whose row under the mouse is tinted, all the way across."""

    def __init__(self, parent=None):
        super().__init__(parent)

        self._hovered = None

    @property
    def hovered_item(self):
        return self._hovered

    def set_hovered(self, tree_item) -> None:
        if tree_item is self._hovered:
            return

        self._hovered = tree_item
        self.viewport().update()

    def hover_color(self) -> QColor:
        color = QColor(self.palette().highlight().color())
        color.setAlpha(HOVER_TINT_ALPHA)
        return color

    def drawRow(self, painter, option, index):
        # one picked shows that it is, as it is
        if (
            self._hovered is not None
            and self.itemFromIndex(index) is self._hovered
            and not self._hovered.isSelected()
        ):
            painter.fillRect(option.rect, self.hover_color())

        super().drawRow(painter, option, index)


class ManageFavouritesDialog(QDialog):
    """The favourites as a tree, to be put in order: dragged into folders and
    about, or moved into a folder picked (Move To, in any sort), folders
    made, anything renamed or removed. Kept only on OK.

    A folder, or videos, opened from it into the grid as they are picked
    (Open, or a double click), the window staying for more, or closing as
    on OK (Open and Close): videos here, and a folder's own, those of each
    folder it holds in a new window each; several folders, each in a new
    window of its own.

    Shown in their own order, or sorted by name or by when they were added,
    each folder's own, the sort kept for the next time and the menu's too;
    their own order is the one kept on OK all the same. Dragged about only
    in it: sorted, there is no place to drop one in.

    With covers set up (Settings, Covers), whether each video has one is
    said in a column, and covers are looked for, for the videos picked
    (those in the folders picked too, whatever their paths), or for all
    those the pattern takes without one. Found, a cover is kept, as one
    found as a video opens is, and shown on the video opened paused.

    Shown as covers, by default, a grid of them for each folder (as big as
    set there, as many across as fit), the one the mouse rests on shown
    moving in its tile; or as the list, a tree of
    them all (View, kept for the next time). The tree is what is kept
    either way: the covers are a view of it, and what is picked among them
    is picked in it, for the buttons to work on.

    Read only, it shows what is not the favourites, a folder of playlists
    (Open Playlist Folder): looked through and opened from as the
    favourites are, nothing in it changed, moved, made or removed, and
    closed rather than kept."""

    # the videos to open here, and the lists of them for new windows
    open_requested = pyqtSignal(object, object)
    # the lists of videos to open, each in a new window, none here
    open_apart_requested = pyqtSignal(object)

    def __init__(
        self,
        favourites: Favourites,
        is_read_only: bool = False,
        title: str | None = None,
        **kwargs,
    ):
        super().__init__(**kwargs)

        self.is_read_only = is_read_only

        self.setWindowTitle(title or translate("Favourites", "Manage Favourites"))
        # made as big as the screen, and back
        self.setWindowFlags(
            self.windowFlags()
            | Qt.WindowType.WindowMaximizeButtonHint
            | Qt.WindowType.WindowMinimizeButtonHint
        )

        self.tree = HoverTree(self)
        self.tree.setColumnCount(6)
        self.tree.setHeaderLabels(
            [
                translate("Favourites", "Name"),
                translate("Favourites", "A-B Loops"),
                translate("Favourites", "Opens At"),
                translate("Favourites", "File"),
                translate("Favourites", "Date Added"),
                translate("Favourites", "Cover"),
            ]
        )
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        self.tree.header().resizeSection(0, 260)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.tree.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.tree.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.tree.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
            if is_read_only
            else QAbstractItemView.EditTrigger.EditKeyPressed
            | QAbstractItemView.EditTrigger.SelectedClicked
        )

        self.new_folder_button = QPushButton(
            QIcon.fromTheme("favourites-folder"),
            translate("Favourites", "New Folder..."),
            self,
        )
        self.new_folder_button.clicked.connect(self.new_folder)

        self.rename_button = QPushButton(translate("Favourites", "Rename"), self)
        self.rename_button.clicked.connect(self.rename_selected)

        self.remove_button = QPushButton(translate("Favourites", "Remove"), self)
        self.remove_button.clicked.connect(self.remove_selected)

        self.move_button = QPushButton(translate("Favourites", "Move To..."), self)
        self.move_button.clicked.connect(self.move_selected)

        self.open_button = QPushButton(
            QIcon.fromTheme("add-files"), translate("Favourites", "Open"), self
        )
        self.open_button.clicked.connect(self.open_selected)

        self.new_window_button = QPushButton(
            QIcon.fromTheme("open-in-browser"),
            translate("Favourites", "Open in New Window"),
            self,
        )
        self.new_window_button.setToolTip(
            translate(
                "Favourites",
                "Opens those selected in a new GridPlayer window,"
                " this one left as it is",
            )
        )
        self.new_window_button.clicked.connect(self.open_selected_in_new_window)
        self.tree.itemDoubleClicked.connect(lambda item, _: self._open([item]))

        # the video under the mouse shown moving, a moment after it rests
        # on it, in a box beside it
        self.tree.setMouseTracking(True)
        self.tree.itemEntered.connect(self._hovered)
        self.tree.viewport().installEventFilter(self)
        self.tree.verticalScrollBar().valueChanged.connect(self.stop_preview)

        self._previewer = None
        self._preview = HoverPreview(self)
        self._preview_item = None
        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(PREVIEW_DELAY_MS)
        self._preview_timer.timeout.connect(self._show_preview)

        QShortcut(QKeySequence.StandardKey.Delete, self.tree, self.remove_selected)

        self.sort_box = QComboBox(self)
        self.sort_box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        for sort, title in (
            (FavouritesSort.OWN, translate("Favourites", "Your Order")),
            (FavouritesSort.NAME, translate("Favourites", "Name (A to Z)")),
            (FavouritesSort.NAME_DESC, translate("Favourites", "Name (Z to A)")),
            (
                FavouritesSort.ADDED_DESC,
                translate("Favourites", "Date Added (Newest First)"),
            ),
            (
                FavouritesSort.ADDED,
                translate("Favourites", "Date Added (Oldest First)"),
            ),
        ):
            self.sort_box.addItem(title, sort)

        sort_label = QLabel(translate("Favourites", "Sort by:"), self)
        sort_label.setBuddy(self.sort_box)

        self.covers = FavouriteCovers(self.tree, COLUMN_COVER, ITEM_FAVOURITE, self)
        self.covers.progressed.connect(self._covers_progressed)
        self.covers.framed.connect(self._frames_came)

        self.find_cover_button = QPushButton(
            translate("Favourites", "Find Covers for Selected"), self
        )
        self.find_cover_button.clicked.connect(self.find_selected_covers)

        self.find_missing_button = QPushButton(
            translate("Favourites", "Find All Missing Covers"), self
        )
        self.find_missing_button.clicked.connect(self.find_missing_covers)

        self.url_cover_button = QPushButton(
            translate("Favourites", "Set Cover from URL..."), self
        )
        self.url_cover_button.setToolTip(
            translate(
                "Favourites",
                "Sets the cover of the video selected to the picture at a link"
                " pasted in: a picture's own link, a page's that has one to"
                " share, or a picture file on this computer.",
            )
        )
        self.url_cover_button.clicked.connect(self.set_selected_cover_from_url)
        self.covers.not_set.connect(self._cover_not_set)

        self.new_frame_button = QPushButton(
            translate("Favourites", "New Random Frame for Selected"), self
        )
        self.new_frame_button.setToolTip(
            translate(
                "Favourites",
                "Takes another frame, from another random point, as the cover"
                " of the videos selected that have no cover of their own.",
            )
        )
        self.new_frame_button.clicked.connect(self.new_selected_frames)
        self.new_frame_button.setVisible(self.covers.is_framing)

        self.stop_covers_button = QPushButton(translate("Favourites", "Stop"), self)
        self.stop_covers_button.clicked.connect(self.covers.stop)
        self.stop_covers_button.hide()

        self.covers_progress = QLabel(self)
        # turning while covers are being looked for
        self.covers_spinner = Spinner(self)
        self.covers_spinner.hide()

        # the covers, a row for each folder, the one the mouse rests on
        # shown moving in its tile
        self.gallery = FavouritesGallery(self.tree, ITEM_FAVOURITE, self.covers, self)
        self.gallery.picked.connect(self._gallery_picked)
        self.gallery.picked_many.connect(self._gallery_picked_many)
        self.gallery.opened.connect(lambda tree_item: self._open([tree_item]))
        self.gallery.hovered.connect(self._gallery_hovered)
        self.gallery.scroll.verticalScrollBar().valueChanged.connect(self.stop_preview)
        QShortcut(QKeySequence.StandardKey.Delete, self.gallery, self.remove_selected)
        QShortcut(
            QKeySequence.StandardKey.SelectAll, self.gallery, self.gallery.select_all
        )

        self.views = QStackedWidget(self)
        self.views.addWidget(self.gallery)
        self.views.addWidget(self.tree)

        self.covers_view_button = QPushButton(translate("Favourites", "Covers"), self)
        self.list_view_button = QPushButton(translate("Favourites", "List"), self)
        for button, view in (
            (self.covers_view_button, FavouritesView.COVERS),
            (self.list_view_button, FavouritesView.LIST),
        ):
            button.setCheckable(True)
            button.setAutoExclusive(True)
            button.clicked.connect(lambda _=False, view=view: self._view_picked(view))

        view_label = QLabel(translate("Favourites", "View:"), self)

        # how big each cover is shown, as many across as there is room for
        self.cover_width_box = QSpinBox(self)
        self.cover_width_box.setRange(80, 1200)
        self.cover_width_box.setValue(
            Settings().get("favourites/cover_width") or TILE_SIZE.width()
        )
        self.cover_width_box.setToolTip(
            translate("Favourites", "How wide each cover is shown, in pixels")
        )
        self.cover_height_box = QSpinBox(self)
        self.cover_height_box.setRange(60, 1200)
        self.cover_height_box.setValue(
            Settings().get("favourites/cover_height") or TILE_SIZE.height()
        )
        self.cover_height_box.setToolTip(
            translate("Favourites", "How tall each cover is shown, in pixels")
        )
        self.cover_size_label = QLabel(translate("Favourites", "Cover size:"), self)
        self.cover_size_label.setBuddy(self.cover_width_box)
        self.cover_by_label = QLabel(COVER_SIZE_BY, self)

        self.gallery.set_cover_size(self._picked_cover_size())

        # drawn again once the boxes have stopped turning, not at each step
        self._cover_size_timer = QTimer(self)
        self._cover_size_timer.setSingleShot(True)
        self._cover_size_timer.setInterval(250)
        self._cover_size_timer.timeout.connect(self._cover_size_picked)
        self.cover_width_box.valueChanged.connect(self._cover_size_timer.start)
        self.cover_height_box.valueChanged.connect(self._cover_size_timer.start)

        self.view = None
        self._is_gallery_due = False
        self._is_picking = False

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Close
            if is_read_only
            else QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel,
            Qt.Orientation.Horizontal,
            self,
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        # opens those picked, then closes as OK does, the changes kept
        self.open_close_button = buttons.addButton(
            translate("Favourites", "Open and Close"),
            QDialogButtonBox.ButtonRole.ActionRole,
        )
        self.open_close_button.setIcon(QIcon.fromTheme("add-files"))
        self.open_close_button.clicked.connect(self.open_selected_and_close)

        actions = QHBoxLayout()
        actions.addWidget(self.open_button)
        actions.addWidget(self.new_window_button)
        for editing in (
            self.new_folder_button,
            self.rename_button,
            self.move_button,
            self.remove_button,
        ):
            actions.addWidget(editing)
            # nothing to change in what is only shown
            editing.setVisible(not is_read_only)
        actions.addStretch(1)

        cover_actions = QHBoxLayout()
        cover_actions.addWidget(self.find_cover_button)
        cover_actions.addWidget(self.find_missing_button)
        cover_actions.addWidget(self.url_cover_button)
        cover_actions.addWidget(self.new_frame_button)
        cover_actions.addWidget(self.covers_spinner)
        cover_actions.addWidget(self.covers_progress)
        cover_actions.addWidget(self.stop_covers_button)
        cover_actions.addStretch(1)

        views_bar = QHBoxLayout()
        views_bar.addWidget(view_label)
        views_bar.addWidget(self.covers_view_button)
        views_bar.addWidget(self.list_view_button)
        views_bar.addSpacing(16)
        views_bar.addWidget(self.cover_size_label)
        views_bar.addWidget(self.cover_width_box)
        views_bar.addWidget(self.cover_by_label)
        views_bar.addWidget(self.cover_height_box)
        views_bar.addStretch(1)
        # how they are shown, as the view is: off the row of buttons, for it
        # to fit a narrow window
        views_bar.addWidget(sort_label)
        views_bar.addWidget(self.sort_box)

        layout = QVBoxLayout(self)
        layout.addLayout(views_bar)
        layout.addWidget(self.views, 1)
        layout.addLayout(actions)
        layout.addLayout(cover_actions)
        layout.addWidget(buttons)

        self._set_cover_tooltips()

        self.tree.itemSelectionChanged.connect(self._update_buttons)
        self.tree.itemSelectionChanged.connect(self._selection_changed)
        self.tree.itemChanged.connect(self._renamed)

        self.sort = FavouritesSort.OWN
        # the next place in the folders' own order, for one made while sorted
        self._next_order = 0
        self._is_sorting = False

        self._fill(self.tree.invisibleRootItem(), favourites.root)
        self.tree.expandAll()
        self.covers.show_all()
        self._update_buttons()

        # one moved, made or removed: the folders dated again, and placed
        # again sorted by date
        self._is_refresh_due = False
        self.tree.model().rowsInserted.connect(self._contents_changed)
        self.tree.model().rowsRemoved.connect(self._contents_changed)

        sort = Settings().get("favourites/sort")
        self.sort_box.setCurrentIndex(max(self.sort_box.findData(sort), 0))
        self.sort_by(self.sort_box.currentData())
        self.sort_box.currentIndexChanged.connect(
            lambda _: self._sort_picked(self.sort_box.currentData())
        )

        self._open_big_enough()
        self.show_view(Settings().get("favourites/view"))

    # the view

    def _open_big_enough(self):
        """As big as it was left, maximized if it was; or, the first time,
        as big as shows four covers across and two rows of them; as far as
        the screen has room."""

        width = Settings().get("favourites/window_width") or 0
        height = Settings().get("favourites/window_height") or 0

        if width <= 0 or height <= 0:
            width = self.gallery.width_for(GRID_COLUMNS) + 24
            tile = self.gallery.tile_size
            height = 2 * (tile.height() + TILE_SPACE.height()) + 260
            width, height = max(width, 1100), max(height, 640)

        screen = self.screen() or QApplication.primaryScreen()
        if screen is not None:
            area = screen.availableGeometry()
            width = min(width, area.width() * 95 // 100)
            height = min(height, area.height() * 95 // 100)

        self.resize(width, height)

        if Settings().get("favourites/window_maximized"):
            self.setWindowState(self.windowState() | Qt.WindowState.WindowMaximized)

    def _keep_size(self):
        """How big it was left, for the next time: maximized, and as big as
        it was before it was, to go back to."""

        is_maximized = self.isMaximized()
        size = self.normalGeometry().size() if is_maximized else self.size()

        if size.isValid() and not size.isEmpty():
            Settings().set("favourites/window_width", size.width())
            Settings().set("favourites/window_height", size.height())

        Settings().set("favourites/window_maximized", is_maximized)

    def _view_picked(self, view: FavouritesView):
        Settings().set("favourites/view", view)
        self.show_view(view)

    def show_view(self, view: FavouritesView):
        """Shown as covers or as the list, what is picked kept."""

        if view == self.view:
            return

        self.stop_preview()
        self.view = view

        is_covers = view == FavouritesView.COVERS
        for widget in (
            self.cover_size_label,
            self.cover_width_box,
            self.cover_by_label,
            self.cover_height_box,
        ):
            widget.setVisible(is_covers)
        self.covers_view_button.setChecked(is_covers)
        self.list_view_button.setChecked(not is_covers)
        self.views.setCurrentWidget(self.gallery if is_covers else self.tree)

        if is_covers:
            self.gallery.rebuild()
            self.gallery.setFocus()
        else:
            current = self.tree.currentItem()
            if current is not None:
                self.tree.scrollToItem(current)
            self.tree.setFocus()

    def _picked_cover_size(self) -> QSize:
        return QSize(self.cover_width_box.value(), self.cover_height_box.value())

    def _cover_size_picked(self):
        size = self._picked_cover_size()
        Settings().set("favourites/cover_width", size.width())
        Settings().set("favourites/cover_height", size.height())
        self.gallery.set_cover_size(size)

    @property
    def is_covers_view(self) -> bool:
        return self.view == FavouritesView.COVERS

    def _gallery_changed(self, *_):
        """The covers made again from the tree, once it has settled."""

        if self._is_gallery_due:
            return

        self._is_gallery_due = True
        QTimer.singleShot(0, self._rebuild_gallery)

    def _rebuild_gallery(self):
        self._is_gallery_due = False

        if self.is_covers_view:
            self.gallery.rebuild()

    def _gallery_picked(self, tree_item):
        """A cover or a folder picked: picked in the tree, for the buttons."""

        self._is_picking = True
        self.tree.clearSelection()
        if tree_item is not None:
            self.tree.setCurrentItem(
                tree_item, 0, QItemSelectionModel.SelectionFlag.ClearAndSelect
            )
        self._is_picking = False

    def _gallery_picked_many(self, tree_items):
        """Several covers or folders picked: picked in the tree, the last
        current, for the buttons to work on all of them."""

        self._is_picking = True
        self.tree.clearSelection()
        for tree_item in tree_items:
            tree_item.setSelected(True)
        self.tree.setCurrentItem(
            tree_items[-1], 0, QItemSelectionModel.SelectionFlag.NoUpdate
        )
        self._is_picking = False
        self._update_buttons()

    def _selection_changed(self):
        if not self.is_covers_view or self._is_picking:
            return

        self.gallery.show_selection()

    def _picked_one(self):
        selected = self.tree.selectedItems()
        return selected[0] if len(selected) == 1 else None

    # the tree

    def _fill(self, parent_item, items):
        for item in items:
            if isinstance(item, FavouriteFolder):
                tree_item = self._folder_item(item.name, item.added)
                parent_item.addChild(tree_item)
                self._fill(tree_item, item.items)
            else:
                parent_item.addChild(self._video_item(item))

    def _folder_item(self, name: str, added) -> QTreeWidgetItem:
        tree_item = QTreeWidgetItem([name, "", "", "", _added_txt(added)])
        tree_item.setIcon(0, QIcon.fromTheme("favourites-folder"))
        tree_item.setData(0, ITEM_ADDED, added)
        tree_item.setFlags(
            Qt.ItemFlag.ItemIsEnabled
            | Qt.ItemFlag.ItemIsSelectable
            | Qt.ItemFlag.ItemIsEditable
            | Qt.ItemFlag.ItemIsDragEnabled
            | Qt.ItemFlag.ItemIsDropEnabled
        )
        self._keep_read_only(tree_item)
        return tree_item

    def _keep_read_only(self, tree_item) -> None:
        if self.is_read_only:
            tree_item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)

    def _video_item(self, video: FavouriteVideo) -> QTreeWidgetItem:
        loops = [count_txt(len(video.loops))] if video.loops else []
        loops.extend(
            _loop_start_txt(start)
            for start in (*video.earlier_loop_starts, video.loop_start)
            if start is not None
        )

        opens_at = (
            "" if video.position is None else ms_time_txt(video.position, strip=True)
        )

        tree_item = QTreeWidgetItem(
            [
                video.name,
                ", ".join(loops),
                opens_at,
                str(video.path),
                _added_txt(video.added),
            ]
        )
        tree_item.setIcon(
            0, QIcon.fromTheme("add-files" if video.search is None else "zoom")
        )
        tree_item.setToolTip(3, str(video.path))
        if video.search is not None:
            tree_item.setToolTip(0, search_favourite_txt(video.search))
        tree_item.setData(0, ITEM_FAVOURITE, video)
        # nothing is dropped into a video, only next to it
        tree_item.setFlags(
            Qt.ItemFlag.ItemIsEnabled
            | Qt.ItemFlag.ItemIsSelectable
            | Qt.ItemFlag.ItemIsEditable
            | Qt.ItemFlag.ItemIsDragEnabled
        )
        self._keep_read_only(tree_item)
        return tree_item

    def favourites(self) -> Favourites:
        """The favourites as the tree has them now."""

        return Favourites(self._read(self.tree.invisibleRootItem()))

    def _read(self, parent_item, is_as_shown: bool = False) -> list:
        """A folder's, in their own order, or as shown."""

        items = []

        for tree_item in self._children(parent_item, is_as_shown):
            name = tree_item.text(0).strip()
            video = tree_item.data(0, ITEM_FAVOURITE)

            if video is None:
                items.append(
                    FavouriteFolder(
                        name=name or translate("Favourites", "New Folder"),
                        items=self._read(tree_item, is_as_shown),
                        added=tree_item.data(0, ITEM_ADDED),
                    )
                )
            else:
                items.append(video.model_copy(update={"name": name or video.name}))

        return items

    def _children(self, parent_item, is_as_shown: bool = False) -> list:
        children = [parent_item.child(i) for i in range(parent_item.childCount())]

        if is_as_shown or self.sort == FavouritesSort.OWN:
            return children

        return sorted(children, key=lambda child: child.data(0, ITEM_ORDER))

    def _to_open(self, tree_items) -> tuple[list, list[list]]:
        """What the ones picked open, in the order shown: here, a video
        itself, and a folder's own videos, as Open All of its menu opens;
        in a new window each, the videos of each folder a folder picked
        holds. Several folders picked, each its own in a new window too, a
        window each, the videos picked still here. One within a folder
        picked goes with that folder."""

        picked = {id(tree_item) for tree_item in tree_items}
        # named after the folder, the one picked alone, as each in a window
        # of its own is
        here, apart = FolderVideos(), []
        # the folders those opened here are from
        folders_here = set()

        def is_within_picked(tree_item):
            parent = tree_item.parent()
            while parent is not None:
                if id(parent) in picked:
                    return True
                parent = parent.parent()
            return False

        is_each_apart = (
            sum(
                1
                for tree_item in tree_items
                if tree_item.data(0, ITEM_FAVOURITE) is None
                and not is_within_picked(tree_item)
            )
            > 1
        )

        def walk(parent_item):
            nonlocal is_video_picked

            for index in range(parent_item.childCount()):
                tree_item = parent_item.child(index)
                is_folder = tree_item.data(0, ITEM_FAVOURITE) is None

                if id(tree_item) in picked and not is_within_picked(tree_item):
                    if is_folder:
                        items = self._read(tree_item, is_as_shown=True)
                        own = videos_in(items)
                        name = tree_item.text(0).strip()
                        folder = self._names_to(tree_item)
                        if not is_each_apart:
                            here.extend(own)
                            here.name = name
                            if own:
                                folders_here.add(tuple(folder))
                        elif own:
                            apart.append(FolderVideos(own, name, folder))
                        apart.extend(folders_within(items, folder))
                    else:
                        here.append(self._read_video(tree_item))
                        folders_here.add(tuple(self._names_to(tree_item.parent())))
                        is_video_picked = True

                if is_folder:
                    walk(tree_item)

        is_video_picked = False

        walk(self.tree.invisibleRootItem())

        # videos picked with it: not the folder's alone
        if is_video_picked:
            here.name = None

        if len(folders_here) == 1:
            here.folder = list(folders_here.pop())

        return here, apart

    def _names_to(self, tree_item) -> list[str]:
        """The names down to a folder, it too; none for the top."""

        names = []
        while tree_item is not None:
            names.insert(0, tree_item.text(0).strip())
            tree_item = tree_item.parent()
        return names

    def _read_video(self, tree_item) -> FavouriteVideo:
        video = tree_item.data(0, ITEM_FAVOURITE)
        name = tree_item.text(0).strip()
        return video.model_copy(update={"name": name or video.name})

    def open_selected(self):
        self._open(self.tree.selectedItems())

    def open_selected_and_close(self):
        if not any(self._to_open(self.tree.selectedItems())):
            return

        self.open_selected()
        self.accept()

    def open_selected_in_new_window(self):
        """Those picked opened as Open opens them, but what Open opens here
        in a new window of its own; a folder that Open gives a window of its
        own still one."""

        here, apart = self._to_open(self.tree.selectedItems())
        windows = ([here] if here else []) + apart

        if windows:
            self.open_apart_requested.emit(windows)

    def _open(self, tree_items):
        here, apart = self._to_open(tree_items)

        if here or apart:
            self.open_requested.emit(here, apart)

    # the video under the mouse shown moving

    def _hovered(self, tree_item, _column=0):
        # the row under the mouse marked, whatever it is
        self.tree.set_hovered(tree_item)

        video = tree_item.data(0, ITEM_FAVOURITE)

        if video is None or tree_item is self._preview_item:
            if video is None:
                self.stop_preview()
            return

        self.stop_preview()

        # not while one is dragged about; whether its file is there is left
        # to the previewer's process, a drive asleep taking seconds to say
        if QApplication.mouseButtons() != Qt.MouseButton.NoButton:
            return

        self._preview_item = tree_item
        self._preview_timer.start()

        # started meanwhile, for it to be ready once the mouse has rested
        self._clip_previewer().warm_up()

    def _gallery_hovered(self, tree_item):
        """The cover the mouse rests on shown moving in its tile, a moment
        after it has come to it."""

        if tree_item is not None and tree_item is self._preview_item:
            return

        self.stop_preview()

        if tree_item is None:
            return

        if QApplication.mouseButtons() != Qt.MouseButton.NoButton:
            return

        self._preview_item = tree_item
        self._preview_timer.start()

        # started meanwhile, for it to be ready once the mouse has rested
        self._clip_previewer().warm_up()

    def _show_preview(self):
        self._preview_timer.stop()
        tree_item = self._preview_item

        if tree_item is None or tree_item.treeWidget() is not self.tree:
            return

        path = Path(tree_item.data(0, ITEM_FAVOURITE).path)
        previewer = self._clip_previewer()

        if self.is_covers_view:
            # as big as the tile it is shown in
            tile = self.gallery.tile_size
            if not previewer.is_readable(path) or not previewer.play(
                path, size=max(tile.width(), tile.height())
            ):
                self._preview_item = None
            else:
                self.gallery.show_loading(tree_item)
            return

        size = Settings().get("favourites/preview_size")

        if not previewer.is_readable(path) or not previewer.play(path, size=size):
            self._preview_item = None
            return

        self._preview.clear_frame()
        self._preview.set_cover(self.covers.kept_picture(tree_item))

    def _clip_previewer(self):
        if self._previewer is None:
            from gridplayer.utils.clip_preview import ClipPreviewer

            self._previewer = ClipPreviewer(self)
            self._previewer.frame.connect(self._on_preview_frame)
            self._previewer.failed.connect(self.stop_preview)

        return self._previewer

    def _on_preview_frame(self, image):
        if self._preview_item is None:
            return

        if self.is_covers_view:
            self.gallery.show_frame(self._preview_item, image)
            return

        self._preview.show_frame(QPixmap.fromImage(image), QCursor.pos())

    def stop_preview(self, *_):
        self._preview_timer.stop()
        self._preview_item = None
        self._preview.hide()
        self.gallery.stop_frames()

        if self._previewer is not None:
            self._previewer.stop()

    def eventFilter(self, watched, event):
        if watched is self.tree.viewport() and event.type() in {
            QEvent.Type.Leave,
            QEvent.Type.MouseButtonPress,
            QEvent.Type.Wheel,
        }:
            self.stop_preview()

            # the rows move under the mouse as they scroll: marked again
            # as it next moves
            if event.type() != QEvent.Type.MouseButtonPress:
                self.tree.set_hovered(None)

        return super().eventFilter(watched, event)

    def done(self, result):
        if self.isVisible():
            self._keep_size()

        self.stop_preview()
        self.covers.close()

        if self._previewer is not None:
            self._previewer.close()
            self._previewer = None

        super().done(result)

    # sorted

    def _sort_picked(self, sort: FavouritesSort):
        Settings().set("favourites/sort", sort)
        self.sort_by(sort)

    def sort_by(self, sort: FavouritesSort):
        """Shown sorted so, each folder's own; their own order, taken from
        the tree while it shows it, put back for OWN."""

        if self.sort == FavouritesSort.OWN:
            self._number_own_order(self.tree.invisibleRootItem())

        self.sort = sort

        self.tree.setDragDropMode(
            QAbstractItemView.DragDropMode.InternalMove
            if sort == FavouritesSort.OWN and not self.is_read_only
            else QAbstractItemView.DragDropMode.NoDragDrop
        )

        self._sort_all(self.tree.invisibleRootItem())
        self._gallery_changed()

    def _number_own_order(self, parent_item):
        for index in range(parent_item.childCount()):
            tree_item = parent_item.child(index)
            self._is_sorting = True
            tree_item.setData(0, ITEM_ORDER, self._take_order())
            self._is_sorting = False
            self._number_own_order(tree_item)

    def _take_order(self) -> int:
        self._next_order += 1
        return self._next_order

    def _show_folder_dates(self):
        """Each folder dated by the latest within it, as it is sorted."""

        for tree_item in _all_within(self.tree.invisibleRootItem()):
            if tree_item.data(0, ITEM_FAVOURITE) is None:
                tree_item.setText(COLUMN_ADDED, _added_txt(_added_of(tree_item)))

    def _contents_changed(self, *_):
        if self._is_sorting or self._is_refresh_due:
            return

        self._is_refresh_due = True
        QTimer.singleShot(0, self._refresh)

    def _refresh(self):
        self._is_refresh_due = False
        self._gallery_changed()

        if self.sort in {FavouritesSort.ADDED, FavouritesSort.ADDED_DESC}:
            self._sort_all(self.tree.invisibleRootItem())
        else:
            self._show_folder_dates()

    def _sort_all(self, parent_item):
        self._show_folder_dates()
        self._sort_tree(parent_item)

    def _sort_tree(self, parent_item):
        self._sort_children(parent_item)

        for index in range(parent_item.childCount()):
            self._sort_tree(parent_item.child(index))

    def _sort_children(self, parent_item):
        shown = [parent_item.child(i) for i in range(parent_item.childCount())]
        children = sorted(shown, key=lambda child: child.data(0, ITEM_ORDER))

        children = sorted_by(
            children,
            self.sort,
            name_of=lambda child: child.text(0),
            added_of=_added_of,
        )

        if children == shown:
            return

        # taken out and put back, they forget being open and picked
        within = _all_within(parent_item)
        expanded = [item for item in within if item.isExpanded()]
        selected = [item for item in within if item.isSelected()]
        current = self.tree.currentItem()

        self._is_sorting = True
        parent_item.takeChildren()
        parent_item.addChildren(children)
        self._is_sorting = False

        for item in expanded:
            item.setExpanded(True)
        if current in within:
            self.tree.setCurrentItem(
                current, 0, QItemSelectionModel.SelectionFlag.NoUpdate
            )
        for item in selected:
            item.setSelected(True)

    def _renamed(self, tree_item, column: int):
        """One renamed is put where its new name goes, once its editor has
        closed."""

        if self._is_sorting or column != 0:
            return

        self._gallery_changed()

        if self.sort not in {FavouritesSort.NAME, FavouritesSort.NAME_DESC}:
            return

        QTimer.singleShot(0, lambda: self._resort_around(tree_item))

    def _resort_around(self, tree_item):
        if tree_item.treeWidget() is not self.tree:
            return

        self._sort_children(tree_item.parent() or self.tree.invisibleRootItem())
        self.tree.scrollToItem(tree_item)

    # what is done to it

    def _update_buttons(self):
        selected = self.tree.selectedItems()

        self.rename_button.setEnabled(len(selected) == 1)
        self.remove_button.setEnabled(bool(selected))
        self.move_button.setEnabled(bool(selected))
        is_any_to_open = any(self._to_open(selected))
        self.open_button.setEnabled(is_any_to_open)
        self.new_window_button.setEnabled(is_any_to_open)
        self.open_close_button.setEnabled(is_any_to_open)

        self._update_cover_buttons()

    # covers

    def _update_cover_buttons(self):
        self.find_cover_button.setEnabled(
            self.covers.can_find(self.tree.selectedItems())
        )
        self.find_missing_button.setEnabled(self.covers.can_find())
        self.new_frame_button.setEnabled(
            self.covers.can_make_frames(self.tree.selectedItems())
        )
        self.url_cover_button.setEnabled(self._picked_video() is not None)

    def _set_cover_tooltips(self):
        covers = self.covers
        then_frames = (
            " "
            + translate(
                "Favourites",
                "Then takes a frame from a random point of each left without"
                " a cover, unless it has one kept.",
            )
            if covers.is_framing
            else ""
        )

        if not covers.has_sources:
            self.tree.setColumnHidden(COLUMN_COVER, not covers.is_framing)

            if covers.is_framing:
                self.find_cover_button.setToolTip(
                    translate(
                        "Favourites",
                        "Takes a frame from a random point of each video"
                        " selected, and of those in the folders selected, that"
                        " has neither a cover nor a frame kept. Add a site in"
                        " Settings, under Covers, to look for covers first.",
                    )
                )
                self.find_missing_button.setToolTip(
                    translate(
                        "Favourites",
                        "Takes a frame from a random point of each video that"
                        " has neither a cover nor a frame kept. Add a site in"
                        " Settings, under Covers, to look for covers first.",
                    )
                )
                return

            no_sites = translate(
                "Favourites", "Add a site to look on in Settings first, under Covers."
            )
            self.find_cover_button.setToolTip(no_sites)
            self.find_missing_button.setToolTip(no_sites)
            return

        self.find_cover_button.setToolTip(
            translate(
                "Favourites",
                "Looks for the covers of the videos selected, and of those"
                " in the folders selected, whatever their paths.",
            )
            + then_frames
        )

        if not covers.is_set:
            self.find_missing_button.setToolTip(
                translate(
                    "Favourites",
                    "Set which videos have covers in Settings first, under"
                    " Covers. Find Covers for Selected looks for any video.",
                )
                + then_frames
            )
        elif covers.is_framing:
            self.find_missing_button.setToolTip(
                translate(
                    "Favourites",
                    "Looks for the covers missing of the videos whose paths"
                    " match the pattern set in Settings.",
                )
                + then_frames
            )

    def find_selected_covers(self):
        """Looked for anew for the videos picked, and those in the folders
        picked, whatever their paths: a cover kept replaced by the one
        found, still had where none is; then, if frames are wanted, a
        frame taken of each left with neither a cover nor a frame."""

        self.covers.find(self.tree.selectedItems())

    def find_missing_covers(self):
        """Those the pattern takes without a cover looked for; then, if
        frames are wanted, a frame taken of each video left with neither."""

        self.covers.find()

    def _picked_video(self):
        """The one video picked, None for none, a folder or several."""

        picked = self._picked_one()

        if picked is None or picked.data(0, ITEM_FAVOURITE) is None:
            return None

        return picked

    def set_selected_cover_from_url(self):
        """The cover of the one video picked set from a link asked for."""

        tree_item = self._picked_video()

        if tree_item is None:
            return

        url = self.ask_cover_url(tree_item.text(0))

        if url:
            self.covers.set_from_url(tree_item, url)

    def ask_cover_url(self, name: str) -> str | None:
        from gridplayer.dialogs.cover_url import ask_cover_url

        return ask_cover_url(self, name)

    def _cover_not_set(self, name: str, why: str):
        QCustomMessageBox.warning(
            self,
            translate("Covers", "Set Cover from URL"),
            translate(
                "Favourites", "The cover of {NAME} could not be set: {WHY}"
            ).format(NAME=name, WHY=why),
        )

    def new_selected_frames(self):
        """Another frame taken for each video picked, and those in the
        folders picked, that has no cover of its own."""

        self.covers.make_frames(self.tree.selectedItems(), is_again=True)

    def _frames_came(self, keys: set):
        if self.is_covers_view:
            self.gallery.update_covers(keys)

        self._update_cover_buttons()

    def _covers_progressed(self):
        if self.is_covers_view:
            self.gallery.update_covers(self.covers.found_now)

        self.covers_spinner.setVisible(self.covers.is_looking)
        self.covers_progress.setText(self.covers.progress_txt())
        self.stop_covers_button.setVisible(self.covers.is_looking)
        self._update_cover_buttons()

    def _new_folder_parent(self):
        """Where a new folder goes: into the folder picked, beside the video
        picked, at the top with nothing picked."""

        current = self.tree.currentItem()

        if current is None or not current.isSelected():
            return self.tree.invisibleRootItem()

        if current.data(0, ITEM_FAVOURITE) is None:
            return current

        return current.parent() or self.tree.invisibleRootItem()

    def new_folder(self):
        if self.is_read_only:
            return

        name = _new_folder_name(self)

        if name is None:
            return

        parent_item = self._new_folder_parent()

        tree_item = self._folder_item(name, added_now())
        tree_item.setData(0, ITEM_ORDER, self._take_order())
        parent_item.addChild(tree_item)
        parent_item.setExpanded(True)
        if self.sort != FavouritesSort.OWN:
            self._sort_children(parent_item)

        self.tree.setCurrentItem(tree_item)

    def rename_selected(self):
        if self.is_read_only:
            return

        selected = self.tree.selectedItems()

        if len(selected) != 1:
            return

        if not self.is_covers_view:
            self.tree.editItem(selected[0], 0)
            return

        # no list to type into: asked for
        name = selected[0].text(0)
        new_name = QCustomTextInput.get_text(
            self, translate("Favourites", "Rename"), name
        ).strip()

        if new_name and new_name != name:
            selected[0].setText(0, new_name)

    def remove_selected(self):
        if self.is_read_only:
            return

        selected = self.tree.selectedItems()

        if not self._is_removing_sure(selected):
            return

        for tree_item in selected:
            parent_item = tree_item.parent() or self.tree.invisibleRootItem()
            parent_item.removeChild(tree_item)

    def _moved_ones(self) -> list:
        """Those picked, in the order shown, but those within a folder
        picked, which go with it."""

        picked = {id(tree_item) for tree_item in self.tree.selectedItems()}

        def is_within_picked(tree_item):
            parent = tree_item.parent()
            while parent is not None:
                if id(parent) in picked:
                    return True
                parent = parent.parent()
            return False

        return [
            tree_item
            for tree_item in _all_within(self.tree.invisibleRootItem())
            if id(tree_item) in picked and not is_within_picked(tree_item)
        ]

    def _folders_to_move_into(self, moved: list) -> list:
        """(depth, title, tree item) of each folder, the top first, as
        shown; but those moved and those within them, which cannot hold
        themselves."""

        moved_ids = {id(tree_item) for tree_item in moved}
        root = self.tree.invisibleRootItem()
        folders = [(0, translate("Favourites", "Favourites"), root)]

        def walk(parent_item, depth):
            for index in range(parent_item.childCount()):
                tree_item = parent_item.child(index)

                if tree_item.data(0, ITEM_FAVOURITE) is not None:
                    continue
                if id(tree_item) in moved_ids:
                    continue

                folders.append((depth, tree_item.text(0).strip(), tree_item))
                walk(tree_item, depth + 1)

        walk(root, 1)

        return folders

    def move_selected(self):
        """Those picked moved into a folder of the viewer's picking, at the
        end of its own order, whatever it is shown sorted by."""

        if self.is_read_only:
            return

        moved = self._moved_ones()

        if not moved:
            return

        parents = {
            id(tree_item.parent() or self.tree.invisibleRootItem())
            for tree_item in moved
        }
        first_parent = moved[0].parent() or self.tree.invisibleRootItem()

        target = MoveToFolderDialog.ask(
            parent=self,
            folders=self._folders_to_move_into(moved),
            # where they are, when all are in one folder
            selected=first_parent if len(parents) == 1 else None,
        )

        if target is None:
            return

        self.move_into(moved, target)

    def move_into(self, moved: list, target) -> None:
        within = _all_within(self.tree.invisibleRootItem())
        expanded = [item for item in within if item.isExpanded()]

        for tree_item in moved:
            parent_item = tree_item.parent() or self.tree.invisibleRootItem()

            if parent_item is target:
                continue

            parent_item.removeChild(tree_item)
            tree_item.setData(0, ITEM_ORDER, self._take_order())
            target.addChild(tree_item)

        for item in expanded:
            item.setExpanded(True)
        target.setExpanded(True)

        if self.sort != FavouritesSort.OWN:
            self._sort_children(target)

        self.tree.clearSelection()
        for tree_item in moved:
            tree_item.setSelected(True)
        self.tree.setCurrentItem(
            moved[0], 0, QItemSelectionModel.SelectionFlag.NoUpdate
        )
        self.tree.scrollToItem(moved[0])

    def _is_removing_sure(self, selected) -> bool:
        """Asked first when a folder is among them, as all it holds goes
        with it; videos alone go without asking."""

        folders = [i for i in selected if i.data(0, ITEM_FAVOURITE) is None]

        if not folders:
            return True

        if len(folders) == 1:
            question = translate(
                "Favourites", 'Remove the folder "{NAME}" and everything in it?'
            ).format(NAME=folders[0].text(0).strip())
        else:
            question = translate(
                "Favourites", "Remove {COUNT} folders and everything in them?"
            ).format(COUNT=count_txt(len(folders)))

        answer = QCustomMessageBox.question(
            self, translate("Favourites", "Remove"), question
        )

        return answer == QMessageBox.StandardButton.Yes

    @classmethod
    def edit(
        cls, parent, favourites: Favourites, on_open=None, on_open_apart=None
    ) -> Favourites | None:
        dialog = cls(favourites=favourites, parent=parent)
        dialog._connect_open(on_open, on_open_apart)

        if dialog.exec():
            return dialog.favourites()

        return None

    @classmethod
    def browse(
        cls,
        parent,
        favourites: Favourites,
        title: str,
        on_open=None,
        on_open_apart=None,
    ) -> None:
        """Shown read only, to be looked through and opened from; nothing
        kept from it."""

        dialog = cls(
            favourites=favourites, is_read_only=True, title=title, parent=parent
        )
        dialog._connect_open(on_open, on_open_apart)

        dialog.exec()

    def _connect_open(self, on_open, on_open_apart):
        if on_open is not None:
            self.open_requested.connect(on_open)

        if on_open_apart is not None:
            self.open_apart_requested.connect(on_open_apart)
