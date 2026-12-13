"""Search Files: a list of the files whose names have some words in them,
found in folders or, with Everything, on the whole computer, played in a
cell, in a new window of its own or in this one. The list is a linked one:
searched again each time the playlist opens."""

from pathlib import Path

from pydantic import ValidationError
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QApplication

from gridplayer.dialogs.search_files import (
    ORDER_NEWEST,
    ORDER_OLDEST,
    SearchChoice,
    SearchFilesDialog,
)
from gridplayer.models.media_list import MediaList
from gridplayer.models.video import Video
from gridplayer.params.static import ListSort
from gridplayer.player.managers.add_videos import list_end_action
from gridplayer.player.managers.base import ManagerBase
from gridplayer.settings import Settings
from gridplayer.utils import everything_search
from gridplayer.utils.file_search import (
    EverythingNeededError,
    read_search,
    search_source,
)
from gridplayer.utils.folder_navigator import scan_rules
from gridplayer.utils.list_order import in_order
from gridplayer.utils.off_thread import OffThread
from gridplayer.utils.qt import translate


def last_search() -> SearchChoice:
    settings = Settings()

    return SearchChoice(
        words=settings.get("search/words"),
        folders=tuple(
            Path(line) for line in settings.get("search/folders").splitlines() if line
        ),
        is_recursive=settings.get("search/recursive"),
        order=settings.get("search/order"),
        is_new_window=settings.get("search/new_window"),
    )


def keep_search(choice: SearchChoice) -> None:
    settings = Settings()

    settings.set("search/words", choice.words)
    # the whole computer searched leaves the folders as they were
    if choice.folders:
        settings.set("search/folders", "\n".join(map(str, choice.folders)))
    settings.set("search/recursive", choice.is_recursive)
    settings.set("search/order", choice.order)
    settings.set("search/new_window", choice.is_new_window)


def search_list(choice: SearchChoice, items) -> MediaList:
    """The list of what was found, in the order asked for: by name, or by
    when each was last changed; kept in that order as it is read again."""

    source = search_source(choice.words, choice.folders, choice.is_recursive)

    media_list = MediaList.read_from(choice.words, items, source)

    if choice.order in (ORDER_NEWEST, ORDER_OLDEST):
        media_list = media_list.model_copy(
            update={
                "sort": ListSort.MODIFIED,
                "is_reversed": choice.order == ORDER_OLDEST,
            }
        )
    else:
        media_list = media_list.model_copy(update={"sort": ListSort.NAME})

    return in_order(media_list)


class FileSearchManager(ManagerBase):
    error = pyqtSignal(str)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)

        self._off_thread = OffThread(self)
        self._off_thread.done.connect(self._found)

        # what is being searched for, None while nothing is
        self._searching: SearchChoice | None = None

    @property
    def commands(self):
        return {
            "search_files": self.cmd_search_files,
            "is_searching_files": lambda: self._searching is not None,
        }

    def cmd_search_files(self):
        if self._searching is not None:
            return

        choice = SearchFilesDialog.ask(
            last_search(), everything_search.is_running(), self.parent()
        )

        if choice is None:
            return

        keep_search(choice)

        self.search(choice)

    def search(self, choice: SearchChoice):
        self._searching = choice
        QApplication.setOverrideCursor(Qt.CursorShape.BusyCursor)

        source = search_source(choice.words, choice.folders, choice.is_recursive)

        self._off_thread.run("search", read_search, source, scan_rules())

    def _found(self, _what, items, error):
        QApplication.restoreOverrideCursor()

        choice, self._searching = self._searching, None

        if choice is None:
            return

        if error is not None:
            self.error.emit(_error_txt(error))
            return

        if not items:
            self.error.emit(
                translate("Search Files", "No media files found for {WORDS}").format(
                    WORDS=choice.words
                )
            )
            return

        media_list = search_list(choice, items)

        try:
            video = Video(
                uri=media_list.items[0].uri,
                list_id=media_list.id,
                list_index=0,
                end_action=list_end_action(),
            )
        except ValidationError:
            self.error.emit(translate("Error", "No supported files or URLs!"))
            return

        if choice.is_new_window:
            self._ctx.commands.open_list_in_new_window(video, media_list, choice.words)
            return

        media_list = self._ctx.lists.add(media_list)
        video.list_id = media_list.id

        self._ctx.commands.add_videos_to_layout([video])


def _error_txt(error: Exception) -> str:
    if isinstance(error, EverythingNeededError):
        return translate(
            "Search Files",
            "Everything (voidtools) is not running. Start it to search the"
            " whole computer.",
        )

    if isinstance(error, FileNotFoundError):
        return translate("Search Files", "None of the folders was found")

    if isinstance(error, everything_search.EverythingError):
        return translate("Search Files", "Everything couldn't search: {ERROR}").format(
            ERROR=str(error)
        )

    return translate("Search Files", "Couldn't search: {ERROR}").format(
        ERROR=str(error)
    )
