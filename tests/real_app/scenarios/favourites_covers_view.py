"""Manage Favourites as covers: a grid for each folder, a video's cover kept
shown in it, one without a cover by its name; one picked shown moving in
the pane beside them, its cover under it, and picked for the buttons; the
list a click away."""


def scenario(d):
    from PyQt5.QtCore import Qt
    from PyQt5.QtGui import QColor, QFont, QImage, QPainter

    from gridplayer.dialogs.favourites import ManageFavouritesDialog
    from gridplayer.dialogs.favourites_gallery import FOLDER_SEPARATOR
    from gridplayer.models.cover_sources import CoverSource, CoverSources
    from gridplayer.models.favourites import (
        FavouriteFolder,
        Favourites,
        FavouriteVideo,
    )
    from gridplayer.params.static import FavouritesView
    from gridplayer.settings import Settings
    from gridplayer.utils import covers

    clips = d.media.clips
    shapes = d.media.shapes
    Settings().set(
        "favourites",
        Favourites(
            [
                FavouriteVideo(name="Square", path=shapes / "square.mp4"),
                FavouriteFolder(
                    name="Clips",
                    items=[
                        *(FavouriteVideo(name=f"Clip {p.stem}", path=p) for p in clips),
                        FavouriteFolder(
                            name="Phone",
                            items=[
                                FavouriteVideo(name="Phone", path=shapes / "phone.mp4")
                            ],
                        ),
                    ],
                ),
            ]
        ),
    )

    # covers kept for two of them, as ones found before; tall, as covers are
    Settings().set(
        "covers/sources",
        CoverSources(
            [CoverSource(search_url="http://127.0.0.1:9/?q=", selector="img")]
        ),
    )
    folder = covers.covers_dir()
    folder.mkdir(parents=True, exist_ok=True)
    rule = covers.rule_from_settings()
    for stem, colour in (("square", "#c0392b"), (clips[0].stem, "#2980b9")):
        image = QImage(564, 800, QImage.Format_RGB32)
        image.fill(QColor(colour))
        painter = QPainter(image)
        painter.setPen(QColor("white"))
        font = QFont()
        font.setPointSize(60)
        painter.setFont(font)
        painter.drawText(image.rect(), Qt.AlignCenter, f"COVER\n{stem}")
        painter.end()
        image.save(str(folder / covers.cover_key(rule, stem)), "PNG")

    d.open(clips[0])
    a = d.wait_for_cell("a.mp4")

    def look(window):
        d.check("the Manage window", isinstance(window, ManageFavouritesDialog))
        d.check("shown as covers", window.views.currentWidget() is window.covers_view)
        titles = window.gallery.titles()
        d.check(
            "a grid for each folder",
            titles == ["Favourites", "Clips", f"Clips{FOLDER_SEPARATOR}Phone"],
            titles,
        )
        d.shot("covers", window)

        clips_row = window.gallery.grids[1]
        clips_row.setCurrentRow(0)
        d.check("picked for the buttons", window.open_button.isEnabled())
        d.wait_until(lambda: window.pane.frame.isVisible(), "shown moving in the pane")
        d.check("its cover under it", window.pane.cover.pixmap() is not None)
        d.check(
            "as wide as the pane",
            window.pane.frame.pixmap().width() > 320,
            window.pane.frame.pixmap().width(),
        )
        d.shot("picked", window)

        window.list_view_button.click()
        d.check("the list a click away", window.views.currentWidget() is window.tree)
        d.check(
            "the view kept",
            Settings().get("favourites/view") == FavouritesView.LIST,
        )
        window.covers_view_button.click()

    d.through_modal(lambda: d.act(a, "Manage Favourites"), "manage", look)
