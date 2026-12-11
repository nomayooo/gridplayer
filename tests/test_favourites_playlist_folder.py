"""Open Playlist Folder: a folder of playlists shown as Manage Favourites
shows the favourites, each playlist a folder of its videos, read only."""

from types import SimpleNamespace

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QAbstractItemView, QDialogButtonBox

from gridplayer.dialogs.favourites import ManageFavouritesDialog
from gridplayer.models.favourites import FavouriteFolder, Favourites
from gridplayer.models.video import Video
from gridplayer.params.static import FavouritesSort
from gridplayer.player.managers import favourites as manager_module
from tests.test_favourites import (  # noqa: F401 (fixture)
    HERE,
    NEW,
    _favourites,
    _manager,
    _playlist,
    _tree_item,
    _video,
    stored,
)


@pytest.fixture
def opening(stored, monkeypatch):  # noqa: F811
    """The folder picked (None for none), and what was shown of it."""

    state = SimpleNamespace(picked=None, shown=[], asked_from=[])

    def pick(_parent, _caption, start=""):
        state.asked_from.append(start)
        return "" if state.picked is None else str(state.picked)

    monkeypatch.setattr(manager_module.QFileDialog, "getExistingDirectory", pick)

    def browse(parent, favourites, title, on_open=None, on_open_apart=None):
        state.shown.append((title, favourites, on_open))

    monkeypatch.setattr(manager_module.ManageFavouritesDialog, "browse", browse)

    stored["favourites/playlist_folder"] = ""
    state.manager = _manager()
    state.errors = []
    state.manager.error.connect(state.errors.append)

    return state


class TestOpeningAPlaylistFolder:
    def test_each_playlist_a_folder_of_its_name(self, opening, tmp_path):
        _playlist(
            tmp_path / "Mix.gpls",
            Video(uri=HERE, loops=[(1000, 2000)], current_position=1500),
            Video(uri=NEW, title="Titled"),
        )
        _playlist(tmp_path / "Another.gpls", Video(uri=NEW))
        opening.picked = tmp_path

        opening.manager.cmd_open_playlist_folder()

        [(title, shown, _)] = opening.shown
        assert title == tmp_path.name
        assert [i.name for i in shown.root] == ["Another", "Mix"]
        mix = shown.root[1]
        assert [(v.name, v.path) for v in mix.items] == [
            (HERE.name, HERE),
            ("Titled", NEW),
        ]
        assert (mix.items[0].loops, mix.items[0].position) == ([(1000, 2000)], 1500)
        assert mix.added is not None
        assert not opening.errors

    def test_in_the_order_a_file_manager_has_them(self, opening, tmp_path):
        for name in ("b10", "B2", "a"):
            _playlist(tmp_path / f"{name}.gpls", Video(uri=HERE))
        opening.picked = tmp_path

        opening.manager.cmd_open_playlist_folder()

        assert [i.name for i in opening.shown[0][1].root] == ["a", "B2", "b10"]

    def test_copies_of_a_video_numbered(self, opening, tmp_path):
        _playlist(tmp_path / "Mix.gpls", Video(uri=HERE), Video(uri=HERE))
        opening.picked = tmp_path

        opening.manager.cmd_open_playlist_folder()

        names = [v.name for v in opening.shown[0][1].root[0].items]
        assert names == [HERE.name, f"{HERE.name} (2)"]

    def test_folders_within_as_folders(self, opening, tmp_path):
        (tmp_path / "Old" / "Older").mkdir(parents=True)
        (tmp_path / "Nothing").mkdir()
        (tmp_path / ".hidden").mkdir()
        _playlist(tmp_path / ".hidden" / "Secret.gpls", Video(uri=HERE))
        _playlist(tmp_path / "Old" / "Older" / "Deep.gpls", Video(uri=HERE))
        _playlist(tmp_path / "Top.gpls", Video(uri=HERE))
        opening.picked = tmp_path

        opening.manager.cmd_open_playlist_folder()

        root = opening.shown[0][1].root
        # a folder without playlists left out
        assert [i.name for i in root] == ["Old", "Top"]
        older = root[0].items[0]
        assert isinstance(older, FavouriteFolder)
        assert [i.name for i in older.items] == ["Deep"]

    def test_only_playlists(self, opening, tmp_path):
        (tmp_path / "notes.txt").write_text("hi")
        _playlist(tmp_path / "Mix.gpls", Video(uri=HERE))
        opening.picked = tmp_path

        opening.manager.cmd_open_playlist_folder()

        assert [i.name for i in opening.shown[0][1].root] == ["Mix"]

    def test_streams_left_out(self, opening, tmp_path):
        _playlist(
            tmp_path / "Mix.gpls",
            Video(uri=HERE),
            Video(uri="https://example.com/live.m3u8"),
        )
        opening.picked = tmp_path

        opening.manager.cmd_open_playlist_folder()

        assert [v.path for v in opening.shown[0][1].root[0].items] == [HERE]

    def test_one_unreadable_said_the_others_shown(self, opening, tmp_path):
        (tmp_path / "Broken.gpls").write_text("not a playlist \x00")
        _playlist(tmp_path / "Mix.gpls", Video(uri=HERE))
        opening.picked = tmp_path

        opening.manager.cmd_open_playlist_folder()

        assert [i.name for i in opening.shown[0][1].root] == ["Mix"]
        assert opening.errors == ["Couldn't read Broken.gpls"]

    def test_none_there_said(self, opening, tmp_path):
        opening.picked = tmp_path

        opening.manager.cmd_open_playlist_folder()

        assert not opening.shown
        assert opening.errors == [f"No playlists in {tmp_path}"]

    def test_nothing_picked_nothing_shown(self, opening):
        opening.manager.cmd_open_playlist_folder()

        assert not opening.shown
        assert not opening.errors

    def test_the_folder_offered_again(self, opening, stored, tmp_path):  # noqa: F811
        _playlist(tmp_path / "Mix.gpls", Video(uri=HERE))
        opening.picked = tmp_path

        opening.manager.cmd_open_playlist_folder()
        opening.manager.cmd_open_playlist_folder()

        assert stored["favourites/playlist_folder"] == str(tmp_path)
        assert opening.asked_from == ["", str(tmp_path)]

    def test_the_favourites_left_as_they_are(self, opening, stored, tmp_path):  # noqa: F811
        _playlist(tmp_path / "Mix.gpls", Video(uri=HERE))
        opening.picked = tmp_path
        before = stored["favourites"]

        opening.manager.cmd_open_playlist_folder()

        assert stored["favourites"] is before

    def test_opened_from_paused(self, opening, tmp_path, monkeypatch):
        _playlist(tmp_path / "Mix.gpls", Video(uri=HERE))
        opening.picked = tmp_path
        opened = []
        monkeypatch.setattr(
            opening.manager,
            "open_favourites",
            lambda here, apart, is_paused=False: opened.append(is_paused),
        )

        opening.manager.cmd_open_playlist_folder()
        on_open = opening.shown[0][2]
        on_open([_video("A")], [])

        assert opened == [True]


