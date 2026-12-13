"""A search made a favourite: its cell gone on to the second video, kept at
the third once it has got there and closed; opened again from the Favourites
menu at that video, where in it it was, and searched again, a file found
since among the others in its place."""

import os
import shutil


def _at(d, a, ms, what):
    d.run(a, "active", "seek", ms)
    d.wait_until(lambda: abs(a.time - ms) < 400, what)


def scenario(d):
    from gridplayer.settings import Settings

    folder = d.out / "search"
    folder.mkdir(exist_ok=True)

    # by name: a, b, c dandy
    for clip, name in zip(d.media.clips, ("a dandy.mp4", "b dandy.mp4", "c dandy.mp4")):
        shutil.copy(clip, folder / name)

    def fill(dialog):
        dialog._words.setText("dandy")
        dialog._in_folders.setChecked(True)
        dialog.add_folder(folder)
        dialog._order.setCurrentIndex(dialog._order.findData("name"))
        dialog._new_window_box.setChecked(False)
        dialog.accept()

    d.through_modal(lambda: d.act(None, "Search Files"), "search", fill)
    cell = d.wait_for_cell("a dandy.mp4")

    d.act(cell, "Play Next File")
    d.wait_until(lambda: "b dandy" in str(cell.video_params.uri), "on to b")

    def name_it(window):
        d.check("offered under the words", window.name.text() == "dandy")
        window.name.setText("Dandy search")
        window.accept()

    d.through_modal(lambda: d.act(cell, "Add to Favourites"), "add", name_it)

    (kept,) = Settings().get("favourites").root
    d.check(
        "the search kept, at b",
        kept.search is not None
        and kept.search.words == "dandy"
        and kept.path.name == "b dandy.mp4",
        kept.model_dump(mode="json"),
    )

    # on to c, 3s in, and closed: kept there
    d.act(cell, "Play Next File")
    d.wait_until(lambda: "c dandy" in str(cell.video_params.uri), "on to c")
    d.wait_until(lambda: cell.is_playable, "c plays")
    _at(d, cell, 3_000, "at 3s")
    d.act(cell, "Close")
    d.wait_until(lambda: not d.cells, "closed")

    (kept,) = Settings().get("favourites").root
    d.check(
        "kept at c, where in it it was",
        kept.path.name == "c dandy.mp4" and abs((kept.position or 0) - 3_000) < 600,
        (kept.path.name, kept.position),
    )

    # a file found since; opened again from the menu
    shutil.copy(d.media.clips[0], folder / "bb dandy.mp4")
    os.utime(folder / "bb dandy.mp4")

    d.choose(None, "menu_generator_favourites", "Dandy search")
    again = d.wait_for_cell("c dandy.mp4")
    d.wait_until(lambda: abs(again.time - 3_000) < 1_500, "where it was")

    def names():
        media_list = again.media_list
        return [] if media_list is None else [i.uri.name for i in media_list.items]

    d.wait_until(lambda: "bb dandy.mp4" in names(), "searched again")
    d.check(
        "every file, in order, at c",
        names() == ["a dandy.mp4", "b dandy.mp4", "bb dandy.mp4", "c dandy.mp4"]
        and again.list_item is not None
        and again.list_item.uri.name == "c dandy.mp4",
        names(),
    )
    d.shot("opened again")

    # the session saved to favourites, the cell playing the search: the
    # search kept in it too, and opened again from it
    d.through_modal(lambda: d.act(again, "Save Session to Favourites"), "session")

    session = Settings().get("favourites").root[-1]
    (window,) = session.items
    (saved,) = window.items
    d.check(
        "the session keeps the search",
        saved.search is not None
        and saved.search.words == "dandy"
        and saved.path.name == "c dandy.mp4",
        saved.model_dump(mode="json"),
    )

    d.act(again, "Close")
    d.wait_until(lambda: not d.cells, "closed again")

    favourites = d.player._managers_inst["favourites"]
    favourites.cmd_open_favourites_folder((len(Settings().get("favourites").root) - 1,))
    from_session = d.wait_for_cell("c dandy.mp4")

    def session_names():
        media_list = from_session.media_list
        return [] if media_list is None else [i.uri.name for i in media_list.items]

    d.wait_until(lambda: len(session_names()) == 4, "the session's search again")
    d.check(
        "opened from the session as a search",
        session_names()
        == ["a dandy.mp4", "b dandy.mp4", "bb dandy.mp4", "c dandy.mp4"],
        session_names(),
    )
