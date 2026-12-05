"""The context menu with a great many favourites: made at once, none of the
favourites' folders made until opened; Favourites, and a folder in it, each
made as it is opened, with all in them; a favourite saved since found there
the next time.

The times allowed are many times what it takes, so that a slow machine
passes; making every folder at each right-click, as it once did, took
seconds."""


def scenario(d):
    import time

    from PyQt5.QtWidgets import QApplication

    from gridplayer.models.favourites import (
        FavouriteFolder,
        Favourites,
        FavouriteVideo,
    )
    from gridplayer.player.managers.menu import MenuManager
    from gridplayer.settings import Settings

    clips = d.media.clips
    folders = [
        FavouriteFolder(
            name=f"Folder {f:02}",
            items=[
                FavouriteVideo(name=f"Video {f}-{v}", path=clips[v % 3])
                for v in range(40)
            ],
        )
        for f in range(50)
    ]
    Settings().set("favourites", Favourites(folders))
    Settings().sync()

    d.open(clips[0])
    d.wait_for_cell("a.mp4")
    # offscreen, the clipboard has nothing at all until something is put on
    # it, which Add - Clipboard asks of it as the Add menu is made
    QApplication.clipboard().setText("text")

    (manager,) = d.player.findChildren(MenuManager)

    def timed(make):
        start = time.perf_counter()
        made = make()
        return made, (time.perf_counter() - start) * 1000

    # the first made warms up what is made once for all
    manager.make_menu().deleteLater()
    menu, took = timed(manager.make_menu)
    d.check("a right-click quick", took < 300, round(took, 1))

    favourites = next(a for a in menu.actions() if a.text() == "Favourites").menu()
    d.check("its folders not made yet", favourites.actions() == [])

    _, took = timed(favourites.fill)
    names = [a.text() for a in favourites.actions()]
    d.check("Favourites quick to open", took < 500, round(took, 1))
    d.check("every folder in it", sum(n.startswith("Folder") for n in names) == 50)

    folder = next(a for a in favourites.actions() if a.text() == "Folder 07").menu()
    d.check("a folder in it not made yet", folder.actions() == [])
    _, took = timed(folder.fill)
    videos = [a.text() for a in folder.actions() if a.text().startswith("Video")]
    d.check("a folder quick to open", took < 300, round(took, 1))
    d.check("all its videos in it", len(videos) == 40, len(videos))
    menu.deleteLater()

    # one saved since, in the menu the next time
    changed = Settings().get("favourites").model_copy(deep=True)
    changed.root.append(FavouriteVideo(name="Saved Since", path=clips[1]))
    Settings().set("favourites", changed)
    Settings().sync()

    menu = manager.make_menu()
    menu.fill_all()
    favourites = next(a for a in menu.actions() if a.text() == "Favourites").menu()
    names = [a.text() for a in favourites.actions()]
    d.check("one saved since there", "Saved Since" in names, names[-5:])
    menu.deleteLater()
