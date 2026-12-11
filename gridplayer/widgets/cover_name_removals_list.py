"""The Covers page's list of what is taken out of a video's file name
before its cover is searched for: .1080p, for hello.1080p.mkv to be
searched for as hello (see utils.covers.search_name)."""

from PyQt6 import QtWidgets
from PyQt6.QtCore import Qt, pyqtSignal

from gridplayer.models.cover_sources import CoverNameRemovals
from gridplayer.utils.qt import translate
from gridplayer.widgets.resolver_patterns_list import TableWidgetDragRows
from gridplayer.widgets.settings_controls import RoundedBox, icon_button

# how many entries are seen without scrolling
ROWS_SEEN = 4


class CoverNameRemovalsList(QtWidgets.QWidget):
    # an entry added, removed, moved or edited
    changed = pyqtSignal()

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.table = TableWidgetDragRows(parent=self)
        self.table.setColumnCount(1)
        self.table.setHorizontalHeaderLabels(
            [translate("SettingsDialog", "Text taken out")]
        )
        header = self.table.header_view
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft)
        header.setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeMode.Stretch)

        # a few seen at once, on a page that has others to share it with
        self.table.setMinimumHeight(
            header.sizeHint().height()
            + ROWS_SEEN * self.table.verticalHeader().defaultSectionSize()
            + 2 * self.table.frameWidth()
        )

        self.table.horizontalHeaderItem(0).setToolTip(
            translate(
                "SettingsDialog",
                "Taken out of the video's file name wherever it is in it, in"
                " any letter case, before the name is searched for: with"
                " .1080p here, hello.1080p.mkv is searched for as hello. The"
                " dots, dashes and spaces left at the ends go too. Covers"
                " already found stay the videos' own.",
            )
        )

        self.table.edited.connect(self.changed)

        self.add_button = self._button(
            "add", translate("SettingsDialog", "Add"), self.add_blank_row, False
        )
        self.edit_button = self._button(
            "rename", translate("SettingsDialog", "Edit"), self.edit_current
        )
        self.remove_button = self._button(
            "remove", translate("SettingsDialog", "Remove"), self.table.remove_selected
        )

        buttons = QtWidgets.QHBoxLayout()
        for button in (self.add_button, self.edit_button, self.remove_button):
            buttons.addWidget(button)
        buttons.addStretch()

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(buttons)
        layout.addWidget(RoundedBox(self.table))

    def _button(self, icon, tooltip, callback, is_selection_needed=True):
        button = icon_button(icon, tooltip)
        button.clicked.connect(callback)
        if is_selection_needed:
            button.setEnabled(False)
            self.table.is_something_selected.connect(button.setEnabled)
        return button

    def add_blank_row(self):
        """An entry to fill in, edited at once; an empty one there is gone
        to instead."""

        for row_idx in range(self.table.rowCount()):
            if not self._text(row_idx):
                self._edit_row(row_idx)
                return

        self._edit_row(self._add_row(""))

    def edit_current(self):
        row_idx = self.table.currentRow()

        if row_idx >= 0:
            self._edit_row(row_idx)

    def rows_data(self) -> CoverNameRemovals:
        return CoverNameRemovals(
            [
                self._text(row_idx)
                for row_idx in range(self.table.rowCount())
                if self._text(row_idx)
            ]
        )

    def set_rows(self, removals: CoverNameRemovals):
        """These entries in place of the ones there are."""

        with self.table.batch():
            self.table.setRowCount(0)
            for removal in removals:
                self._add_row(removal)

    def _add_row(self, text: str) -> int:
        with self.table.batch():
            row_idx = self.table.add_new_row()

            item = QtWidgets.QTableWidgetItem(text)
            # dropped only in between rows
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsDropEnabled)
            self.table.setItem(row_idx, 0, item)

        return row_idx

    def _edit_row(self, row_idx: int):
        self.table.set_current_row_idx(row_idx)
        self.table.editItem(self.table.item(row_idx, 0))

    def _text(self, row_idx: int) -> str:
        item = self.table.item(row_idx, 0)
        # spaces at its ends would be hard to see, and are not wanted
        return item.text().strip() if item is not None else ""
