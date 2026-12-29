"""Favourite videos, in folders, as a web browser keeps its favourites (see
gridplayer.models.favourites): made from the active video, kept with the
settings, and opened from the Favourites menu into the grid, a video at a
time or a folder's at once; and playlists imported, each as a folder of
its videos. A folder of playlists looked through as the favourites are
(Open Playlist Folder), each playlist a folder of its videos."""

from datetime import datetime
from pathlib import Path

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QFileDialog

from gridplayer.dialogs.favourites import (
    AddAllFavouritesDialog,
    AddFavouriteDialog,
    ImportPlaylistsDialog,
    ManageFavouritesDialog,
)
from gridplayer.models.favourites import (
    FavouriteFolder,
    FavouriteItem,
    Favourites,
    FavouriteVideo,
    FolderPath,
    FolderVideos,
    added_now,
    folders_within,
    in_sort,
    sorted_deep,
    videos_in,
)
from gridplayer.models.playlist import Playlist
from gridplayer.models.video import OpenedFavourite, Video
from gridplayer.params.static import FavouritesSort
from gridplayer.player.managers.add_videos import favourite_as_video, list_end_action
from gridplayer.player.managers.base import ManagerBase
from gridplayer.player.managers.recent_list import elide_str
from gridplayer.settings import Settings
from gridplayer.utils.next_file import natural_key
from gridplayer.utils.qt import translate
from gridplayer.utils.search_lists import (
    favourite_search_of,
    is_search_list,
    opened_search_list,
    search_choice_of,
)

# a name in the menu longer than this is cut short
MENU_NAME_MAX_LENGTH = 60


