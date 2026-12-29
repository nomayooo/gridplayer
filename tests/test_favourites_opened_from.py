"""The folder a window was opened from is the one offered when its videos are
saved to the favourites again: opened by the menu or by Manage Favourites, in
this window or in one of its own."""

from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest
from PyQt6.QtWidgets import QApplication

from gridplayer.dialogs.favourites import ManageFavouritesDialog
from gridplayer.models.favourites import (
    FavouriteFolder,
    Favourites,
    FavouriteVideo,
    FolderVideos,
)
from gridplayer.models.moved_cells import MovedCell, MovedCells
from gridplayer.models.playlist import Playlist
from gridplayer.models.video import Video, VideoBlockMime
from gridplayer.player.managers import favourites as manager_module
from gridplayer.player.managers.add_videos import favourite_as_video
from gridplayer.player.managers.new_window import NewWindowManager
from tests.test_favourites import (  # noqa: F401 (fixtures)
    _block,
    _grid_of,
    stored,
)


@pytest.fixture(scope="module", autouse=True)
def _qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def clips(tmp_path):
    made = {}
    for name in ("loose", "song", "gig", "other"):
        path = tmp_path / f"{name}.mp4"
        path.write_bytes(b"video")
        made[name] = FavouriteVideo(name=name, path=path)
    return made


@pytest.fixture
def kept(stored, clips):  # noqa: F811
    stored["favourites"] = Favourites(
        [
            clips["loose"],
            FavouriteFolder(
                name="Music",
                items=[
                    clips["song"],
                    FavouriteFolder(name="Live", items=[clips["gig"]]),
                ],
            ),
            FavouriteFolder(name="Other", items=[clips["other"], clips["gig"]]),
        ]
    )
    return stored


@pytest.fixture
def window(kept, clips):
    """A window with a video in it, told apart by is_empty."""

    manager = _grid_of(_block(uri=clips["gig"].path, title="gig"))
    manager.is_empty = True
    manager._ctx.commands.is_videos = lambda: not manager.is_empty
    return manager


def _offered(manager, monkeypatch):
    """The folder Add All to Favourites starts at."""

    asked = Mock(return_value=None)
    monkeypatch.setattr(manager_module.AddAllFavouritesDialog, "ask", asked)
    manager.cmd_add_all_to_favourites()
    return asked.call_args.kwargs["folder"]


def test_a_folder_opened_from_the_menu(window, monkeypatch):
    window.cmd_open_favourites_folder((1, 1))

    assert _offered(window, monkeypatch) == (1, 1)


def test_a_video_opened_from_the_menu(window, clips, monkeypatch):
    window.cmd_open_favourite(clips["other"], (2,))

    assert _offered(window, monkeypatch) == (2,)


def test_more_opened_beside_them_leave_it(window, clips, monkeypatch):
    window.cmd_open_favourites_folder((1, 1))
    window.is_empty = False
    window.cmd_open_favourite(clips["other"], (2,))
    window.cmd_open_favourites_folder((2,))

    assert _offered(window, monkeypatch) == (1, 1)


def test_beside_videos_from_elsewhere(window, monkeypatch):
    window.is_empty = False
    window.cmd_open_favourites_folder((2,))

    assert _offered(window, monkeypatch) == (2,)


def test_opened_from_another_once_empty_again(window, monkeypatch):
    window.cmd_open_favourites_folder((1, 1))
    window.cmd_open_favourites_folder((2,))

    assert _offered(window, monkeypatch) == (2,)


def test_only_folders_in_it_the_one_opened_here(window, kept, monkeypatch):
    del kept["favourites"].root[1].items[0]

    window.cmd_open_favourites_folder((1,))

    assert _offered(window, monkeypatch) == (1, 0)


def test_saved_over_itself(window, kept, monkeypatch):
    window.cmd_open_favourites_folder((1, 1))
    monkeypatch.setattr(
        manager_module.AddAllFavouritesDialog,
        "ask",
        lambda favourites, folder, **_: (favourites, folder),
    )

    window.cmd_add_all_to_favourites()

    (gig,) = kept["favourites"].items_at((1, 1))
    assert (gig.name, gig.position) == ("gig", 0)


