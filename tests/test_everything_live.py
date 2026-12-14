"""Everything (voidtools) asked for real, on Windows with it running: what
the search lists of the whole computer and of folders rest on. Run by the
everything job in CI, which installs and starts it; skipped elsewhere."""

import os
import time
import uuid

import pytest

from gridplayer.utils import everything_search
from gridplayer.utils.file_search import read_search, search_source
from gridplayer.utils.next_file import ScanRules

pytestmark = pytest.mark.skipif(
    os.environ.get("GP_EVERYTHING_TEST") != "1",
    reason="needs Everything running: GP_EVERYTHING_TEST=1",
)

# how long Everything may take to see a file just made
SEEN_WITHIN_S = 120

# how long a fresh one may take to index the runner's drives the first time
INDEXED_WITHIN_S = 600


@pytest.fixture(scope="module", autouse=True)
def _indexed():
    """Everything just installed finds nothing until it has read every
    drive's names once: waited for, as it says it is still loading."""

    deadline = time.monotonic() + INDEXED_WITHIN_S

    while True:
        try:
            everything_search.search('file: "gridplayer-nothing-by-this-name"', 1)
        except everything_search.EverythingError:
            if time.monotonic() > deadline:
                raise
            time.sleep(5)
        else:
            return


def _until_found(source, count):
    deadline = time.monotonic() + SEEN_WITHIN_S
    items = ()

    while time.monotonic() < deadline:
        items = read_search(source, ScanRules())
        if len(items) >= count:
            return items
        time.sleep(1)

    return items


def test_everything_is_running():
    deadline = time.monotonic() + 30
    while not everything_search.is_running() and time.monotonic() < deadline:
        time.sleep(1)

    assert everything_search.is_running()


@pytest.fixture
def folder(tmp_path):
    # the long names Everything gives, not the 8.3 ones TEMP may be in
    return tmp_path.resolve()


def test_the_whole_computer_searched(folder):
    word = f"gpdandy{uuid.uuid4().hex[:8]}"
    made = folder / f"{word} clip.mp4"
    made.write_bytes(b"")
    (folder / f"{word} notes.txt").write_bytes(b"")

    items = _until_found(search_source(word, []), 1)

    assert [os.path.normcase(item.uri) for item in items] == [os.path.normcase(made)]


def test_a_folder_searched_by_everything(folder):
    word = f"gpdandy{uuid.uuid4().hex[:8]}"
    (folder / "sub").mkdir()
    top = folder / f"b {word}.mkv"
    under = folder / "sub" / f"a {word}.mp4"
    for path in (top, under):
        path.write_bytes(b"")

    # seen by Everything first, for the search below to be its answer
    _until_found(search_source(word, []), 2)

    _total, found = everything_search.search(
        everything_search.search_text([word], {".mp4", ".mkv"}, folder, False)
    )
    assert [os.path.normcase(f.path) for f in found] == [os.path.normcase(top)]

    items = read_search(search_source(word, [folder], True), ScanRules())
    assert sorted(os.path.normcase(i.uri) for i in items) == sorted(
        os.path.normcase(p) for p in (top, under)
    )
