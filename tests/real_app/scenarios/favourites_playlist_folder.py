"""Open Playlist Folder: a folder of playlists shown as Manage Favourites
shows the favourites, each playlist a folder of its name, a folder within
the folder one of its own; nothing in it to change; a playlist's folder
opened into the grid from it, each video where the playlist had it, the
favourites left as they were.

The folder picker cannot be answered here; what it gives back is set.
"""


def scenario(d):
    from PyQt6.QtCore import Qt

    from gridplayer.dialogs.favourites import ManageFavouritesDialog
    from gridplayer.dialogs.favourites_gallery import FOLDER_SEPARATOR
    from gridplayer.models.favourites import Favourites, FavouriteVideo
    from gridplayer.models.playlist import Playlist
    from gridplayer.models.video import Video
    from gridplayer.player.managers import favourites as manager_module
    from gridplayer.settings import Settings

    a_clip, b_clip, c_clip = d.media.clips[:3]
    kept = Favourites([FavouriteVideo(name="Kept", path=c_clip)])
    Settings().set("favourites", kept)

    folder = d.out / "My Playlists"
    (folder / "Old").mkdir(parents=True, exist_ok=True)
    Playlist(
        videos=[Video(uri=a_clip, current_position=5_000), Video(uri=b_clip)],
        save_position=True,
    ).save(folder / "Evening.gpls")
    Playlist(videos=[Video(uri=c_clip)]).save(folder / "Morning.gpls")
    Playlist(videos=[Video(uri=b_clip)]).save(folder / "Old" / "Last Year.gpls")

    manager_module.QFileDialog.getExistingDirectory = lambda *_a, **_k: str(folder)

    d.open(c_clip)
    c = d.wait_for_cell("c.mp4")
    d.wait_until(lambda: c.is_playable, "c plays")

    def look(window):
        d.check("the Manage window", isinstance(window, ManageFavouritesDialog))
        d.check(
            "titled by the folder",
            window.windowTitle() == "My Playlists",
            window.windowTitle(),
        )
        d.check("read only", window.is_read_only)
        d.check(
            "nothing to change",
            all(
                b.isHidden()
                for b in (
                    window.new_folder_button,
                    window.rename_button,
                    window.move_button,
                    window.remove_button,
                )
            ),
        )
        titles = window.gallery.titles()
        d.check(
            "a row for each playlist and the folder within",
            sorted(titles) == ["Evening", "Morning", "Old"],
            titles,
        )
        d.shot("playlists", window)

        old = window.gallery.grids[titles.index("Old")]
        old.itemClicked.emit(old.item(0))
        d.wait_until(
            lambda: window.gallery.titles() == [f"Old{FOLDER_SEPARATOR}Last Year"],
            "gone into the folder's playlist",
        )
        window.gallery.go_back()
        d.wait_until(lambda: len(window.gallery.titles()) == 3, "back out")

        # Evening's folder picked by its title and opened
        evening = window.tree.findItems("Evening", Qt.MatchFlag.MatchExactly)[0]
        window.tree.setCurrentItem(evening)
        window.open_selected_and_close()

    d.through_modal(lambda: d.act(c, "Open Playlist Folder"), "playlists", look)

    d.wait_until(lambda: len(d.cells) == 3, "Evening's two opened")
    first = d.cells[1]
    d.wait_until(lambda: first.is_playable, "they play")
    d.wait_until(lambda: first.time >= 4_500, "where the playlist had it")
    d.check(
        "the favourites left as they were",
        Settings().get("favourites") == kept,
    )
