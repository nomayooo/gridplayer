"""The viewer's favourite videos, in folders of their own making, as a web
browser keeps its favourites: kept with the player's settings, not with a
playlist, and each opened into the grid as a video of its own.

A favourite is a file on disk, with a name of the viewer's, the A-B loops it
had when it was made a favourite, a loop begun and not finished among them,
and where in it it was, which it is opened with and at again; and, a
favourite or a folder, when it was added, for Manage Favourites to sort by.
"""

from collections.abc import Callable
from datetime import datetime
from math import inf
from pathlib import Path
from typing import Annotated, Literal, TypeVar
from uuid import UUID, uuid4

from pydantic import BaseModel, Field, RootModel

from gridplayer.params.static import FavouritesSort
from gridplayer.utils.next_file import natural_key

# an A-B loop as a video keeps it (models.video.LoopSpan, not imported: the
# settings are made of these, and the video model is made of the settings)
LoopSpan = tuple[int, int | None]

# where a folder is: the index of each folder down to it, () for the top
FolderPath = tuple[int, ...]


class FavouriteSearch(BaseModel):
    """A search a favourite plays along (Search Files): the words a file's
    name has to have, the folders looked in, none for the whole computer,
    and the order the files play in; its video the one it had got to."""

    # kept by this, not by its video, which changes as it plays along
    id: UUID = Field(default_factory=uuid4)
    words: str
    folders: list[Path] = Field(default_factory=list)
    is_recursive: bool = True
    # "name", "newest" or "oldest" (dialogs.search_files)
    order: str = "name"


class FavouriteVideo(BaseModel):
    kind: Literal["video"] = "video"
    name: str
    path: Path
    loops: list[LoopSpan] = Field(default_factory=list)
    # where a loop begun and not yet finished starts (models.video's
    # loop_start), None for none
    loop_start: int | None = None
    # those begun before it and not finished either (models.video's own)
    earlier_loop_starts: list[int] = Field(default_factory=list)
    # where in it it was when made a favourite, opened there again: in ms,
    # None for one made before favourites kept it, opened as it opens
    position: int | None = None
    # which loop played, and whether it played outside them, from a seek
    # there (models.video's own)
    loop_index: int = 0
    is_outside_loops: bool = False
    # when it was added, kept when it is saved again over itself; None for
    # one added before favourites kept it
    added: datetime | None = None
    # the search it plays along, opened again and searched again, at the
    # video it had got to; None for a video alone
    search: FavouriteSearch | None = None


class FavouriteFolder(BaseModel):
    kind: Literal["folder"] = "folder"
    name: str
    items: list["FavouriteItem"] = Field(default_factory=list)
    added: datetime | None = None


FavouriteItem = Annotated[FavouriteVideo | FavouriteFolder, Field(discriminator="kind")]

FavouriteFolder.model_rebuild()


def is_search(item) -> bool:
    return isinstance(item, FavouriteVideo) and item.search is not None


def is_video_alone(item) -> bool:
    return isinstance(item, FavouriteVideo) and item.search is None


def added_now() -> datetime:
    """The time a favourite or folder is added at, as the viewer's clock
    says it."""

    return datetime.now().astimezone()


