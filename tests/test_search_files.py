"""Search Files: asked for, kept for next time, and the list it finds
played in a cell, in a new window or in this one."""

import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from PyQt6.QtCore import QSettings

from gridplayer.dialogs.search_files import (
    ORDER_NAME,
    ORDER_NEWEST,
    ORDER_OLDEST,
    SearchChoice,
    SearchFilesDialog,
)
from gridplayer.models.media_list import ListItem
from gridplayer.params.static import ListSort, ListSourceKind
from gridplayer.player.managers import file_search as manager_module
from gridplayer.player.managers.file_search import (
    FileSearchManager,
    keep_search,
    last_search,
)
from gridplayer.playlist_settings import PlaylistSettings
from gridplayer.settings import Settings
from gridplayer.utils.file_search import EverythingNeededError
from gridplayer.utils.search_lists import search_list


@pytest.fixture(autouse=True)
def _isolated_settings(tmp_path):
    settings = Settings()
    real_settings = settings.settings

    settings.settings = QSettings(
        str(tmp_path / "test.ini"), QSettings.Format.IniFormat
    )

    yield

    settings.settings = real_settings
    PlaylistSettings().clear()


def _choice(**fields) -> SearchChoice:
    kept = {
        "words": "dandy",
        "folders": (Path("/videos"),),
        "is_recursive": True,
        "order": ORDER_NAME,
        "is_new_window": True,
    }
    kept.update(fields)
    return SearchChoice(**kept)


# the dialog


def test_the_dialog_starts_from_the_last_search():
    dialog = SearchFilesDialog(_choice(order=ORDER_NEWEST), True)

    assert dialog.choice() == _choice(order=ORDER_NEWEST)


def test_the_whole_computer_greyed_out_without_everything():
    dialog = SearchFilesDialog(_choice(folders=()), False)

    assert not dialog._everywhere.isEnabled()
    assert dialog._in_folders.isChecked()
    assert not dialog._everything_note.isHidden()
    # no folder to search in yet
    assert not dialog._search_button.isEnabled()


def test_the_whole_computer_picked_with_everything():
    dialog = SearchFilesDialog(_choice(folders=()), True)

    assert dialog._everywhere.isChecked()
    assert dialog._everything_note.isHidden()
    assert dialog._search_button.isEnabled()
    assert dialog.choice().folders == ()


def test_no_words_no_search():
    dialog = SearchFilesDialog(_choice(), True)

    dialog._words.setText('  "" ')

    assert not dialog._search_button.isEnabled()


def test_folders_added_and_kept_once():
    dialog = SearchFilesDialog(_choice(folders=()), False)

    dialog.add_folder(Path("/a"))

    assert dialog._search_button.isEnabled()
    assert dialog.choice().folders == (Path("/a"),)


# kept for next time


def test_the_search_kept_for_next_time():
    keep_search(_choice(folders=(Path("/a"), Path("/b")), order=ORDER_OLDEST))

    assert last_search() == _choice(
        folders=(Path("/a"), Path("/b")), order=ORDER_OLDEST
    )


def test_the_whole_computer_leaves_the_folders():
    keep_search(_choice(folders=(Path("/a"),)))
    keep_search(_choice(folders=()))

    assert last_search().folders == (Path("/a"),)


# the list


def _items(tmp_path, *names):
    items = []
    for age, name in enumerate(names):
        path = tmp_path / name
        path.write_bytes(b"")
        stamp = 1_000_000 - age * 100

        os.utime(path, (stamp, stamp))
        items.append(ListItem(uri=path))
    return tuple(items)


def test_the_list_by_name(tmp_path):
    items = _items(tmp_path, "b dandy.mp4", "a dandy.mp4")

    media_list = search_list(_choice(folders=(tmp_path,)), items)

    assert media_list.sort == ListSort.NAME
    assert media_list.is_linked
    assert media_list.source.kind == ListSourceKind.SEARCH
    assert [item.uri.name for item in media_list.items] == [
        "a dandy.mp4",
        "b dandy.mp4",
    ]


def test_the_list_newest_or_oldest_first(tmp_path):
    # newest first as made
    items = _items(tmp_path, "new.mp4", "old.mp4")

    newest = search_list(_choice(order=ORDER_NEWEST), items[::-1])
    oldest = search_list(_choice(order=ORDER_OLDEST), items)

    assert (newest.sort, newest.is_reversed) == (ListSort.MODIFIED, False)
    assert [item.uri.name for item in newest.items] == ["new.mp4", "old.mp4"]
    assert (oldest.sort, oldest.is_reversed) == (ListSort.MODIFIED, True)
    assert [item.uri.name for item in oldest.items] == ["old.mp4", "new.mp4"]


# the manager


@pytest.fixture
def manager(monkeypatch):
    monkeypatch.setattr(manager_module.QApplication, "setOverrideCursor", MagicMock())
    monkeypatch.setattr(
        manager_module.QApplication, "restoreOverrideCursor", MagicMock()
    )

    lists = MagicMock()
    lists.add.side_effect = lambda media_list: media_list

    ctx = SimpleNamespace(commands=MagicMock(), lists=lists)

    manager = FileSearchManager(context=ctx)
    manager.errors = []
    manager.error.connect(manager.errors.append)

    return manager


def _found(manager, choice, items=(), error=None):
    manager._searching = choice
    manager._found("search", items, error)


def test_found_opened_in_a_new_window(manager, tmp_path):
    items = _items(tmp_path, "x dandy.mp4")

    _found(manager, _choice(folders=(tmp_path,)), items)

    video, media_list, title = (
        manager._ctx.commands.open_list_in_new_window.call_args.args
    )
    assert title == "dandy"
    assert video.uri == items[0].uri
    assert video.list_id == media_list.id
    manager._ctx.lists.add.assert_not_called()
    assert not manager._searching


def test_found_opened_in_this_window(manager, tmp_path):
    items = _items(tmp_path, "x dandy.mp4")

    _found(manager, _choice(folders=(tmp_path,), is_new_window=False), items)

    media_list = manager._ctx.lists.add.call_args.args[0]
    (videos,) = manager._ctx.commands.add_videos_to_layout.call_args.args
    assert [video.list_id for video in videos] == [media_list.id]
    manager._ctx.commands.open_list_in_new_window.assert_not_called()


def test_nothing_found_said(manager):
    _found(manager, _choice(), ())

    assert manager.errors == ["No media files found for dandy"]
    manager._ctx.commands.open_list_in_new_window.assert_not_called()


def test_no_everything_said(manager):
    _found(manager, _choice(folders=()), error=EverythingNeededError("no"))

    assert manager.errors[0].startswith("Everything (voidtools) is not running")


def test_searched_off_the_interface_thread(manager, monkeypatch, tmp_path):
    runs = []
    monkeypatch.setattr(manager._off_thread, "run", lambda *args: runs.append(args))
    monkeypatch.setattr(
        manager_module.SearchFilesDialog,
        "ask",
        classmethod(lambda cls, *_a, **_k: _choice(folders=(tmp_path,))),
    )

    manager.cmd_search_files()

    ((what, _function, source, _rules),) = runs
    assert what == "search"
    assert source.location == "dandy"
    assert source.folders == (tmp_path,)
    assert manager.commands["is_searching_files"]()
    assert last_search().folders == (tmp_path,)