def _save_all(manager, monkeypatch, folder):
    monkeypatch.setattr(
        manager_module.AddAllFavouritesDialog,
        "ask",
        lambda favourites, **_: (favourites, folder),
    )
    manager.cmd_add_all_to_favourites()


def _opened(favourite, position, title="gig.mp4"):
    """A cell a favourite opened in, showing its file's name."""

    video = favourite_as_video(favourite)
    return _block(
        uri=video.uri, title=title, position=position, favourite=video.favourite
    )


class TestUnderTheNameItWasOpenedFrom:
    @pytest.fixture
    def copies(self, kept, clips):
        """One file twice in "Other", each under a name of the viewer's."""

        items = [
            clips["gig"].model_copy(update={"name": name, "position": 1})
            for name in ("Intro", "Finale")
        ]
        kept["favourites"].root[2].items = items
        return items

    def _names(self, kept):
        items = kept["favourites"].items_at((2,))
        return [(item.name, item.position) for item in items]

    def test_each_saved_over_its_own(self, kept, copies, monkeypatch):
        # moved about in the grid
        manager = _grid_of(_opened(copies[1], 20), _opened(copies[0], 10))

        _save_all(manager, monkeypatch, (2,))

        assert self._names(kept) == [("Intro", 10), ("Finale", 20)]

    def test_a_copy_of_one_numbered(self, kept, copies, monkeypatch):
        manager = _grid_of(_opened(copies[0], 10), _opened(copies[0], 20))

        _save_all(manager, monkeypatch, (2,))
        _save_all(manager, monkeypatch, (2,))

        assert self._names(kept) == [("Intro", 10), ("Finale", 1), ("Intro (2)", 20)]

    def test_renamed_in_the_cell_under_that(self, kept, copies, monkeypatch):
        block = _opened(copies[0], 10, title="Mine")
        block.video_params.title = "Mine"

        _save_all(_grid_of(block), monkeypatch, (2,))

        assert self._names(kept)[-1] == ("Mine", 10)

    def test_gone_on_to_another_file(self, kept, copies, clips, monkeypatch):
        block = _opened(copies[0], 10, title="song.mp4")
        block.video_params.uri = clips["song"].path

        _save_all(_grid_of(block), monkeypatch, (2,))

        assert self._names(kept) == [("Intro", 1), ("Finale", 1), ("song.mp4", 10)]

    def test_offered_on_its_own(self, kept, copies, monkeypatch):
        manager = _grid_of()
        manager._ctx.active_block = _opened(copies[1], 20)
        asked = Mock(return_value=None)
        monkeypatch.setattr(manager_module.AddFavouriteDialog, "ask", asked)

        manager.cmd_add_to_favourites()

        assert asked.call_args.kwargs["name"] == "Finale"
        assert asked.call_args.kwargs["folder"] == (2,)

    def test_saved_under_a_name_then_with_all(self, kept, clips, monkeypatch):
        block = _block(uri=clips["loose"].path, title="loose.mp4")
        manager = _grid_of(block)
        manager._ctx.active_block = block
        monkeypatch.setattr(
            manager_module.AddFavouriteDialog,
            "ask",
            lambda favourites, **_: (favourites, (2,), "Named"),
        )
        manager.cmd_add_to_favourites()
        block.video_params.current_position = 30

        _save_all(manager, monkeypatch, (2,))

        assert self._names(kept)[-1] == ("Named", 30)
        assert len(self._names(kept)) == 3

    def test_handed_to_a_new_window_not_to_a_playlist(self, copies):
        video = favourite_as_video(copies[0])
        moved = Video.model_validate_json(video.model_dump_json())

        assert moved.favourite == video.favourite == ("Intro", copies[0].path)
        assert "favourite" not in Playlist(videos=[video]).dumps()


def test_one_kept_in_several_offered_the_one_opened(window, monkeypatch):
    window.cmd_open_favourites_folder((2,))
    window._ctx.active_block = _block(uri=window.favourites.items_at((2,))[1].path)
    asked = Mock(return_value=None)
    monkeypatch.setattr(manager_module.AddFavouriteDialog, "ask", asked)

    window.cmd_add_to_favourites()

    assert asked.call_args.kwargs["folder"] == (2,)


