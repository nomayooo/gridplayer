"""Search lists: the files whose names have some words in them, found in
folders, or on the whole computer by Everything; and asking Everything."""

import os
import struct
from pathlib import Path, PureWindowsPath

import pytest

from gridplayer.models.media_list import ListItem, ListSource, MediaList
from gridplayer.params.static import ListSort, ListSourceKind
from gridplayer.utils import everything_search as es
from gridplayer.utils.everything_search import Found
from gridplayer.utils.file_search import (
    EverythingNeededError,
    NothingToSearchError,
    name_matches,
    read_search,
    search_source,
    search_words,
)
from gridplayer.utils.list_order import in_order, sorted_items
from gridplayer.utils.media_import import read_source
from gridplayer.utils.next_file import ScanRules

RULES = ScanRules()


def _touch(root: Path, *names: str) -> list[Path]:
    paths = []
    for name in names:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"")
        paths.append(path)
    return paths


class _NoEverything:
    @staticmethod
    def is_running():
        return False

    @staticmethod
    def search(text, max_results):
        raise AssertionError("not to be asked")


class _FakeEverything:
    """Everything as asked: what it was asked, and what it answers."""

    def __init__(self, found=(), error=None):
        self.found = list(found)
        self.error = error
        self.asked = []

    def is_running(self):
        return True

    def search(self, text, max_results):
        self.asked.append(text)
        if self.error is not None:
            raise self.error
        return len(self.found), list(self.found)


# the words


def test_words_are_split_at_spaces_and_quotes_dropped():
    assert search_words('  dandy "big  fish" ') == ["dandy", "big", "fish"]


def test_a_name_has_every_word_the_case_not_counting():
    assert name_matches("Mr DANDY on a Bike.mp4", ["dandy", "bike"])
    assert not name_matches("Mr Dandy.mp4", ["dandy", "bike"])


def test_no_words_nothing_to_search(tmp_path):
    with pytest.raises(NothingToSearchError):
        read_search(search_source("  ", [tmp_path]), RULES, everything=_NoEverything)


# in folders, gone through


def test_a_folder_gone_through_finds_the_named_media(tmp_path):
    _touch(
        tmp_path,
        "dandy 2.mp4",
        "Dandy 10.mkv",
        "dandy.txt",
        "other.mp4",
        "sub/dandy sub.mp4",
    )

    source = search_source("dandy", [tmp_path], is_recursive=False)
    items = read_search(source, RULES, everything=_NoEverything)

    assert [item.uri.name for item in items] == ["dandy 2.mp4", "Dandy 10.mkv"]


def test_subfolders_are_searched_when_asked(tmp_path):
    _touch(tmp_path, "a dandy.mp4", "sub/b dandy.mp4", ".Trash-1000/c dandy.mp4")

    source = search_source("dandy", [tmp_path], is_recursive=True)
    items = read_search(source, RULES, everything=_NoEverything)

    assert sorted(item.uri.name for item in items) == ["a dandy.mp4", "b dandy.mp4"]


def test_folders_together_without_a_file_twice(tmp_path):
    _touch(tmp_path, "one/x dandy.mp4", "two/y dandy.mp4")

    source = search_source(
        "dandy", [tmp_path / "one", tmp_path / "two", tmp_path / "one"]
    )
    items = read_search(source, RULES, everything=_NoEverything)

    assert [item.uri.name for item in items] == ["x dandy.mp4", "y dandy.mp4"]


def test_no_folder_there_is_an_error(tmp_path):
    source = search_source("dandy", [tmp_path / "gone"])

    with pytest.raises(FileNotFoundError):
        read_search(source, RULES, everything=_NoEverything)


# by Everything


def test_the_whole_computer_needs_everything():
    with pytest.raises(EverythingNeededError):
        read_search(search_source("dandy", []), RULES, everything=_NoEverything)


def test_the_whole_computer_asked_of_everything():
    everything = _FakeEverything(
        [
            Found(r"C:\Videos\dandy b.mp4"),
            Found(r"C:\Videos\dandy a.mkv"),
            Found(r"C:\Videos\dandy folder", is_folder=True),
            Found(r"C:\Videos\dandy.txt"),
            Found(r"C:\Videos\hidden dandy.mp4", attributes=0x2),
            Found(r"C:\Videos\$RECYCLE.BIN\dandy c.mp4"),
            # Everything matches a path's words too: the name must have them
            Found(r"C:\dandy\other.mp4"),
        ]
    )

    items = read_search(search_source("dandy", []), RULES, everything=everything)

    assert [PureWindowsPath(item.uri).name for item in items] == [
        "dandy a.mkv",
        "dandy b.mp4",
    ]
    assert everything.asked[0].startswith('file: "dandy" ext:')


def test_a_folder_asked_of_everything_keeps_to_the_folder(tmp_path):
    inside = tmp_path / "x dandy.mp4"
    everything = _FakeEverything(
        [Found(str(inside)), Found(str(tmp_path.parent / "elsewhere dandy.mp4"))]
    )

    items = read_search(
        search_source("dandy", [tmp_path]), RULES, everything=everything
    )

    assert [item.uri for item in items] == [inside]


def test_a_folder_everything_finds_nothing_in_is_gone_through(tmp_path):
    _touch(tmp_path, "x dandy.mp4")
    everything = _FakeEverything([])

    items = read_search(
        search_source("dandy", [tmp_path]), RULES, everything=everything
    )

    assert len(everything.asked) == 1
    assert [item.uri.name for item in items] == ["x dandy.mp4"]


