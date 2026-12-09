"""The Covers page's table of sites: a search address and a CSS selector
each, tried from the top, the next when one has no cover."""

from PyQt6 import QtWidgets
from PyQt6.QtCore import Qt, pyqtSignal

from gridplayer.models.cover_sources import CoverSource, CoverSources
from gridplayer.utils.qt import translate
from gridplayer.widgets.resolver_patterns_list import TableWidgetDragRows
from gridplayer.widgets.settings_controls import RoundedBox, icon_button

COLUMN_URL = 0
COLUMN_SELECTOR = 1


class CoverSourcesList(QtWidgets.QWidget):
    # a row added, removed, moved or edited
    changed = pyqtSignal()

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.table = TableWidgetDragRows(parent=self)
        self.table.setColumnCount(2)
        self.table.setHorizontalHeaderLabels(
            [
                translate("SettingsDialog", "Search address"),
                translate("SettingsDialog", "Cover (CSS selector or JSON field)"),
            ]
        )
        header = self.table.header_view
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft)
        header.setSectionResizeMode(
            COLUMN_URL, QtWidgets.QHeaderView.ResizeMode.Stretch
        )
        header.setSectionResizeMode(
            COLUMN_SELECTOR, QtWidgets.QHeaderView.ResizeMode.Interactive
        )
        header.resizeSection(COLUMN_SELECTOR, 260)

        self.table.horizontalHeaderItem(COLUMN_URL).setToolTip(
            translate(
                "SettingsDialog",
                "The video's file name, without its extension, is added to the"
                " end of this address, or put in place of {name} if it has one."
                " The page that comes back is searched for the cover.",
            )
        )
        self.table.horizontalHeaderItem(COLUMN_SELECTOR).setToolTip(
            translate(
                "SettingsDialog",
                "Picks the cover on the search page: the first element it"
                " matches, by its src, data-src, srcset, href or content.\n"
                "For a site that answers in JSON, the path to the field that"
                " holds the cover's link instead: fields joined by dots, a"
                " number for a place in a list, commas between paths to try in"
                " turn (images.jacket_image.large2, images.jacket_image.large).",
            )
        )

        self.table.edited.connect(self.changed)

        self.add_button = self._button(
            "add", translate("SettingsDialog", "Add"), self.add_blank_row, False
        )
        self.remove_button = self._button(
            "remove", translate("SettingsDialog", "Remove"), self.table.remove_selected
        )
        self.up_button = self._button(
            "move-up",
            translate("SettingsDialog", "Move up"),
            self.table.move_selected_up,
        )
        self.down_button = self._button(
            "move-down",
            translate("SettingsDialog", "Move down"),
            self.table.move_selected_down,
        )

        buttons = QtWidgets.QHBoxLayout()
        for button in (
            self.add_button,
            self.remove_button,
            self.up_button,
            self.down_button,
        ):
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
        """A row to fill in, its address edited at once; an empty one
        there is gone to instead."""

        for row_idx in range(self.table.rowCount()):
            if not self._text(row_idx, COLUMN_URL) and not self._text(
                row_idx, COLUMN_SELECTOR
            ):
                self.table.set_current_row_idx(row_idx)
                self.table.editItem(self.table.item(row_idx, COLUMN_URL))
                return

        row_idx = self._add_row(CoverSource())
        self.table.set_current_row_idx(row_idx)
        self.table.editItem(self.table.item(row_idx, COLUMN_URL))

    def rows_data(self) -> CoverSources:
        return CoverSources(
            [
                CoverSource(
                    search_url=self._text(row_idx, COLUMN_URL),
                    selector=self._text(row_idx, COLUMN_SELECTOR),
                )
                for row_idx in range(self.table.rowCount())
                if self._text(row_idx, COLUMN_URL)
                or self._text(row_idx, COLUMN_SELECTOR)
            ]
        )

    def set_rows(self, sources: CoverSources):
        """These rows in place of the ones there are."""

        with self.table.batch():
            self.table.setRowCount(0)
            for source in sources:
                self._add_row(source)

    def _add_row(self, source: CoverSource) -> int:
        with self.table.batch():
            row_idx = self.table.add_new_row()

            for col_idx, text in (
                (COLUMN_URL, source.search_url),
                (COLUMN_SELECTOR, source.selector),
            ):
                item = QtWidgets.QTableWidgetItem(text)
                # dropped only in between rows
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsDropEnabled)
                self.table.setItem(row_idx, col_idx, item)

        return row_idx

    def _text(self, row_idx: int, col_idx: int) -> str:
        item = self.table.item(row_idx, col_idx)
        return item.text().strip() if item is not None else ""
