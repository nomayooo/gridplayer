"""Search Files, in a folder: the videos with "dandy" in their names, newest
first, played as a list in a cell of this window; the others in the folder
left out. Everything is not there off Windows: the whole computer greyed
out, the folder gone through file by file."""

import os
import shutil


def scenario(d):
    from gridplayer.params.static import ListSort, ListSourceKind

    folder = d.out / "search"
    folder.mkdir(exist_ok=True)

    names = ["old dandy.mp4", "Dandy new.mp4", "middle-DANDY.mp4", "other.mp4"]
    stamps = [1_000_000, 3_000_000, 2_000_000, 4_000_000]

    for clip, name, stamp in zip((*d.media.clips, d.media.clips[0]), names, stamps):
        shutil.copy(clip, folder / name)
        os.utime(folder / name, (stamp, stamp))

    def fill(dialog):
        d.check(
            "the whole computer greyed out without Everything",
            os.name == "nt" or not dialog._everywhere.isEnabled(),
        )
        dialog._words.setText("dandy")
        dialog._in_folders.setChecked(True)
        dialog.add_folder(folder)
        dialog._recursive_box.setChecked(False)
        dialog._order.setCurrentIndex(dialog._order.findData("newest"))
        dialog._new_window_box.setChecked(False)
        dialog.accept()

    d.through_modal(lambda: d.act(None, "Search Files"), "search_dialog", fill)

    cell = d.wait_for_cell("Dandy new.mp4")
    media_list = cell.media_list

    d.check(
        "a search list",
        media_list.source.kind == ListSourceKind.SEARCH
        and media_list.source.location == "dandy",
        media_list.source,
    )
    d.check(
        "newest first",
        [item.uri.name for item in media_list.items]
        == ["Dandy new.mp4", "middle-DANDY.mp4", "old dandy.mp4"],
        [item.uri.name for item in media_list.items],
    )
    d.check("kept sorted by date", media_list.sort == ListSort.MODIFIED)
    d.shot("playing")

    # saved in a playlist, opened again: searched again, a file found since
    # among the others in its place
    playlists = d.player._managers_inst["playlist"]
    path = d.out / "search.gpls"
    playlists._write_playlist(playlists._make_playlist(), path)
    d.ctx.commands.force_close_playlist()
    d.wait_until(lambda: not d.cells, "closed")

    shutil.copy(d.media.clips[1], folder / "newer dandy.mp4")
    os.utime(folder / "newer dandy.mp4", (2_500_000, 2_500_000))

    d.ctx.commands.load_playlist_file(path)
    again = d.wait_for_cell("Dandy new.mp4")

    def names():
        media_list = again.media_list
        return [] if media_list is None else [i.uri.name for i in media_list.items]

    d.wait_until(lambda: "newer dandy.mp4" in names(), "searched again")
    d.check(
        "the words kept, the new file in its place",
        again.media_list.source.location == "dandy"
        and names()
        == ["Dandy new.mp4", "newer dandy.mp4", "middle-DANDY.mp4", "old dandy.mp4"],
        (again.media_list.source.location, names()),
    )