def test_a_new_window_is_told_and_offers_it(window, monkeypatch):
    window.cmd_open_favourites_folder((1,))

    told = window._ctx.commands.open_in_new_window.call_args.kwargs
    assert told["favourites_folder"] == ["Music", "Live"]

    window.set_favourites_folder(told["favourites_folder"])
    assert _offered(window, monkeypatch) == (1, 1)


def test_handed_over_to_the_new_window(clips, tmp_path, monkeypatch):
    commands = MagicMock()
    manager = NewWindowManager(
        context=SimpleNamespace(
            commands=commands,
            video_blocks=MagicMock(),
            lists=MagicMock(),
            bookmarks=MagicMock(),
        )
    )
    started = []
    monkeypatch.setattr(
        manager,
        "_start_new_window",
        lambda moved: started.append(moved.model_dump_json()),
    )
    manager.cmd_open_in_new_window(
        [Video(uri=clips["gig"].path)], favourites_folder=["Music", "Live"]
    )
    path = tmp_path / "moved.json"
    path.write_text(started[0])

    manager.open_moved_cells(path)

    commands.set_favourites_folder.assert_called_once_with(["Music", "Live"])


def test_cells_moved_out_from_no_folder(clips, tmp_path):
    commands = MagicMock()
    manager = NewWindowManager(
        context=SimpleNamespace(
            commands=commands,
            video_blocks=MagicMock(),
            lists=MagicMock(),
            bookmarks=MagicMock(),
        )
    )
    path = tmp_path / "moved.json"
    cell = VideoBlockMime(id="x", video=Video(uri=clips["gig"].path))
    path.write_text(MovedCells(cells=[MovedCell(cell=cell)]).model_dump_json())

    manager.open_moved_cells(path)

    commands.set_favourites_folder.assert_not_called()


class TestManageFavourites:
    @pytest.fixture
    def opens(self, kept):
        """What Open sends with these picked, each by its place."""

        dialog = ManageFavouritesDialog(kept["favourites"])

        def opens(*places):
            for index, *within in places:
                item = dialog.tree.topLevelItem(index)
                for each in within:
                    item = item.child(each)
                item.setSelected(True)
            here, apart = dialog._to_open(dialog.tree.selectedItems())
            return here.folder, [videos.folder for videos in apart]

        opens.dialog = dialog
        return opens

    def test_a_folder(self, opens):
        assert opens((1,)) == (["Music"], [["Music", "Live"]])

    def test_a_folder_within_one(self, opens):
        assert opens((1, 1)) == (["Music", "Live"], [])

    def test_several_each_its_own(self, opens):
        assert opens((1,), (2,)) == (
            None,
            [["Music"], ["Music", "Live"], ["Other"]],
        )

    def test_videos_of_one_folder(self, opens):
        assert opens((2, 0), (2, 1)) == (["Other"], [])

    def test_a_video_at_the_top(self, opens):
        assert opens((0,)) == ([], [])

    def test_videos_of_several_from_none(self, opens):
        assert opens((1, 0), (2, 0)) == (None, [])

    def test_as_renamed_in_it(self, opens):
        opens.dialog.tree.topLevelItem(2).setText(0, "Renamed")
        assert opens((2,)) == (["Renamed"], [])

    def test_a_playlist_folders_are_not_favourites(self, window, monkeypatch, tmp_path):
        """One named as a folder of the favourites is not that folder."""

        def browse(parent, favourites, title, on_open, on_open_apart):
            videos = FolderVideos([_gig(window)], "Other", ["Other"])
            on_open(videos, [videos])
            on_open_apart([videos])

        monkeypatch.setattr(manager_module.ManageFavouritesDialog, "browse", browse)
        monkeypatch.setattr(
            manager_module.QFileDialog,
            "getExistingDirectory",
            lambda *_a, **_k: str(tmp_path),
        )
        window._playlists_in = lambda folder, problems: [_gig(window)]

        window.cmd_open_playlist_folder()

        window._ctx.commands.set_window_name.assert_called_once_with("Other")
        for call in window._ctx.commands.open_in_new_window.call_args_list:
            assert call.kwargs == {"title": "Other"}
        assert _offered(window, monkeypatch) == ()


def _gig(window):
    return window.favourites.items_at((1, 1))[0]
