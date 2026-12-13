"""Asked for a list of the files whose names have some words in them: the
words, where they are looked for (folders, or the whole computer with
Everything), and the order the list plays in."""

from pathlib import Path
from typing import NamedTuple

from PyQt6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
)

from gridplayer.dialogs.add_choice import INDENT_PX, indented
from gridplayer.utils.file_search import search_words
from gridplayer.utils.qt import bold, translate

# the orders a search list can play in, as kept in the settings
ORDER_NAME = "name"
ORDER_NEWEST = "newest"
ORDER_OLDEST = "oldest"


class SearchChoice(NamedTuple):
    words: str
    # none for the whole computer
    folders: tuple[Path, ...]
    is_recursive: bool
    order: str
    is_new_window: bool


class SearchFilesDialog(QDialog):
    def __init__(self, last: SearchChoice, is_everything_running: bool, parent=None):
        """last is what was asked the time before, to start from;
        is_everything_running whether the whole computer can be searched."""

        super().__init__(parent)

        self.setWindowTitle(translate("Dialog - Search files", "Search Files"))

        self._words = QLineEdit(last.words)
        self._words.setPlaceholderText(
            translate("Dialog - Search files", "Words in the file name")
        )
        self._words.setClearButtonEnabled(True)

        self._in_folders = QRadioButton(
            translate("Dialog - Search files", "In these folders")
        )
        self._everywhere = QRadioButton(
            translate("Dialog - Search files", "The whole computer (Everything)")
        )

        self._choices = QButtonGroup(self)
        self._choices.addButton(self._in_folders)
        self._choices.addButton(self._everywhere)

        self._folders = QListWidget()
        self._folders.addItems([str(folder) for folder in last.folders])
        self._folders.setMinimumHeight(90)
        self._folders.setMaximumHeight(140)

        self._add_folder = QPushButton(translate("Dialog - Search files", "Add..."))
        self._remove_folder = QPushButton(translate("Dialog - Search files", "Remove"))
        self._add_folder.clicked.connect(self._ask_folder)
        self._remove_folder.clicked.connect(self._remove_picked)

        folder_buttons = QVBoxLayout()
        folder_buttons.addWidget(self._add_folder)
        folder_buttons.addWidget(self._remove_folder)
        folder_buttons.addStretch(1)

        folder_line = QHBoxLayout()
        folder_line.addWidget(self._folders, 1)
        folder_line.addLayout(folder_buttons)

        self._recursive_box = QCheckBox(
            translate("Dialog - Search files", "Include subfolders")
        )
        self._recursive_box.setChecked(last.is_recursive)

        self._everything_note = QLabel(
            translate(
                "Dialog - Search files",
                "Everything (voidtools) is not running. Start it to search"
                " the whole computer.",
            )
        )
        self._everything_note.setWordWrap(True)
        self._everything_note.setEnabled(False)

        self._order = QComboBox()
        self._order.addItem(translate("Dialog - Search files", "Name"), ORDER_NAME)
        self._order.addItem(
            translate("Dialog - Search files", "Date modified, newest first"),
            ORDER_NEWEST,
        )
        self._order.addItem(
            translate("Dialog - Search files", "Date modified, oldest first"),
            ORDER_OLDEST,
        )
        self._order.setCurrentIndex(max(0, self._order.findData(last.order)))

        self._new_window_box = QCheckBox(
            translate("Dialog - Search files", "Open in a new window")
        )
        self._new_window_box.setChecked(last.is_new_window)

        form = QFormLayout()
        form.addRow(translate("Dialog - Search files", "Find:"), self._words)
        form.addRow(translate("Dialog - Search files", "Sort by:"), self._order)

        buttons = QDialogButtonBox()
        self._search_button = buttons.addButton(
            translate("Dialog - Search files", "Search"),
            QDialogButtonBox.ButtonRole.AcceptRole,
        )
        buttons.addButton(QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        for button in buttons.buttons():
            button.setAutoDefault(False)
        self._search_button.setDefault(True)

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(10)
        root.addLayout(form)
        root.addSpacing(4)
        root.addWidget(self._in_folders)
        root.addLayout(indented_layout(folder_line))
        root.addLayout(indented(self._recursive_box))
        root.addWidget(self._everywhere)
        root.addLayout(indented(self._everything_note))
        root.addSpacing(4)
        root.addWidget(self._new_window_box)
        root.addSpacing(6)
        root.addWidget(buttons)

        bold(self._search_button)

        self._everywhere.setEnabled(is_everything_running)
        self._everything_note.setVisible(not is_everything_running)

        if last.folders or not is_everything_running:
            self._in_folders.setChecked(True)
        else:
            self._everywhere.setChecked(True)

        self._words.textChanged.connect(self._update)
        self._in_folders.toggled.connect(self._update)
        self._folders.itemSelectionChanged.connect(self._update)
        self._update()

        self.setMinimumWidth(480)

        self._words.setFocus()

    def _ask_folder(self):
        start = self._folders.item(self._folders.count() - 1)

        folder = QFileDialog.getExistingDirectory(
            self,
            translate("Dialog - Search files", "Folder to search in"),
            "" if start is None else start.text(),
        )

        if not folder:
            return

        folder = str(Path(folder))

        if folder not in self.folder_texts():
            self._folders.addItem(folder)

        self._update()

    def _remove_picked(self):
        for item in self._folders.selectedItems():
            self._folders.takeItem(self._folders.row(item))

        self._update()

    def folder_texts(self) -> list[str]:
        return [self._folders.item(i).text() for i in range(self._folders.count())]

    def add_folder(self, folder: Path):
        self._folders.addItem(str(folder))
        self._update()

    def _update(self):
        is_in_folders = self._in_folders.isChecked()

        for widget in (
            self._folders,
            self._add_folder,
            self._recursive_box,
        ):
            widget.setEnabled(is_in_folders)

        self._remove_folder.setEnabled(
            is_in_folders and bool(self._folders.selectedItems())
        )

        self._search_button.setEnabled(
            bool(search_words(self._words.text()))
            and (not is_in_folders or self._folders.count() > 0)
        )

    def choice(self) -> SearchChoice:
        is_in_folders = self._in_folders.isChecked()

        return SearchChoice(
            words=" ".join(search_words(self._words.text())),
            folders=(
                tuple(Path(text) for text in self.folder_texts())
                if is_in_folders
                else ()
            ),
            is_recursive=self._recursive_box.isChecked(),
            order=self._order.currentData(),
            is_new_window=self._new_window_box.isChecked(),
        )

    @classmethod
    def ask(
        cls, last: SearchChoice, is_everything_running: bool, parent=None
    ) -> SearchChoice | None:
        dialog = cls(last, is_everything_running, parent=parent)

        is_asked = dialog.exec() == QDialog.DialogCode.Accepted
        choice = dialog.choice()

        dialog.deleteLater()

        return choice if is_asked else None


def indented_layout(layout) -> QHBoxLayout:
    line = QHBoxLayout()
    line.setContentsMargins(INDENT_PX, 0, 0, 0)
    line.addLayout(layout, 1)
    return line