class FavouritesManager(ManagerBase):
    error = pyqtSignal(str)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        # the names of the folder this window was opened from, or the last was
        # saved into since, for the next to be offered it: in this window,
        # until it closes; another window, or the player started again,
        # offers the top
        self._last_folder_names: list[str] = []

    @property
    def commands(self):
        return {
            "add_to_favourites": self.cmd_add_to_favourites,
            "add_all_to_favourites": self.cmd_add_all_to_favourites,
            "import_playlists_to_favourites": self.cmd_import_playlists,
            "session_favourites": self.session_favourites,
            "save_session_favourites": self.save_session_favourites,
            "manage_favourites": self.cmd_manage_favourites,
            "open_playlist_folder": self.cmd_open_playlist_folder,
            "menu_generator_favourites": self.menu_generator_favourites,
            "menu_generator_favourites_folder": self.menu_generator_favourites_folder,
            "open_favourite": self.cmd_open_favourite,
            "set_favourites_folder": self.set_favourites_folder,
            "open_favourites_folder": self.cmd_open_favourites_folder,
            "is_favourites_folder_full": self.is_favourites_folder_full,
            "is_any_favourites": self.is_any_favourites,
            "is_any_to_favourite": self.is_any_to_favourite,
        }

    @property
    def favourites(self) -> Favourites:
        """As they are kept now: read again, for those another window has
        made or changed since to be here too. A copy, to be changed and
        saved."""

        return self._kept.model_copy(deep=True)

    @property
    def _kept(self) -> Favourites:
        """As they are kept now, read again; to be looked at, not changed."""

        return Settings().sync_get_shared("favourites")

    def _save(self, favourites: Favourites) -> None:
        Settings().set("favourites", favourites)
        # for other windows to find them at once
        Settings().sync()

    def _last_folder(self, favourites: Favourites) -> FolderPath:
        """The one this window was opened from, or the last was saved into in
        it since, if it is still there; else the top."""

        found = favourites.folder_named(self._last_folder_names)

        return () if found is None else found

    def set_favourites_folder(self, names: list[str]) -> None:
        """The folder of these names down to it offered for the next saved,
        as the one this window was opened from."""

        self._last_folder_names = list(names)

    def _kept_in(
        self, offered: Favourites, asked: Favourites, folder: FolderPath
    ) -> tuple[Favourites, FolderPath]:
        """The favourites as kept now, with the folders made while the viewer
        was asked, and where in them the folder picked is: those another
        window saved meanwhile kept too, not written over by what was read
        before asking. The folder picked remembered, for the next to be
        offered it."""

        favourites = self.favourites
        offered_folders = dict(offered.folders())
        asked_folders = dict(asked.folders())
        # where each folder of the window is in the favourites as kept now
        now: dict[FolderPath, FolderPath] = {}

        def where_now(path: FolderPath) -> FolderPath:
            if path in now:
                return now[path]

            names = asked_folders[path]

            if offered_folders.get(path) == names:
                # one there when asked: by where it was, unless another
                # window has moved it since, then by its names; made again
                # if removed meanwhile
                found = favourites.folder_named(names, near=path)
                if found is None:
                    found = favourites.make_folder(names, added=added_now())
            else:
                # made in the window: in the one it was made in, as it is
                # now, not in another of the same name
                made = asked.items_at(path[:-1])[path[-1]]
                items = favourites.items_at(where_now(path[:-1]))
                items.append(FavouriteFolder(name=made.name, added=made.added))
                found = (*now[path[:-1]], len(items) - 1)

            now[path] = found
            return found

        # those made in the window kept, if not picked, in the order made
        for path in asked_folders:
            if offered_folders.get(path) != asked_folders[path]:
                where_now(path)

        picked = where_now(folder)
        self._last_folder_names = list(asked_folders[folder])

        return favourites, picked

    def is_any_favourites(self) -> bool:
        return bool(self._kept)

    # menus

    def menu_generator_favourites(self):
        return self._menu_of(())

    def menu_generator_favourites_folder(self, folder: FolderPath):
        menu = self._menu_of(folder)
        items = self._items_at(folder)

        if not videos_in(items) and not folders_within(items):
            return menu

        return [
            *menu,
            "---",
            {
                "title": translate("Favourites", "Open All"),
                "icon": "add-files",
                "func": ("open_favourites_folder", folder),
            },
        ]

    def is_favourites_folder_full(self, folder: FolderPath) -> bool:
        return bool(self._items_at(folder))

    def _menu_of(self, folder: FolderPath):
        menu = []

        for index, item in in_sort(self._items_at(folder), self._sort):
            title = elide_str(item.name, MENU_NAME_MAX_LENGTH)

            if isinstance(item, FavouriteFolder):
                path = (*folder, index)
                menu.append(
                    {
                        "title": title,
                        "icon": "favourites-folder",
                        "menu_generator": ("menu_generator_favourites_folder", path),
                        # an empty one is shown, greyed out, rather than left out
                        "enable_if": ("is_favourites_folder_full", path),
                    }
                )
            else:
                menu.append(
                    {
                        "title": title,
                        "icon": "add-files" if item.search is None else "zoom",
                        "func": ("open_favourite", item, folder),
                    }
                )

        return menu

    @property
    def _sort(self) -> FavouritesSort:
        return Settings().get("favourites/sort")

    def _items_at(self, folder: FolderPath):
        try:
            return self._kept.items_at(folder)
        except KeyError:
            return []

    # opening

    def cmd_open_favourite(self, favourite: FavouriteVideo, folder: FolderPath) -> None:
        names = dict(self._kept.folders()).get(folder)

        self.open_favourites(FolderVideos([favourite], folder=names), [])

    def cmd_open_favourites_folder(self, folder: FolderPath) -> None:
        """A folder's own videos opened here, and those of each folder it
        holds, at any depth, each in a new window of its own."""

        # in the order the menu shows them
        items = sorted_deep(self._items_at(folder), self._sort)
        names = dict(self._kept.folders()).get(folder) or []

        self.open_favourites(
            FolderVideos(videos_in(items), names[-1] if names else None, names),
            folders_within(items, names),
        )

    def open_favourites(
        self,
        here: list,
        apart: list[list],
        is_paused: bool = False,
        is_here_left: bool = False,
    ) -> None:
        """Favourites opened, some here, the others each list of them in a
        new window of its own; those whose files are gone said to be. Paused
        where each opens, if asked, whatever new videos start as.

        With none to open here and none open here yet, the first of those
        for a window of their own opens here instead, the window not left
        empty for one more; unless this one is to be left as it is
        (is_here_left: Open in New Window).

        A folder's own videos (FolderVideos) name the window they open in
        after the folder: a new one, or this one, if it had none open; and
        the folder is the one offered there when they are saved again, by this
        one too with some open already, if it has none to offer yet."""

        is_empty_here = not self._ctx.commands.is_videos()

        if not here and apart and is_empty_here and not is_here_left:
            here, apart = apart[0], apart[1:]

        if here:
            self._ctx.commands.add_favourite_videos(here, is_paused=is_paused)

            name = getattr(here, "name", None)
            if is_empty_here and name:
                self._ctx.commands.set_window_name(name)

            folder = getattr(here, "folder", None)
            if folder is not None and (is_empty_here or not self._last_folder_names):
                self.set_favourites_folder(folder)

        missing = []

        for favourites in apart:
            videos, lists = [], {}

            for favourite in favourites:
                if favourite.search is not None and not favourite.path.is_file():
                    # the video it had got to gone: the search run again,
                    # from the start, in a window of its own
                    self._ctx.commands.run_search(
                        search_choice_of(favourite.search, True), favourite.search.id
                    )
                    continue

                if not favourite.path.is_file():
                    missing.append(str(favourite.path))
                    continue

                video = favourite_as_video(favourite, is_paused)
                if video is None:
                    continue

                if favourite.search is not None:
                    media_list = opened_search_list(favourite)
                    video.list_id = media_list.id
                    video.list_index = 0
                    video.end_action = list_end_action()
                    lists[video.id] = media_list

                videos.append(video)

            if videos:
                # a search favourite's list taken along, to be searched again
                more = {"lists": lists} if lists else {}
                folder = getattr(favourites, "folder", None)
                if folder is not None:
                    more["favourites_folder"] = folder
                self._ctx.commands.open_in_new_window(
                    videos, title=getattr(favourites, "name", None), **more
                )

        if missing:
            self.error.emit(
                "{}\n\n{}".format(
                    translate("Error", "File not found!"), "\n".join(missing)
                )
            )

    # making and keeping them

    def is_any_to_favourite(self) -> bool:
        """A file to make a favourite: among the cells picked out, if any
        are, else the active one."""

        selected = self._ctx.commands.selected_cells()

        if selected:
            return any(block.is_local_file for block in selected)

        block = self._ctx.active_block

        return block is not None and block.is_local_file

    def cmd_add_to_favourites(self) -> None:
        """The active video made a favourite; or the cells picked out
        (Ctrl+Click), if any are, all at once into a folder, as Add All."""

        selected = self._ctx.commands.selected_cells()

        if selected:
            self._add_many(selected, is_selected=True)
            return

        block = self._ctx.active_block

        if block is None or not block.is_local_file:
            return

        params = block.video_params
        favourites = self.favourites
        media_list = block.media_list

        # a cell playing a search: the search made a favourite, kept at the
        # video it has got to
        search = favourite_search_of(media_list) if is_search_list(media_list) else None

        # a favourite already: offered as it is, to be replaced
        if search is not None:
            kept = favourites.find_search(search.id)
            folder, name = self._last_folder(favourites), media_list.name
        else:
            folder, name = self._last_folder(favourites), _name_of(block)
            # kept in several, the one this window was opened from
            kept = favourites.find_video(params.uri, first_in=folder, name=name)
        if kept is not None:
            folder, name = kept[0], kept[1].name

        added = AddFavouriteDialog.ask(
            parent=self.parent(),
            favourites=favourites,
            name=name,
            loops=len(params.loops),
            loop_start=params.loop_start,
            position=params.current_position,
            folder=folder,
            kept_names=(
                frozenset()
                if search is not None
                else frozenset(favourites.names_of(params.uri))
            ),
        )

        if added is None:
            return

        asked, folder, name = added
        favourites, folder = self._kept_in(favourites, asked, folder)

        favourite = self._favourite_of_cell(block, name)
        favourites.put_video(folder, favourite)

        self._save(favourites)
        _saved_as([block], [favourite])
        self._name_window_if_all(favourites, folder, [block])

    def _favourite_of_cell(self, block, name=None, added=None) -> FavouriteVideo:
        """A cell as a favourite: the video it plays; or, playing a search,
        the search, under its words unless named, at the video it has got
        to, its list kept by it from then on, as it plays along."""

        media_list = block.media_list

        if not is_search_list(media_list):
            return _favourite_of(block, name, added=added)

        search = favourite_search_of(media_list)

        if media_list.favourite_id != search.id:
            self._ctx.lists.put(
                media_list.model_copy(update={"favourite_id": search.id})
            )

        return _favourite_of(block, name or media_list.name, added=added).model_copy(
            update={"search": search}
        )

    # search favourites kept at the video they have got to

    def keep_search_places(self, blocks=None) -> None:
        """The favourites of the searches cells play along kept at the video
        each has got to, where in it, its loops: as the cells close, or the
        window does (all of them). One taken out of the favourites
        meanwhile stays out."""

        if blocks is None:
            blocks = list(self._ctx.video_blocks)

        playing = []

        for block in blocks:
            media_list = block.media_list
            if (
                block.video_params is None
                or media_list is None
                or media_list.favourite_id is None
                or not block.is_local_file
            ):
                continue
            playing.append((block, media_list.favourite_id))

        if not playing:
            return

        favourites = self.favourites
        is_changed = False

        for block, favourite_id in playing:
            kept = favourites.find_search(favourite_id)
            if kept is None:
                continue

            _, old = kept
            new = _favourite_of(block, old.name, added=old.added).model_copy(
                update={"search": old.search}
            )

            if new != old:
                is_changed = favourites.replace_search(new) or is_changed

        if is_changed:
            self._save(favourites)

    def cmd_add_all_to_favourites(self) -> None:
        """Every video open that is a file, in the grid's order, made a
        favourite under its own name in the folder picked; one already a
        favourite replaced, as when it is made one on its own."""

        blocks = self._ctx.video_blocks.blocks_for_ids(
            self._ctx.commands.layout_order()
        )

        self._add_many(blocks)

    def _add_many(self, blocks: list, is_selected: bool = False) -> None:
        files = [block for block in blocks if block.is_local_file]

        if not files:
            return

        offered = self.favourites

        added = AddAllFavouritesDialog.ask(
            parent=self.parent(),
            favourites=offered,
            count=len(files),
            left_out=len(blocks) - len(files),
            is_selected=is_selected,
            folder=self._last_folder(offered),
        )

        if added is None:
            return

        favourites, folder = self._kept_in(offered, *added)

        # added at once: the same time each, kept in the grid's order when
        # sorted by it
        now = added_now()
        made = _numbered([self._favourite_of_cell(block, added=now) for block in files])
        favourites.put_videos(folder, made)

        self._save(favourites)
        _saved_as(files, made)
        self._name_window_if_all(favourites, folder, files)

    def _name_window_if_all(self, favourites, folder, saved: list) -> None:
        """The window named after the folder its videos were saved in, as
        if opened from it: when all of them were, the files of it, and the
        folder is not the top."""

        names = dict(favourites.folders()).get(folder)
        if not names:
            return

        in_window = self._ctx.video_blocks.blocks_for_ids(
            self._ctx.commands.layout_order()
        )
        files = {id(block) for block in in_window if block.is_local_file}

        if files and files <= {id(block) for block in saved}:
            self._ctx.commands.set_window_name(names[-1])

    def cmd_import_playlists(self) -> None:
        """Playlists made favourites, each a folder of its videos named after
        it, in a folder of the viewer's picking: one alone under a name the
        viewer may change, several under their own. A folder of the name
        already there is filled again, each of its videos replaced as a
        favourite of the same name is."""

        paths = self._ask_playlists()

        if not paths:
            return

        offered = self.favourites

        asked = ImportPlaylistsDialog.ask(
            parent=self.parent(),
            favourites=offered,
            names=[path.stem for path in paths],
            folder=self._last_folder(offered),
        )

        if asked is None:
            return

        made, into, names = asked
        favourites, into = self._kept_in(offered, made, into)
        problems = []
        imported = []
        # all added at the same time, kept in their order when sorted by it
        now = added_now()

        for path, name in zip(paths, names):
            try:
                playlist = Playlist.read(path)
            except (OSError, ValueError) as e:
                self._log.error(f"Playlist not imported: {path}: {e}")
                problems.append(
                    translate("Favourites", "Couldn't read {NAME}").format(
                        NAME=path.name
                    )
                )
                continue

            # streams and links, which favourites are not made of
            videos = [v for v in playlist.videos or [] if isinstance(v.uri, Path)]

            if not videos:
                problems.append(
                    translate("Favourites", "No video files in {NAME}").format(
                        NAME=path.name
                    )
                )
                continue

            # a playlist saved without where its videos were (the default)
            # says 0 for each: none, for each to open as a new one would
            made = [
                _favourite_of_video(video, added=now).model_copy(
                    update={"position": video.current_position or None}
                )
                for video in videos
            ]

            # each playlist's folder with all its videos, those in others too
            favourites.put_videos(
                _sub_folder(favourites, into, name, added=now),
                _numbered(made),
                is_folder_only=True,
            )
            imported.append(path)

        self._save(favourites)

        if problems:
            self.error.emit("\n".join(problems))

        if imported and Settings().get("favourites/open_after_import"):
            self._open_imported(imported)

    def _open_imported(self, paths: list[Path]) -> None:
        """The playlists imported opened as they are, as Open Playlist opens
        one: the first here, each other in a new window of its own."""

        first, *others = paths

        for path in others:
            self._ctx.commands.open_files_in_new_window([path])

        self._ctx.commands.load_playlist_file(first)

    def _ask_playlists(self) -> list[Path]:
        files, _ = QFileDialog.getOpenFileNames(
            self.parent(),
            translate("Favourites", "Import Playlists"),
            "",
            "{} (*.gpls)".format(
                translate(
                    "Dialog - Open Playlist", "GridPlayer Playlists", "File format"
                )
            ),
        )

        return [Path(file) for file in files]

    def session_favourites(self) -> list[FavouriteVideo]:
        """The videos open here that are files, each as it is now, as a
        favourite, in the grid's order."""

        blocks = self._ctx.video_blocks.blocks_for_ids(
            self._ctx.commands.layout_order()
        )

        now = added_now()

        return [
            self._favourite_of_cell(block, added=now)
            for block in blocks
            if block.is_local_file
        ]

    def save_session_favourites(self, name: str, windows: list[list]) -> None:
        """A session saved: a folder of the name at the top, holding each
        window's videos in a folder of its own numbered from 1."""

        favourites = self.favourites

        # all of it saved at the same time, the windows and their videos kept
        # in their order when sorted by it
        now = added_now()

        session = _sub_folder(favourites, (), name, added=now)

        for number, videos in enumerate(windows, start=1):
            favourites.put_videos(
                _sub_folder(favourites, session, str(number), added=now),
                _numbered([v.model_copy(update={"added": now}) for v in videos]),
                is_folder_only=True,
            )

        self._save(favourites)

    def cmd_manage_favourites(self) -> None:
        edited = ManageFavouritesDialog.edit(
            parent=self.parent(),
            favourites=self.favourites,
            # opened from it paused, to be looked through before playing
            on_open=lambda here, apart: self.open_favourites(
                here, apart, is_paused=True
            ),
            on_open_apart=self._open_favourites_apart,
        )

        if edited is not None:
            self._save(edited)

    def _open_favourites_apart(self, windows: list[list]) -> None:
        """Each list opened paused in a new window of its own, this one
        left as it is (Open in New Window)."""

        self.open_favourites([], windows, is_paused=True, is_here_left=True)

    def cmd_open_playlist_folder(self) -> None:
        """A folder of playlists picked and shown as Manage Favourites shows
        the favourites, each playlist a folder of its videos named after
        it, a folder within it a folder of its own; looked through and
        opened from, nothing in it changed. The folder picked offered again
        the next time."""

        picked = QFileDialog.getExistingDirectory(
            self.parent(),
            translate("Favourites", "Open Playlist Folder"),
            Settings().get("favourites/playlist_folder"),
        )

        if not picked:
            return

        folder = Path(picked)
        Settings().set("favourites/playlist_folder", str(folder))

        problems = []
        shelf = Favourites(self._playlists_in(folder, problems))

        if problems:
            self.error.emit("\n".join(problems))

        if not shelf:
            if not problems:
                self.error.emit(
                    translate("Favourites", "No playlists in {FOLDER}").format(
                        FOLDER=str(folder)
                    )
                )
            return

        ManageFavouritesDialog.browse(
            parent=self.parent(),
            favourites=shelf,
            title=folder.name or str(folder),
            # opened from it paused, as from Manage Favourites
            on_open=lambda here, apart: self.open_favourites(
                _not_favourites(here),
                [_not_favourites(videos) for videos in apart],
                is_paused=True,
            ),
            on_open_apart=lambda windows: self._open_favourites_apart(
                [_not_favourites(videos) for videos in windows]
            ),
        )

    def _playlists_in(self, folder: Path, problems: list[str]) -> list[FavouriteItem]:
        """Each playlist in the folder as a folder of its videos, named after
        it, dated by when it was last saved; each folder within it holding
        playlists, at any depth, as a folder of them; in the order a file
        manager lists them. Those that can't be read said in problems."""

        try:
            paths = sorted(folder.iterdir(), key=lambda p: natural_key(p.name))
        except OSError as e:
            self._log.error(f"Playlist folder not read: {folder}: {e}")
            problems.append(
                translate("Favourites", "Couldn't read {NAME}").format(NAME=folder.name)
            )
            return []

        items = []

        for path in paths:
            if path.name.startswith("."):
                continue

            if path.is_dir():
                within = self._playlists_in(path, problems)
                if within:
                    items.append(
                        FavouriteFolder(
                            name=path.name, items=within, added=_modified(path)
                        )
                    )
            elif path.suffix.lower() == ".gpls":
                playlist = self._playlist_folder(path, problems)
                if playlist is not None:
                    items.append(playlist)

        return items

    def _playlist_folder(
        self, path: Path, problems: list[str]
    ) -> FavouriteFolder | None:
        try:
            playlist = Playlist.read(path)
        except (OSError, ValueError) as e:
            self._log.error(f"Playlist not read: {path}: {e}")
            problems.append(
                translate("Favourites", "Couldn't read {NAME}").format(NAME=path.name)
            )
            return None

        saved = _modified(path)

        # streams and links, which favourites are not made of, left out; a
        # video opens where the playlist had it, if it kept where (as an
        # imported one does)
        videos = [
            _favourite_of_video(video, added=saved).model_copy(
                update={"position": video.current_position or None}
            )
            for video in playlist.videos or []
            if isinstance(video.uri, Path)
        ]

        return FavouriteFolder(name=path.stem, items=_numbered(videos), added=saved)


