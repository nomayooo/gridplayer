"""Cells picked out (Ctrl+Click, or Select in a cell's menu; Shift+Click for
all those from the one picked last up to it, in the grid's order) and moved to a
new window: another player, started for them, which takes each as it was,
its place in the video, its loops, its bookmarks and its list along, as a
cell dragged to another player comes; and gone from this one.

The new window is a playlist of no file, closed without being asked about,
until it is saved.
"""

import os
import tempfile
from pathlib import Path
from uuid import uuid4

from PyQt6.QtCore import QProcess, pyqtSignal

from gridplayer.models.media_list import as_path
from gridplayer.models.moved_cells import MovedCell, MovedCells
from gridplayer.models.video import VideoBlockMime
from gridplayer.player.managers.base import ManagerBase
from gridplayer.utils.drop_zone import DropZone
from gridplayer.utils.new_window import new_window_command, new_window_files_command
from gridplayer.utils.qt import translate


class NewWindowManager(ManagerBase):
    # the videos moved into this window, for the grid to lay out
    cells_moved_in = pyqtSignal(list)

    error = pyqtSignal(str)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)

        # the cells picked out, by id
        self._selected: list[str] = []

        # the cell a range is picked from (Shift+Click): the one picked last
        self._anchor: str | None = None

    @property
    def commands(self):
        return {
            "toggle_cell_selected": self.cmd_toggle_cell_selected,
            "select_cell_range": self.cmd_select_cell_range,
            "add_cell_range": self.cmd_add_cell_range,
            "clear_cell_selection": self.cmd_clear_cell_selection,
            "is_active_cell_selected": self.is_active_cell_selected,
            "is_any_cells_selected": self.is_any_cells_selected,
            "selected_cells": self._selected_blocks,
            "move_to_new_window": self.cmd_move_to_new_window,
            "open_in_new_window": self.cmd_open_in_new_window,
            "open_list_in_new_window": self.cmd_open_list_in_new_window,
            "open_files_in_new_window": self.cmd_open_files_in_new_window,
            "open_new_window": self.cmd_open_new_window,
            "open_moved_cells": self.open_moved_cells,
            "close_cells": self.cmd_close_cells,
            "duplicate_cells": self.cmd_duplicate_cells,
        }

    # picking them out

    def cmd_toggle_cell_selected(self):
        block = self._ctx.active_block

        if block is None:
            return

        if block.id in self._selected:
            self._selected.remove(block.id)
            block.is_selected = False
        else:
            self._selected.append(block.id)
            block.is_selected = True

        self._anchor = block.id

    def cmd_add_cell_range(self):
        """The cells from the one picked last up to the active one picked out
        as well, the others picked kept (Ctrl+Shift+Click)."""

        self._pick_range(is_kept=True)

    def cmd_select_cell_range(self):
        """The cells from the one picked last up to the active one, in the
        grid's order, the ones picked out, and no others: as a file manager
        has it, a range clicked again from the same one grows or shrinks to
        where it is clicked. With none picked yet, the active one alone, the
        range starting from it."""

        self._pick_range(is_kept=False)

    def _pick_range(self, is_kept: bool):
        block = self._ctx.active_block

        if block is None:
            return

        in_grid = self._ctx.video_blocks.blocks_for_ids(
            self._ctx.commands.layout_order()
        )
        ids = [b.id for b in in_grid]

        if self._anchor not in ids or block.id not in ids:
            self._anchor = block.id

        first, last = sorted((ids.index(self._anchor), ids.index(block.id)))
        in_range = in_grid[first : last + 1]

        if not is_kept:
            for each in in_grid:
                each.is_selected = False
            self._selected = []

        for each in in_range:
            each.is_selected = True
            if each.id not in self._selected:
                self._selected.append(each.id)

    def cmd_clear_cell_selection(self):
        for block in self._selected_blocks():
            block.is_selected = False

        self._selected = []
        self._anchor = None

    def is_active_cell_selected(self) -> bool:
        block = self._ctx.active_block

        return block is not None and block.id in self._selected

    def is_any_cells_selected(self) -> bool:
        return bool(self._selected_blocks())

    def _acted_on(self) -> list:
        """What a cell's own action is for: the cells picked out, when it is
        one of them that is asked; else the one asked alone."""

        active = self._ctx.active_block
        blocks = self._selected_blocks()

        if active is not None and active not in blocks:
            return [active]

        return blocks

    def cmd_duplicate_cells(self):
        """A copy of each cell put next to it, after it in the grid: its
        video as it is, where it is in it, its loops; its bookmarks too,
        where each cell keeps its own. Not the list it plays from, which is
        the cell's own to go through: the copy plays the one video."""

        for block in self._acted_on():
            params = block.video_params

            if params is None:
                continue

            video = params.model_copy(
                deep=True,
                update={"id": uuid4(), "list_id": None, "list_index": None},
            )

            if not self._ctx.bookmarks.is_shared and block.bookmarks:
                self._ctx.bookmarks.set(video.uri, video.id, list(block.bookmarks))

            self._ctx.commands.layout_drop([video], None, block, DropZone.AFTER, False)

    def cmd_close_cells(self):
        """The cells picked out closed, all at once, when it is one of them
        that is asked; another, asked from its own menu, alone, as a file
        manager does with one right clicked outside those picked."""

        active = self._ctx.active_block
        blocks = self._selected_blocks()

        if active is not None and active not in blocks:
            self._close(active)
            return

        if not blocks:
            return

        self.cmd_clear_cell_selection()

        for block in blocks:
            self._close(block)

    def _close(self, block):
        # one shown big in Single Mode goes back in the strip
        if not self._ctx.commands.put_back_in_strip(block):
            block.close()

    def forget_cells_gone(self):
        """The cells closed meanwhile no longer picked out."""

        self._selected = [
            block_id
            for block_id in self._selected
            if self._ctx.video_blocks.by_id(block_id) is not None
        ]

        if (
            self._anchor is not None
            and self._ctx.video_blocks.by_id(self._anchor) is None
        ):
            self._anchor = None

    def _selected_blocks(self) -> list:
        """The cells picked out, in the order the grid has them."""

        in_grid = self._ctx.video_blocks.blocks_for_ids(
            self._ctx.commands.layout_order()
        )

        return [block for block in in_grid if block.id in self._selected]

    # moving them out

    def cmd_move_to_new_window(self):
        """The cells picked out, or else the active one, into a new window,
        and out of this one."""

        blocks = self._selected_blocks()

        if not blocks and self._ctx.active_block is not None:
            blocks = [self._ctx.active_block]

        blocks = [block for block in blocks if block.video_params is not None]

        if not blocks:
            return

        moved = MovedCells(
            cells=[
                MovedCell(cell=block.drag_data, media_list=block.media_list)
                for block in blocks
            ]
        )

        if not self._start_new_window(moved):
            return

        self.cmd_clear_cell_selection()

        for block in blocks:
            block.close()

    def cmd_open_in_new_window(
        self,
        videos: list,
        title: str | None = None,
        lists: dict | None = None,
        favourites_folder: list[str] | None = None,
    ) -> bool:
        """Videos opened in a new window of their own, as cells moved there
        are, this one left as it is; the window named, if given a name, and
        told the favourites folder they are from, if it is given.

        lists are those some of them play along, by the video's id: each
        read again from its source there, as a playlist's are as it opens
        (a search favourite's, with the video it had got to alone on it)."""

        if not videos:
            return False

        lists = lists or {}

        moved = MovedCells(
            cells=[
                MovedCell(
                    cell=VideoBlockMime(id=str(uuid4()), video=video),
                    media_list=lists.get(video.id),
                    is_list_to_read=video.id in lists,
                )
                for video in videos
            ],
            title=title,
            favourites_folder=favourites_folder,
        )

        return self._start_new_window(moved)

    def cmd_open_list_in_new_window(self, video, media_list, title=None) -> bool:
        """A cell playing a list opened in a new window of its own, the list
        taken along; this one left as it is."""

        moved = MovedCells(
            cells=[
                MovedCell(
                    cell=VideoBlockMime(id=str(uuid4()), video=video),
                    media_list=media_list,
                )
            ],
            title=title,
        )

        return self._start_new_window(moved)

    def cmd_open_files_in_new_window(self, files: list) -> bool:
        """Files (a playlist, videos) opened by a new window of their own,
        as they would be on the command line; this one left as it is."""

        if not files:
            return False

        program, args = new_window_files_command(files)

        if QProcess.startDetached(program, args):
            return True

        self._log.error(f"Couldn't start a new window: {program} {args}")
        self.error.emit(translate("Error", "Couldn't open a new window!"))

        return False

    def cmd_open_new_window(self) -> bool:
        """An empty window of its own, as the player started again would be
        were only one allowed to run; this one left as it is."""

        program, args = new_window_files_command([])

        if QProcess.startDetached(program, args):
            return True

        self._log.error(f"Couldn't start a new window: {program} {args}")
        self.error.emit(translate("Error", "Couldn't open a new window!"))

        return False

    def _start_new_window(self, moved: MovedCells) -> bool:
        moved_file = _write_moved_cells(moved)

        program, args = new_window_command(moved_file)

        is_started = QProcess.startDetached(program, args)

        if not is_started:
            self._log.error(f"Couldn't start a new window: {program} {args}")
            moved_file.unlink(missing_ok=True)
            self.error.emit(translate("Error", "Couldn't open a new window!"))

        return is_started

    # taking them in

    def open_moved_cells(self, moved_file: Path):
        """The cells another player moved into this new window, each as it
        was there."""

        try:
            moved = MovedCells.model_validate_json(moved_file.read_bytes())
        except (OSError, ValueError) as e:
            self._log.error(f"Moved cells not read: {e}")
            self.error.emit(translate("Error", "Couldn't open the moved videos!"))
            return
        finally:
            moved_file.unlink(missing_ok=True)

        videos = []

        for moved_cell in moved.cells:
            video = moved_cell.cell.video

            # a file comes over as its path in text, as a link would
            video.uri = as_path(video.uri)

            # its list there before it is, for it to find as it opens
            if moved_cell.media_list is not None:
                video.list_id = self._ctx.lists.add(moved_cell.media_list).id

            videos.append(video)

        self.cells_moved_in.emit(videos)

        for moved_cell in moved.cells:
            video = moved_cell.cell.video

            if self._ctx.video_blocks.by_video_id(video.id) is not None:
                self._ctx.bookmarks.add(video.uri, video.id, moved_cell.cell.bookmarks)

                if moved_cell.is_list_to_read:
                    self._ctx.commands.read_list_now(video.list_id)
            elif moved_cell.media_list is not None:
                # a full grid turned it away, and its list with it
                self._ctx.lists.drop_if_untaken(video.list_id)

        # nothing to be asked about on closing it, until it is saved
        self._ctx.commands.set_playlist_scratch()

        if moved.title:
            self._ctx.commands.set_window_name(moved.title)

        if moved.favourites_folder is not None:
            self._ctx.commands.set_favourites_folder(moved.favourites_folder)


def _write_moved_cells(moved: MovedCells) -> Path:
    """The file they are handed over in, which the new window removes once
    it has read it."""

    handle, name = tempfile.mkstemp(prefix="gridplayer-moved-", suffix=".json")

    with os.fdopen(handle, "w", encoding="utf-8") as f:
        f.write(moved.model_dump_json())

    return Path(name)
