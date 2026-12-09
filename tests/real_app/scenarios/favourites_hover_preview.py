"""A favourite shown moving in Manage Favourites: the mouse rested on its
row, a box by it shows its frames as they come, a few places of it, and
its cover, kept, to the right, as tall; gone as the mouse leaves."""


def scenario(d):
    from PyQt6.QtCore import QEvent
    from PyQt6.QtGui import QColor, QImage

    from gridplayer.dialogs.favourites import ManageFavouritesDialog
    from gridplayer.models.cover_sources import CoverSource, CoverSources
    from gridplayer.models.favourites import Favourites, FavouriteVideo
    from gridplayer.params.static import FavouritesView
    from gridplayer.settings import Settings
    from gridplayer.utils import covers

    clip = d.media.clips[0]
    Settings().set("favourites", Favourites([FavouriteVideo(name="Clip", path=clip)]))
    # the list's preview, by the mouse; the covers' is in their pane
    Settings().set("favourites/view", FavouritesView.LIST)

    # a cover kept for it, as one found before; tall, as a cover is
    Settings().set(
        "covers/sources",
        CoverSources(
            [CoverSource(search_url="http://127.0.0.1:9/?q=", selector="img")]
        ),
    )
    image = QImage(150, 210, QImage.Format.Format_RGB32)
    image.fill(QColor("orange"))
    folder = covers.covers_dir()
    folder.mkdir(parents=True, exist_ok=True)
    image.save(
        str(folder / covers.cover_key(covers.rule_from_settings(), clip.stem)), "PNG"
    )

    d.open(clip)
    a = d.wait_for_cell("a.mp4")

    def look(window):
        d.check("the Manage window", isinstance(window, ManageFavouritesDialog))
        row = window.tree.topLevelItem(0)

        window._hovered(row)
        d.wait_until(lambda: window._preview.isVisible(), "shown moving by its row")

        frames = []
        window._previewer.frame.connect(lambda image: frames.append(image))
        d.wait_until(lambda: len(frames) >= 20, "its frames coming")
        most = Settings().get("favourites/preview_size")
        d.check(
            "no bigger than set, as it is shaped",
            frames[-1].width() <= most and frames[-1].height() <= most,
            (frames[-1].width(), frames[-1].height()),
        )
        box = window._preview
        d.wait_until(lambda: box.cover.isVisible(), "its cover beside it")
        d.check(
            "to the right, as tall",
            box.cover.x() >= box.frame.x() + box.frame.width()
            and box.cover.height() == box.frame.height(),
            (box.frame.geometry().getRect(), box.cover.geometry().getRect()),
        )
        d.shot("hovered", window._preview)

        window.eventFilter(window.tree.viewport(), QEvent(QEvent.Type.Leave))
        d.check("gone as the mouse leaves", not window._preview.isVisible())

    d.through_modal(lambda: d.act(a, "Manage Favourites"), "manage", look)
