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
