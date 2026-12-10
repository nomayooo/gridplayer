"""Open in New Window, in Manage Favourites and in Open Playlist Folder's
window alike: those picked opened in a new window, paused, nothing here,
even with this window empty; a folder picked names it, a folder within it
one more window, as Open gives it.

A new window is another process, which a scenario cannot drive: its start
is caught here, what it is handed read, and one taken in by this player as
the new one would take it.
"""


def scenario(d):
    from pathlib import Path

    from gridplayer.models.favourites import (
        FavouriteFolder,
        Favourites,
        FavouriteVideo,
    )
    from gridplayer.models.moved_cells import MovedCells
    from gridplayer.player.managers import new_window
    from gridplayer.settings import Settings

    a_clip, b_clip, c_clip = d.media.clips[:3]
    Settings().set(
        "favourites",
        Favourites(
            [
                FavouriteVideo(name="Loose", path=a_clip, position=4_000),
                FavouriteFolder(
                    name="Pair",
                    items=[
                        FavouriteVideo(name="B", path=b_clip),
                        FavouriteFolder(
                            name="Inner", items=[FavouriteVideo(name="C", path=c_clip)]
                        ),
                    ],
                ),
            ]
        ),
    )

    started = []

    def start_detached(program, args):
        started.append(Path(args[args.index("--moved-cells") + 1]))
        return True

    new_window.QProcess.startDetached = start_detached

    def handed(path):
        moved = MovedCells.model_validate_json(path.read_bytes())
        return moved.title, [Path(str(m.cell.video.uri)).name for m in moved.cells]

    def let_go():
        for path in started:
            path.unlink(missing_ok=True)
        started.clear()

    d.check("an empty window", len(d.cells) == 0)

    # a video alone: in a new window, not this empty one
    def open_video(window):
        d.check(
            "not offered with none picked", not window.new_window_button.isEnabled()
        )
        window.tree.topLevelItem(0).setSelected(True)
        d.check("offered", window.new_window_button.isEnabled())
        d.shot("open in new window", window)
        window.new_window_button.click()
        d.wait_until(lambda: len(started) == 1, "a window started")
        d.check("the manager still open", window.isVisible())
        window.reject()

    d.through_modal(lambda: d.run(None, "manage_favourites"), "manage", open_video)
    d.check("none here", len(d.cells) == 0, len(d.cells))
    first = started[0]
    d.check("the video handed over", handed(first) == (None, ["a.mp4"]), handed(first))

    # as the new window takes it in: paused, where it was kept
    d.player.open_moved_cells(first)
    d.wait_until(lambda: len(d.cells) == 1, "taken in")
    taken = d.cells[0]
    d.wait_until(lambda: taken.is_playable, "it loads")
    d.check("paused", taken.video_params.is_paused)
    d.wait_until(lambda: taken.time > 3_500, "from where it was kept", timeout=10)
    let_go()

    # a folder: its own in a window named after it, the one within another
    def open_folder(window):
        window.tree.topLevelItem(1).setSelected(True)
        window.new_window_button.click()
        d.wait_until(lambda: len(started) == 2, "two windows started")
        window.reject()

    d.through_modal(lambda: d.act(taken, "Manage Favourites"), "manage", open_folder)
    windows = [handed(p) for p in started]
    d.check(
        "Pair's own, then Inner's",
        windows == [("Pair", ["b.mp4"]), ("Inner", ["c.mp4"])],
        windows,
    )
    d.check("still the one here", len(d.cells) == 1, len(d.cells))
    let_go()