def _not_favourites(videos: list) -> FolderVideos:
    """Those of a playlist, as opened from its folder: named after it, but
    from no folder of the favourites, which may have one of the same name."""

    return FolderVideos(videos, getattr(videos, "name", None))


def _modified(path: Path) -> datetime | None:
    """When a file or folder was last changed, by the viewer's clock."""

    try:
        return datetime.fromtimestamp(path.stat().st_mtime).astimezone()
    except OSError:
        return None


def _name_of(block) -> str:
    """The name a cell's video is a favourite under, unless given another:
    that of the favourite it was opened from, unless the viewer has renamed
    it in the cell; else the one the cell shows, else the file's."""

    params = block.video_params
    opened = params.favourite

    if opened is not None and opened.path == params.uri and not params.title:
        return opened.name

    return block.title or Path(params.uri).stem


def _saved_as(blocks: list, made: list[FavouriteVideo]) -> None:
    """Each cell's video the favourite it was saved as from now on, to be
    saved over that one."""

    for block, favourite in zip(blocks, made):
        if favourite.search is None:
            block.video_params.favourite = OpenedFavourite(
                favourite.name, favourite.path
            )


def _numbered(made: list[FavouriteVideo]) -> list[FavouriteVideo]:
    """Copies of one file, at different places in it, each kept under a name
    of its own: "A", "A (2)", "A (3)", in the order given; the same names
    again the next time, to be replaced as any are. One with a name no other
    copy has, as those opened from the favourites have, keeps it."""

    given = {(video.path, video.name) for video in made}
    taken = set()
    numbered = []

    for video in made:
        name = video.name
        number = 1

        while (video.path, name) in taken or (
            number > 1 and (video.path, name) in given
        ):
            number += 1
            name = f"{video.name} ({number})"

        if number > 1:
            video = video.model_copy(update={"name": name})

        taken.add((video.path, name))
        numbered.append(video)

    return numbered