class Favourites(RootModel[list[FavouriteItem]]):
    """The favourites at the top, folders and videos, each folder holding
    more of either."""

    root: list[FavouriteItem] = Field(default_factory=list)

    def __bool__(self) -> bool:
        return bool(self.root)

    def items_at(self, folder: FolderPath) -> list[FavouriteItem]:
        """What a folder holds, the top for (); KeyError for no folder
        there."""

        items = self.root

        for index in folder:
            try:
                item = items[index]
            except IndexError:
                raise KeyError(folder) from None

            if not isinstance(item, FavouriteFolder):
                raise KeyError(folder)

            items = item.items

        return items

    def add(self, folder: FolderPath, item: FavouriteItem) -> None:
        """At the end of a folder, as a browser adds a favourite."""

        self.items_at(folder).append(item)

    def find_video(
        self, path: Path, first_in: FolderPath = (), name: str | None = None
    ) -> tuple[FolderPath, FavouriteVideo] | None:
        """The favourite of a file and the folder it is in, None for none. Of
        several, the one of the name, if one is; and the one in the folder
        looked in first."""

        found = [
            (folder, item)
            for folder in (first_in, *(folder for folder, _ in self.folders()))
            for item in self.items_at(folder)
            if is_video_alone(item) and item.path == path
        ]
        named = [kept for kept in found if kept[1].name == name]

        return next(iter(named or found), None)

    def find_search(self, search_id: UUID) -> tuple[FolderPath, FavouriteVideo] | None:
        """The favourite of a search and the folder it is in, None for none."""

        for folder, _ in self.folders():
            for item in self.items_at(folder):
                if is_search(item) and item.search.id == search_id:
                    return folder, item

        return None

    def replace_search(self, video: FavouriteVideo) -> bool:
        """A search's favourite put where it is, as it has got further; False
        for none of it there any longer."""

        for folder, _ in self.folders():
            items = self.items_at(folder)
            for index, item in enumerate(items):
                if is_search(item) and item.search.id == video.search.id:
                    items[index] = video
                    return True

        return False

    def names_of(self, path: Path) -> set[str]:
        """The names a file is a favourite under, in any folder."""

        return {
            item.name
            for folder, _ in self.folders()
            for item in self.items_at(folder)
            if is_video_alone(item) and item.path == path
        }

    def put_video(self, folder: FolderPath, video: FavouriteVideo) -> None:
        """A favourite of a file put in a folder, in place of the one of the
        file under the same name: where that one was when it was in the
        folder, else at the end of it, the old one gone. A file is a
        favourite once under each name, so that copies of it, at different
        places in it, are kept apart by theirs."""

        self.put_videos(folder, [video])

    def put_videos(
        self,
        folder: FolderPath,
        videos: list[FavouriteVideo],
        is_folder_only: bool = False,
    ) -> None:
        """Several put in a folder, one after another, as put_video puts one;
        or, folder only, each in place of one of the same name in that
        folder alone, the others elsewhere left, as a playlist imported has
        its videos all in its folder, whichever others have them too.

        The folder's own list is taken once, before any is taken out of it
        or before it: a folder is known by where it is, which that changes,
        so that one taken out above it would leave the next looking for it
        in the wrong place."""

        target = self.items_at(folder)

        for video in videos:
            self._put_into(target, video, is_folder_only)

    def _put_into(
        self, target: list, video: FavouriteVideo, is_folder_only: bool = False
    ) -> None:
        lists = (
            [target]
            if is_folder_only
            else [self.items_at(path) for path, _ in self.folders()]
        )

        def is_same(item) -> bool:
            if video.search is not None:
                return is_search(item) and item.search.id == video.search.id

            return is_video_alone(item) and (item.path, item.name) == (
                video.path,
                video.name,
            )

        # it keeps when the one it takes the place of was added
        added = next(
            (
                item.added
                for items in lists
                for item in items
                if is_same(item) and item.added is not None
            ),
            None,
        )
        if added is not None:
            video = video.model_copy(update={"added": added})

        is_replaced = False

        for items in lists:
            for index in reversed(range(len(items))):
                if not is_same(items[index]):
                    continue

                if items is target and not is_replaced:
                    items[index] = video
                    is_replaced = True
                else:
                    del items[index]

        if not is_replaced:
            target.append(video)

    def folders(self) -> list[tuple[FolderPath, list[str]]]:
        """Every folder, the top first, each by where it is and the names
        down to it, in the order they are shown."""

        found = [((), [])]

        def walk(items, path, names):
            for index, item in enumerate(items):
                if isinstance(item, FavouriteFolder):
                    folder_path = (*path, index)
                    folder_names = [*names, item.name]
                    found.append((folder_path, folder_names))
                    walk(item.items, folder_path, folder_names)

        walk(self.root, (), [])

        return found

    def folder_named(
        self, names: list[str], near: FolderPath | None = None
    ) -> FolderPath | None:
        """The folder of these names down to it, None for none: the one
        where given, if it is still where it was, else the first of them."""

        folders = self.folders()

        if near is not None and (near, list(names)) in folders:
            return near

        return next((path for path, kept in folders if kept == list(names)), None)

    def make_folder(self, names: list[str], added: datetime | None) -> FolderPath:
        """The folder of these names down to it, those not there made at the
        end of the one above them."""

        path: FolderPath = ()

        for name in names:
            items = self.items_at(path)
            index = next(
                (
                    index
                    for index, item in enumerate(items)
                    if isinstance(item, FavouriteFolder) and item.name == name
                ),
                None,
            )

            if index is None:
                items.append(FavouriteFolder(name=name, added=added))
                index = len(items) - 1

            path = (*path, index)

        return path