def _read_only(favourites=None):
    return ManageFavouritesDialog(
        favourites or _favourites(), is_read_only=True, title="Playlists"
    )


class TestTheReadOnlyWindow:
    def test_titled(self):
        assert _read_only().windowTitle() == "Playlists"

    def test_no_editing_buttons(self):
        dialog = _read_only()

        for button in (
            dialog.new_folder_button,
            dialog.rename_button,
            dialog.move_button,
            dialog.remove_button,
        ):
            assert button.isHidden()
        assert not dialog.open_button.isHidden()

    def test_closed_not_kept(self):
        dialog = _read_only()
        box = dialog.findChild(QDialogButtonBox)

        assert box.button(QDialogButtonBox.StandardButton.Close) is not None
        assert box.button(QDialogButtonBox.StandardButton.Ok) is None

    def test_nothing_renamed_or_dragged(self):
        dialog = _read_only()

        for item in (_tree_item(dialog, 0), _tree_item(dialog, 1)):
            assert not item.flags() & Qt.ItemFlag.ItemIsEditable
            assert not item.flags() & Qt.ItemFlag.ItemIsDragEnabled
            assert not item.flags() & Qt.ItemFlag.ItemIsDropEnabled
        assert (
            dialog.tree.editTriggers() == QAbstractItemView.EditTrigger.NoEditTriggers
        )
        assert dialog.tree.dragDropMode() == QAbstractItemView.DragDropMode.NoDragDrop

    def test_not_dragged_in_its_own_order_either(self):
        dialog = _read_only()

        dialog.sort_by(FavouritesSort.OWN)

        assert dialog.tree.dragDropMode() == QAbstractItemView.DragDropMode.NoDragDrop

    def test_nothing_removed_made_or_moved(self, monkeypatch):
        dialog = _read_only()
        before = dialog.favourites()
        dialog.tree.setCurrentItem(_tree_item(dialog, 0))
        monkeypatch.setattr(
            dialog, "_is_removing_sure", lambda *_: pytest.fail("asked")
        )

        dialog.remove_selected()
        dialog.new_folder()
        dialog.move_selected()
        dialog.rename_selected()

        assert dialog.favourites() == before

    def test_opened_from(self):
        dialog = _read_only(Favourites([_video("A")]))
        asked = []
        dialog.open_requested.connect(lambda here, apart: asked.append(here))
        dialog.tree.setCurrentItem(_tree_item(dialog, 0))

        dialog.open_selected()

        assert [v.name for v in asked[0]] == ["A"]

    def test_the_favourites_window_still_edits(self):
        dialog = ManageFavouritesDialog(_favourites())

        assert not dialog.remove_button.isHidden()
        assert _tree_item(dialog, 0).flags() & Qt.ItemFlag.ItemIsEditable