def test_everything_failing_on_a_folder_falls_back(tmp_path):
    _touch(tmp_path, "x dandy.mp4")
    everything = _FakeEverything(error=es.EverythingError("busy"))

    items = read_search(
        search_source("dandy", [tmp_path]), RULES, everything=everything
    )

    assert [item.uri.name for item in items] == ["x dandy.mp4"]


# Everything's messages


def test_the_search_text():
    assert (
        es.search_text(["dandy", 'big"fish'], {".MP4", ".mkv"})
        == 'file: "dandy" "bigfish" ext:mkv;mp4'
    )
    assert (
        es.search_text(["dandy"], {".mp4"}, Path("C:/Videos"), is_recursive=True)
        == 'file: "C:\\Videos\\" "dandy" ext:mp4'
    )
    assert (
        es.search_text(["dandy"], {".mp4"}, Path("C:/Videos"), is_recursive=False)
        == 'file: parent:"C:\\Videos" "dandy" ext:mp4'
    )


def test_the_query_message():
    data = es.query_bytes("ab", reply_hwnd=0x1234, max_results=50)

    fields = struct.unpack("<7I", data[:28])
    assert fields[0] == 0x1234
    assert fields[4] == 50
    assert fields[5] & es._REQUEST_FULL_PATH_AND_NAME
    assert data[28:] == "ab".encode("utf-16-le") + b"\0\0"


def _reply(entries) -> bytes:
    """A LIST2 answer, as Everything writes it, of (flags, path, attributes)."""

    request = es._REQUEST_FULL_PATH_AND_NAME | es._REQUEST_ATTRIBUTES
    header_size = 20 + 8 * len(entries)
    data = b""
    items = b""

    for flags, path, attributes in entries:
        items += struct.pack("<II", flags, header_size + len(data))
        text = path.encode("utf-16-le")
        data += struct.pack("<I", len(path)) + text + b"\0\0"
        data += struct.pack("<I", attributes)

    header = struct.pack("<5I", len(entries) + 3, len(entries), 0, request, 1)

    return header + items + data


def test_an_answer_read():
    total, found = es.parse_reply(
        _reply([(0, r"C:\a dandy.mp4", 0x20), (es._ITEM_FOLDER, r"C:\dir", 0x10)])
    )

    assert total == 5
    assert found == [
        Found(r"C:\a dandy.mp4", is_folder=False, attributes=0x20),
        Found(r"C:\dir", is_folder=True, attributes=0x10),
    ]


def test_a_cut_answer_is_an_error():
    with pytest.raises(es.EverythingError):
        es.parse_reply(_reply([(0, r"C:\a dandy.mp4", 0)])[:-6])


@pytest.mark.skipif(os.name == "nt", reason="off Windows only")
def test_no_everything_off_windows():
    assert not es.is_running()

    with pytest.raises(es.EverythingNotRunning):
        es.search("file: dandy")


# the list


def test_a_search_source_kept_in_a_playlist():
    source = search_source("dandy  bike", [Path("/videos"), Path("/more")], False)
    media_list = MediaList.read_from("dandy bike", (), source)

    again = MediaList.model_validate_json(media_list.model_dump_json())

    assert again.source == source
    assert again.source.kind == ListSourceKind.SEARCH
    assert again.source.location == "dandy bike"
    assert again.source.folders == (Path("/videos"), Path("/more"))
    assert again.is_linked
    assert not again.source.is_everywhere


def test_the_whole_computer_source():
    source = ListSource(kind=ListSourceKind.SEARCH, location="dandy")

    assert source.is_everywhere
    assert source.location == "dandy"


def test_read_source_reads_a_search(tmp_path):
    _touch(tmp_path, "x dandy.mp4")

    items = read_source(search_source("dandy", [tmp_path]), RULES)

    assert [item.uri.name for item in items] == ["x dandy.mp4"]


def test_sorted_by_date_modified_newest_first(tmp_path):
    old, new, middle = _touch(tmp_path, "old.mp4", "new.mp4", "middle.mp4")
    for age, path in ((300, old), (100, new), (200, middle)):
        os.utime(path, (1_000_000 - age, 1_000_000 - age))

    items = [ListItem(uri=path) for path in (old, new, middle)]
    items.append(ListItem(uri="https://example.com/v.mp4"))

    in_date = sorted_items(items, ListSort.MODIFIED)

    assert [item.uri for item in in_date] == [new, middle, old, items[3].uri]

    oldest_first = in_order(
        MediaList(items=tuple(items[:3]), sort=ListSort.MODIFIED, is_reversed=True)
    )
    assert [item.uri for item in oldest_first.items] == [old, middle, new]


@pytest.mark.parametrize("folders", [["videos"], []], ids=["folders", "everywhere"])
@pytest.mark.parametrize("is_relative", [False, True], ids=["absolute", "relative"])
def test_a_search_list_kept_in_a_playlist_file(tmp_path, folders, is_relative):
    from gridplayer.models.playlist import Playlist

    source = search_source("dandy bike", [tmp_path / f for f in folders], False)
    media_list = MediaList.read_from("dandy bike", (), source).model_copy(
        update={"sort": ListSort.MODIFIED, "is_reversed": True}
    )

    text = Playlist(lists=[media_list]).dumps(tmp_path if is_relative else None)
    (again,) = Playlist.parse(text, tmp_path).lists

    assert again.source == source
    assert again.source.location == "dandy bike"
    assert (again.sort, again.is_reversed) == (ListSort.MODIFIED, True)
    assert again.is_linked
