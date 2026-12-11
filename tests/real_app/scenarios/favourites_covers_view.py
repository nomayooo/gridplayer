"""Manage Favourites as covers: a grid for each folder, a video's cover kept
shown in it, one without a cover by its name, a folder within a folder
shown as a folder and gone into with a click; the one the mouse rests on
shown moving in its tile, its cover back once the mouse has gone; one
picked, picked for the buttons; the list a click away."""


def scenario(d):
    from PyQt6.QtCore import QCoreApplication, QEvent, QPointF, Qt
    from PyQt6.QtGui import QColor, QFont, QImage, QMouseEvent, QPainter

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
        image = QImage(564, 800, QImage.Format.Format_RGB32)
        image.fill(QColor(colour))
        painter = QPainter(image)
        painter.setPen(QColor("white"))
        font = QFont()
        font.setPointSize(60)
        painter.setFont(font)
        painter.drawText(image.rect(), Qt.AlignmentFlag.AlignCenter, f"COVER\n{stem}")
        painter.end()
        image.save(str(folder / covers.cover_key(rule, stem)), "PNG")

    d.open(clips[0])
    a = d.wait_for_cell("a.mp4")

    def look(window):
        d.check("the Manage window", isinstance(window, ManageFavouritesDialog))
        d.check("shown as covers", window.views.currentWidget() is window.gallery)
        titles = window.gallery.titles()
        d.check("a grid for each folder", titles == ["Favourites", "Clips"], titles)
        clips_names = [
            window.gallery.grids[1].item(i).text()
            for i in range(window.gallery.grids[1].count())
        ]
        d.check(
            "the folder in it shown as a folder, first",
            clips_names[0] == "Phone",
            clips_names,
        )
        d.shot("covers", window)

        phone = window.gallery.grids[1].item(0)
        window.gallery.grids[1].itemClicked.emit(phone)
        d.wait_until(
            lambda: window.gallery.titles() == [f"Clips{FOLDER_SEPARATOR}Phone"],
            "gone into it",
        )
        d.shot("in_a_folder", window)
        window.gallery.back_button.click()
        d.check("out again", window.gallery.titles() == ["Favourites", "Clips"])

        clips_row = window.gallery.grids[1]
        clips_row.setCurrentRow(1)
        d.check("picked for the buttons", window.open_button.isEnabled())

        def picture(tile):
            return tile.icon().pixmap(window.gallery.tile_size).toImage()

        tile = clips_row.item(2)
        cover = picture(tile)
        spot = clips_row.visualItemRect(tile).center()
        QCoreApplication.sendEvent(
            clips_row.viewport(),
            QMouseEvent(
                QEvent.Type.MouseMove,
                QPointF(spot),
                Qt.MouseButton.NoButton,
                Qt.MouseButton.NoButton,
                Qt.KeyboardModifier.NoModifier,
            ),
        )
        d.check("not at once", window.gallery._moving_item is None)
        d.wait_until(
            lambda: window.gallery._moving_item is not None, "shown moving in its tile"
        )
        first = picture(tile)
        d.wait_until(lambda: picture(tile) != first, "and moving on")
        d.check("not its cover meanwhile", picture(tile) != cover)
        d.shot("hovered", window)

        QCoreApplication.sendEvent(clips_row.viewport(), QEvent(QEvent.Type.Leave))
        d.check("its cover back once gone", picture(tile) == cover)

        window.list_view_button.click()
        d.check("the list a click away", window.views.currentWidget() is window.tree)
        d.check(
            "the view kept",
            Settings().get("favourites/view") == FavouritesView.LIST,
        )
        window.covers_view_button.click()

    d.through_modal(lambda: d.act(a, "Manage Favourites"), "manage", look)