def _sub_folder(
    favourites: Favourites, parent: FolderPath, name: str, added=None
) -> FolderPath:
    """The folder of the name in the one given, made at the end of it if
    there is none."""

    items = favourites.items_at(parent)

    for index, item in enumerate(items):
        if isinstance(item, FavouriteFolder) and item.name == name:
            return (*parent, index)

    items.append(FavouriteFolder(name=name, added=added or added_now()))

    return (*parent, len(items) - 1)


def _favourite_of(block, name: str | None = None, added=None) -> FavouriteVideo:
    """The video a cell plays, as a favourite: its file, its loops, where
    it is in it, under the name given, else the one the cell shows, else
    the file's."""

    return _favourite_of_video(block.video_params, name or _name_of(block), added=added)


def _favourite_of_video(
    params: Video, name: str | None = None, added=None
) -> FavouriteVideo:
    """A video as a playlist keeps it, as a favourite, under the name given,
    else its title, else its file's name."""

    return FavouriteVideo(
        name=name or params.title or Path(params.uri).name,
        path=params.uri,
        loops=list(params.loops),
        loop_start=params.loop_start,
        earlier_loop_starts=list(params.earlier_loop_starts),
        position=params.current_position,
        loop_index=params.loop_index,
        is_outside_loops=params.is_outside_loops,
        added=added or added_now(),
    )
