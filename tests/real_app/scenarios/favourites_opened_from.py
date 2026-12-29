"""A favourites folder within another opened into an empty window: Add All to
Favourites starts at that folder, and OK saves its videos over themselves,
each where it is now. A window told by another where its videos are from
starts there too."""


def scenario(d):
    from gridplayer.models.favourites import (
        FavouriteFolder,
        Favourites,
        FavouriteVideo,
    )
    from gridplayer.models.moved_cells import MovedCell, MovedCells
    from gridplayer.models.video import Video, VideoBlockMime
    from gridplayer.settings import Settings

    a_clip, b_clip = d.media.clips[:2]
    Settings().set(
        "favourites",
        Favourites(
            [
                FavouriteFolder(
                    name="Sets",
                    items=[
                        FavouriteFolder(name="Empty"),
                        FavouriteFolder(
                            name="Mine",
                            items=[
                                FavouriteVideo(name="A", path=a_clip, position=1_000),
                                FavouriteVideo(name="B", path=b_clip, position=1_000),
                            ],
                        ),
                    ],
                )
            ]
        ),
    )

    d.ctx.commands.open_favourites_folder((0, 1))
    d.wait_until(
        lambda: len(d.cells) == 2 and all(c.is_playable for c in d.cells), "opened"
    )
    a = d.cells[0]
    d.run(a, "active", "seek", 12_000)
    d.wait_until(lambda: abs(a.time - 12_000) < 1_000, "a at 12s")

    def save_over(window):
        d.check("the folder opened offered", window.selected_folder == (0, 1))
        window.accept()

    d.through_modal(lambda: d.act(a, "Add All to Favourites"), "add all", save_over)

    kept = Settings().get("favourites")
    items = kept.items_at((0, 1))
    d.check("saved over themselves", [i.name for i in items] == ["A", "B"])
    d.check("a where it is now", items[0].position > 11_000, items[0].position)
    d.check("nothing at the top", len(kept.root) == 1)

    # as the new window takes in what another opened there
    moved = d.out / "moved.json"
    cell = VideoBlockMime(id="x", video=Video(uri=a_clip))
    moved.write_text(
        MovedCells(
            cells=[MovedCell(cell=cell)], favourites_folder=["Sets", "Empty"]
        ).model_dump_json()
    )
    d.ctx.commands.open_moved_cells(moved)
    d.wait_until(lambda: len(d.cells) == 3, "taken in")

    def look(window):
        d.check("the one it was told offered", window.selected_folder == (0, 0))
        window.reject()

    d.through_modal(lambda: d.act(a, "Add All to Favourites"), "add all", look)
