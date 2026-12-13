"""A list of the files whose names have some words in them: "dandy" for
every file with dandy in its name.

Looked for in folders, each of them and the folders under it if asked, or
on the whole computer. Everything (voidtools), where it is running, finds
them at once wherever they are; without it, folders are gone through one
file at a time, and the whole computer cannot be searched at all.

A search list is read again each time the playlist opens, the files made
since among it then: a linked list (see list_refresh). Like reading a
folder, it is meant for off the interface thread.
"""

import logging
from collections.abc import Callable
from pathlib import Path, PureWindowsPath

from gridplayer.models.media_list import ListItem, ListSource
from gridplayer.params.extensions import SUPPORTED_MEDIA_EXT, SUPPORTED_STRM_EXT
from gridplayer.params.static import ListSourceKind
from gridplayer.utils import everything_search
from gridplayer.utils.list_progress import ReadingEnough
from gridplayer.utils.next_file import (
    ScanRules,
    is_clutter_name,
    is_media_file_name,
    natural_key,
    scan_folder,
)

_log = logging.getLogger(__name__)

# the most files Everything is asked for at once: a search for "a" on the
# whole computer would be every file there is
MAX_FOUND = 20000

SEARCHED_EXT = SUPPORTED_MEDIA_EXT | SUPPORTED_STRM_EXT


class NothingToSearchError(ValueError):
    """No words to search for."""


class EverythingNeededError(OSError):
    """The whole computer is searched with Everything, which is not
    running, or not there to be asked."""


def search_words(text: str) -> list[str]:
    """The words a name has to have, each anywhere in it: what was typed,
    split at the spaces."""

    return [word for word in text.replace('"', " ").split() if word]


def name_matches(name: str, words: list[str]) -> bool:
    """Whether a file's name has each of the words in it, the case not
    counting."""

    folded = name.casefold()

    return all(word.casefold() in folded for word in words)


def search_source(
    text: str, folders: list[Path] | tuple[Path, ...], is_recursive: bool = True
) -> ListSource:
    """Where a search list is read from: the words, and the folders they
    are looked for in, none for the whole computer."""

    return ListSource(
        kind=ListSourceKind.SEARCH,
        location=" ".join(search_words(text)),
        folders=tuple(Path(folder) for folder in folders),
        is_recursive=is_recursive,
    )


def read_search(
    source: ListSource,
    rules: ScanRules,
    progress: Callable | None = None,
    everything=everything_search,
) -> tuple[ListItem, ...]:
    """The files the search finds now, in order of their names. Raises
    NothingToSearchError for no words, EverythingNeededError for the
    whole computer without Everything, and FileNotFoundError where none
    of the folders is there.

    progress is told how many are found so far, as a folder's reading is:
    ("files", count).
    """

    words = search_words(str(source.location))

    if not words:
        raise NothingToSearchError("Nothing to search for")

    if not source.folders:
        found = _everywhere(words, rules, everything)
    else:
        found = _in_folders(words, source, rules, progress, everything)

    if progress is not None:
        try:
            progress("files", len(found))
        except ReadingEnough:
            pass

    found.sort(key=lambda path: (natural_key(path.name), natural_key(str(path))))

    return tuple(ListItem(uri=path) for path in found)


def _everywhere(words, rules, everything) -> list[Path]:
    if not everything.is_running():
        raise EverythingNeededError(
            "Searching the whole computer needs Everything to be running"
        )

    return _asked(words, None, True, rules, everything)


def _in_folders(words, source, rules, progress, everything) -> list[Path]:
    folders = [folder for folder in source.folders if _is_folder(folder)]

    if not folders:
        raise FileNotFoundError(
            "Folder not found: {}".format(", ".join(map(str, source.folders)))
        )

    is_asked = everything.is_running()

    found: list[Path] = []
    seen: set[str] = set()

    for folder in folders:
        in_folder = []

        if is_asked:
            try:
                in_folder = _asked(
                    words, folder, source.is_recursive, rules, everything
                )
            except everything_search.EverythingError as e:
                _log.info(f"Everything not asked for {folder}: {e}")

        # nothing found by it: maybe a folder it does not keep the names
        # of, a network drive's, gone through file by file to be sure
        if not in_folder:
            in_folder = _gone_through(
                words, folder, source.is_recursive, rules, progress
            )

        for path in in_folder:
            key = str(path).casefold()

            if key not in seen:
                seen.add(key)
                found.append(path)

    return found


def _is_folder(path: Path) -> bool:
    try:
        return path.is_dir()
    except OSError:
        return False


def _gone_through(words, folder, is_recursive, rules, progress) -> list[Path]:
    scan = scan_folder(
        folder, is_recursive=is_recursive, rules=rules, progress=progress
    )

    return [path for path in scan.files if name_matches(path.name, words)]


def _asked(words, folder, is_recursive, rules, everything) -> list[Path]:
    """What Everything finds, kept to what going through the folders would
    have found: media files, whose names have the words as they are
    spelled, not in a hidden or system folder where those are passed over,
    and in the folder."""

    text = everything_search.search_text(words, SEARCHED_EXT, folder, is_recursive)

    total, found = everything.search(text, MAX_FOUND)

    if total > len(found):
        _log.info(f"Everything found {total}, {len(found)} of them taken")

    within = None if folder is None else PureWindowsPath(str(folder))

    kept = []

    for item in found:
        if item.is_folder or not item.path:
            continue

        path = PureWindowsPath(item.path)

        if not is_media_file_name(path.name) or not name_matches(path.name, words):
            continue

        if within is not None and not _is_within(path, within, is_recursive):
            continue

        if rules.is_skip_hidden and (
            item.is_hidden or any(is_clutter_name(part) for part in path.parts)
        ):
            continue

        kept.append(Path(item.path))

    return kept


def _is_within(path: PureWindowsPath, folder: PureWindowsPath, is_recursive) -> bool:
    if not is_recursive:
        return str(path.parent).casefold() == str(folder).casefold()

    parent = str(folder).casefold().rstrip("\\") + "\\"

    return str(path).casefold().startswith(parent)