class FolderNames(RootModel[list[str]]):
    """A folder by the names down to it, as it is remembered: still found
    when those before it are moved or removed. Empty for the top."""

    root: list[str] = Field(default_factory=list)


def videos_in(items: list[FavouriteItem]) -> list[FavouriteVideo]:
    """The videos a folder holds itself, not those of its folders."""

    return [item for item in items if isinstance(item, FavouriteVideo)]


class FolderVideos(list):
    """A folder's own videos, a list as any other, with the folder's name,
    for the window they open in to go by; and the names down to the folder of
    the favourites they are from, empty for the top, for it to be offered
    when they are saved again. None for not known, or for none of it."""

    def __init__(
        self, videos=(), name: str | None = None, folder: list[str] | None = None
    ):
        super().__init__(videos)
        self.name = name
        self.folder = folder


def folders_within(
    items: list[FavouriteItem], names: list[str] | None = None
) -> list[FolderVideos]:
    """The videos of each folder a folder holds, at any depth, in the order
    shown, each folder's own apart, named after it: those with none left
    out. names are those down to the folder they are in, if it is one of the
    favourites."""

    found = []

    for item in items:
        if not isinstance(item, FavouriteFolder):
            continue

        folder = None if names is None else [*names, item.name]

        own = videos_in(item.items)
        if own:
            found.append(FolderVideos(own, item.name, folder))

        found.extend(folders_within(item.items, folder))

    return found


T = TypeVar("T")


def sorted_by(
    entries: list[T],
    sort: FavouritesSort,
    name_of: Callable[[T], str],
    added_of: Callable[[T], datetime | None],
) -> list[T]:
    """A folder's, given in their own order, sorted so, folders and videos
    together: by name as a person would, or by when added, one added before
    favourites kept it as the oldest and those added at the same time in
    their own order, which a reversed sort keeps too."""

    entries = list(entries)

    if sort in {FavouritesSort.NAME, FavouritesSort.NAME_DESC}:
        entries.sort(
            key=lambda entry: natural_key(name_of(entry).strip()),
            reverse=sort == FavouritesSort.NAME_DESC,
        )
    elif sort in {FavouritesSort.ADDED, FavouritesSort.ADDED_DESC}:
        entries.sort(
            key=lambda entry: _added_key(added_of(entry)),
            reverse=sort == FavouritesSort.ADDED_DESC,
        )

    return entries


def _added_key(added: datetime | None) -> float:
    return -inf if added is None else added.timestamp()


def in_sort(
    items: list[FavouriteItem], sort: FavouritesSort
) -> list[tuple[int, FavouriteItem]]:
    """A folder's items as shown, each with where it is kept."""

    return sorted_by(
        list(enumerate(items)),
        sort,
        name_of=lambda entry: entry[1].name,
        added_of=lambda entry: latest_added(entry[1]),
    )


def latest_added(item: FavouriteItem) -> datetime | None:
    """When a favourite was added; for a folder, the latest of when it was
    and when anything within it was, at any depth, for one a video was just
    added to to go up with the videos just added. None for none known."""

    if isinstance(item, FavouriteVideo):
        return item.added

    return newest([item.added, *(latest_added(i) for i in item.items)])


def newest(dates) -> datetime | None:
    known = [date for date in dates if date is not None]
    return max(known) if known else None


def sorted_deep(items: list[FavouriteItem], sort: FavouritesSort) -> list:
    """A folder's items as shown, and those of each folder within too."""

    return [
        item.model_copy(update={"items": sorted_deep(item.items, sort)})
        if isinstance(item, FavouriteFolder)
        else item
        for _, item in in_sort(items, sort)
    ]
