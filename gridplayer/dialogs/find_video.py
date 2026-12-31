"""Find Video: the videos open in every GridPlayer window, narrowed down to
those with the words typed in their names, for one to be gone to."""

from typing import NamedTuple

from PyQt6.QtCore import QEvent, Qt
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QHeaderView,
    QLabel,
    QLineEdit,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
)

from gridplayer.utils.file_search import name_matches, search_words
from gridplayer.utils.qt import bold, count_txt, translate

_DATA = Qt.ItemDataRole.UserRole

# the keys that go through the list with the words still being typed
_LIST_KEYS = {
    Qt.Key.Key_Up,
    Qt.Key.Key_Down,
    Qt.Key.Key_PageUp,
    Qt.Key.Key_PageDown,
}


class OpenVideo(NamedTuple):
    """A video open in a window: its cell, what it is called, and the name
    of its file or its link."""

    block_id: str
    name: str
    file_name: str
    uri: str


class OpenWindow(NamedTuple):
    """A window open: its id among them, "" for this one, the name of what
    is open in it, if any, and its videos."""

    window_id: str
    name: str
    videos: list[OpenVideo]


class FindVideoDialog(QDialog):
    def __init__(self, own: OpenWindow, parent=None):
        super().__init__(parent)

        self.setWindowTitle(translate("Dialog - Find video", "Find Video"))
        self.setMinimumSize(560, 380)

        self._windows = [own]
        self._is_waiting = True

        self._words = QLineEdit()
        self._words.setPlaceholderText(
            translate("Dialog - Find video", "Part of the video's name")
        )
        self._words.setClearButtonEnabled(True)
        self._words.textChanged.connect(self._fill)
        self._words.installEventFilter(self)

        self._list = QTreeWidget()
        self._list.setRootIsDecorated(False)
        self._list.setUniformRowHeights(True)
        self._list.setAllColumnsShowFocus(True)
        self._list.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self._list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._list.setHeaderLabels(
            [
                translate("Dialog - Find video", "Video"),
                #: heading of a column: which GridPlayer window a video is in
                translate("Dialog - Find video", "Window"),
            ]
        )
        header = self._list.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        header.resizeSection(1, 190)
        self._list.itemDoubleClicked.connect(lambda *_: self.accept())
        self._list.currentItemChanged.connect(self._update)

        self._note = QLabel()
        self._note.setEnabled(False)

        buttons = QDialogButtonBox()
        self._go = buttons.addButton(
            translate("Dialog - Find video", "Go to Video"),
            QDialogButtonBox.ButtonRole.AcceptRole,
        )
        buttons.addButton(QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        for button in buttons.buttons():
            button.setAutoDefault(False)
        self._go.setDefault(True)
        bold(self._go)

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(10)
        root.addWidget(self._words)
        root.addWidget(self._list, 1)
        root.addWidget(self._note)
        root.addWidget(buttons)

        self._fill()
        self._words.setFocus()

    def set_others(self, windows: list[OpenWindow]) -> None:
        """The other windows' videos, once they have said."""

        self._windows = [self._windows[0], *windows]
        self._is_waiting = False
        self._fill()

    def picked(self) -> tuple[str, str] | None:
        """The window and the cell of the video picked."""

        item = self._list.currentItem()
        return None if item is None else item.data(0, _DATA)

    def eventFilter(self, watched, event):
        if (
            watched is self._words
            and event.type() == QEvent.Type.KeyPress
            and event.key() in _LIST_KEYS
        ):
            self._list.keyPressEvent(event)
            return True
        return super().eventFilter(watched, event)

    def _fill(self, *_):
        words = search_words(self._words.text())
        picked = self.picked()

        items, current = [], None
        for number, window in enumerate(self._windows, start=1):
            window_name = _window_label(number, window.name)
            for video in window.videos:
                if not name_matches(f"{video.name}\n{video.file_name}", words):
                    continue
                item = QTreeWidgetItem([_shown_name(video), window_name])
                item.setData(0, _DATA, (window.window_id, video.block_id))
                item.setToolTip(0, video.uri)
                item.setToolTip(1, window_name)
                items.append(item)
                if item.data(0, _DATA) == picked:
                    current = item

        self._list.clear()
        self._list.addTopLevelItems(items)
        if items:
            self._list.setCurrentItem(current or items[0])

        self._note.setText(self._note_text(len(items)))
        self._update()

    def _note_text(self, count: int) -> str:
        if self._is_waiting:
            return translate("Dialog - Find video", "Asking the other windows...")
        if not any(window.videos for window in self._windows):
            return translate("Dialog - Find video", "No videos are open.")
        if not count:
            return translate("Dialog - Find video", "No open video has that name.")
        return translate("Dialog - Find video", "Videos: {COUNT}").format(
            COUNT=count_txt(count)
        )

    def _update(self, *_):
        self._go.setEnabled(self._list.currentItem() is not None)

    def accept(self):
        # Enter with none found
        if self._list.currentItem() is not None:
            super().accept()


def _shown_name(video: OpenVideo) -> str:
    # a title of its own, with the file it is also found by
    if not video.file_name or video.file_name == video.name:
        return video.name
    return f"{video.name} ({video.file_name})"


def _window_label(number: int, name: str) -> str:
    if number == 1:
        label = translate("Dialog - Find video", "This window")
    else:
        label = translate("Dialog - Find video", "Window {NUMBER}").format(
            NUMBER=count_txt(number)
        )
    return f"{label} - {name}" if name else label
