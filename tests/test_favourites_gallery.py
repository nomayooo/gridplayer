"""Manage Favourites as covers: a row for each folder, its videos' covers
in it, the one picked shown moving in a pane beside them, with its cover;
picked in the tree too, for the buttons; and the list a click away."""

from types import SimpleNamespace

import pytest
from PyQt5.QtCore import QCoreApplication, QSize, Qt
from PyQt5.QtGui import QColor

from gridplayer.dialogs import favourites as dialogs
from gridplayer.dialogs.favourites import ManageFavouritesDialog
from gridplayer.dialogs.favourites_gallery import (
    FOLDER_SEPARATOR,
    TILE_BACKGROUND,
    TILE_SIZE,
)
from gridplayer.models.favourites import FavouriteFolder, Favourites
from gridplayer.params.static import FavouritesSort, FavouritesView
from gridplayer.utils import covers
from gridplayer.utils.covers import CoverRule, cover_key
from tests.test_covers import RULE, _png
from tests.test_favourites import (
    _tree_item,
    _video,
    undated,  # noqa: F401 (autouse here too)
)
from tests.test_favourites_hover_preview import (  # noqa: F401 (fixture)
    _frame,
    previewer,
)


@pytest.fixture
def values(monkeypatch, undated):  # noqa: F811
    values = {
        "favourites/sort": FavouritesSort.OWN,
        "favourites/view": FavouritesView.COVERS,
    }
    monkeypatch.setattr(
        dialogs,
        "Settings",
        lambda: SimpleNamespace(get=values.get, set=values.__setitem__),
    )
    return values


@pytest.fixture
def rule(monkeypatch, tmp_path):
    folder = tmp_path / "covers"
    folder.mkdir()
    monkeypatch.setattr(covers, "covers_dir", lambda: folder)
    made = CoverRule(pattern=str(tmp_path), sources=RULE.sources)
    monkeypatch.setattr(covers, "rule_from_settings", lambda: made)
    return made


def _keep(rule, name, color="blue"):
    (covers.covers_dir() / cover_key(rule, name)).write_bytes(
        _png(color, size=(141, 200))
    )


@pytest.fixture
def films(tmp_path):
    made = {}
    for name in ("emma", "zoe", "sea", "deep"):
        path = tmp_path / f"{name}.mp4"
        path.write_bytes(b"video")
        made[name] = path
    return made


@pytest.fixture
def dialog(values, rule, films, previewer):  # noqa: F811
    _keep(rule, "emma")

    made = ManageFavouritesDialog(
        Favourites(
            [
                _video("Emma", path=films["emma"]),
                FavouriteFolder(
                    name="Party",
                    items=[
                        _video("Zoe", path=films["zoe"]),
                        FavouriteFolder(
                            name="Pool", items=[_video("Deep", path=films["deep"])]
                        ),
                    ],
                ),
                FavouriteFolder(
                    name="Holiday", items=[_video("Sea", path=films["sea"])]
                ),
                FavouriteFolder(name="Empty", items=[]),
            ]
        )
    )
    made.show()
    yield made
    made.stop_preview()
    made.reject()


def _settle():
    for _ in range(3):
        QCoreApplication.processEvents()


def _tile_names(row):
    return [row.item(i).text() for i in range(row.count())]


def _pick(dialog, row_index, tile_index=0):
    row = dialog.gallery.grids[row_index]
    row.setCurrentRow(tile_index)
    return row.item(tile_index)


def _tile_colour(tile) -> str:
    image = tile.icon().pixmap(TILE_SIZE).toImage()
    return image.pixelColor(image.width() // 2, image.height() // 2).name()


class TestTheRows:
    def test_shown_as_covers_by_default(self, dialog):
        assert dialog.views.currentWidget() is dialog.covers_view
        assert dialog.covers_view_button.isChecked()

    def test_one_for_each_folder_those_in_none_first(self, dialog):
        assert dialog.gallery.titles() == [
            "Favourites",
            "Party",
            f"Party{FOLDER_SEPARATOR}Pool",
            "Holiday",
            "Empty",
        ]

    def test_each_folder_s_own_videos_in_it(self, dialog):
        assert [_tile_names(row) for row in dialog.gallery.grids] == [
            ["Emma"],
            ["Zoe"],
            ["Deep"],
            ["Sea"],
        ]

    def test_a_cover_kept_shown(self, dialog):
        emma = dialog.gallery.grids[0].item(0)

        assert _tile_colour(emma) == QColor("blue").name()

    def test_one_without_one_shown_by_its_name(self, dialog):
        zoe = dialog.gallery.grids[1].item(0)

        assert _tile_colour(zoe) == TILE_BACKGROUND.name()

    def test_no_row_of_those_in_none_where_there_are_none(
        self,
        values,
        rule,
        films,
        previewer,  # noqa: F811
    ):
        made = ManageFavouritesDialog(
            Favourites(
                [
                    FavouriteFolder(
                        name="Party", items=[_video("Zoe", path=films["zoe"])]
                    )
                ]
            )
        )

        assert made.gallery.titles() == ["Party"]

    def test_none_for_a_folder_of_only_folders(
        self,
        values,
        rule,
        films,
        previewer,  # noqa: F811
    ):
        made = ManageFavouritesDialog(
            Favourites(
                [
                    FavouriteFolder(
                        name="Films",
                        items=[
                            FavouriteFolder(
                                name="Pool", items=[_video("Deep", path=films["deep"])]
                            ),
                            FavouriteFolder(name="Empty", items=[]),
                        ],
                    )
                ]
            )
        )

        sep = FOLDER_SEPARATOR
        # Films holds only folders: no heading; an empty one keeps its own
        assert made.gallery.titles() == [f"Films{sep}Pool", f"Films{sep}Empty"]

    def test_picking_such_a_folder_in_the_list_is_no_trouble(
        self,
        values,
        rule,
        films,
        previewer,  # noqa: F811
    ):
        made = ManageFavouritesDialog(
            Favourites(
                [
                    FavouriteFolder(
                        name="Films",
                        items=[
                            FavouriteFolder(
                                name="Pool", items=[_video("Deep", path=films["deep"])]
                            )
                        ],
                    )
                ]
            )
        )
        films_item = made.tree.topLevelItem(0)

        made.tree.setCurrentItem(films_item)
        films_item.setSelected(True)

        assert made.gallery.title_of(films_item) is None


class TestPicked:
    def test_picked_in_the_tree(self, dialog):
        _pick(dialog, 1)

        assert dialog.tree.selectedItems() == [_tree_item(dialog, 1, 0)]
        assert dialog.open_button.isEnabled()
        assert dialog.rename_button.isEnabled()

    def test_only_one_across_the_rows(self, dialog):
        _pick(dialog, 1)
        _pick(dialog, 3)

        assert not dialog.gallery.grids[1].selectedItems()
        assert dialog.tree.selectedItems() == [_tree_item(dialog, 2, 0)]

    def test_shown_moving_in_the_pane(self, dialog, previewer, films):  # noqa: F811
        _pick(dialog, 1)

        assert previewer.played == [films["zoe"]]
        assert dialog.pane.title.text() == "Zoe"

        previewer.frame.emit(_frame(320, 180))

        assert dialog.pane.frame.isVisible()
        assert not dialog._preview.isVisible()

    def test_as_big_as_the_pane(self, dialog, previewer):  # noqa: F811
        _pick(dialog, 1)

        assert previewer.sizes == [dialog.pane.frame_width]

    def test_its_cover_in_the_pane(self, dialog):
        _pick(dialog, 0)

        assert dialog.pane._cover_picture is not None
        assert not dialog.pane.note.isVisible()

    def test_none_said_without_one(self, dialog):
        _pick(dialog, 1)

        assert dialog.pane._cover_picture is None
        assert dialog.pane.note.text() == "No cover yet."

    def test_another_stops_the_one_before(self, dialog, previewer, films):  # noqa: F811
        _pick(dialog, 1)
        _pick(dialog, 3)

        assert previewer.stopped >= 1
        assert previewer.played[-1] == films["sea"]

    def test_a_file_gone_not_played(self, dialog, previewer, films):  # noqa: F811
        films["zoe"].unlink()

        _pick(dialog, 1)

        assert previewer.played == []
        assert "not there" in dialog.pane.details.text()

    def test_a_folder_by_its_title(self, dialog, previewer):  # noqa: F811
        dialog.gallery.title_of(_tree_item(dialog, 1)).click()

        assert dialog.tree.selectedItems() == [_tree_item(dialog, 1)]
        assert dialog.pane.title.text() == "Party"
        assert "2 videos" in dialog.pane.details.text()
        assert previewer.played == []

    def test_opened_by_a_double_click(self, dialog, films):
        asked = []
        dialog.open_requested.connect(lambda here, apart: asked.append(here))
        row = dialog.gallery.grids[1]

        row.itemDoubleClicked.emit(row.item(0))

        assert [video.path for video in asked[0]] == [films["zoe"]]

    def test_picked_in_the_list_shown_here(self, dialog):
        dialog.show_view(FavouritesView.LIST)
        dialog.tree.setCurrentItem(_tree_item(dialog, 2, 0))

        dialog.show_view(FavouritesView.COVERS)

        assert dialog.gallery.grids[3].selectedItems()
        assert dialog.pane.title.text() == "Sea"


class TestChanged:
    def test_one_removed_gone(self, dialog):
        _pick(dialog, 3)

        dialog.remove_selected()
        _settle()

        assert [_tile_names(row) for row in dialog.gallery.grids] == [
            ["Emma"],
            ["Zoe"],
            ["Deep"],
        ]

    def test_a_folder_made_shown(self, dialog, monkeypatch):
        monkeypatch.setattr(dialogs, "_new_folder_name", lambda parent: "New")

        dialog.new_folder()
        _settle()

        assert "New" in dialog.gallery.titles()

    def test_renamed_asked_for(self, dialog, monkeypatch):
        monkeypatch.setattr(
            dialogs.QCustomTextInput,
            "get_text",
            staticmethod(lambda parent, title, initial: "Zoe 2"),
        )
        _pick(dialog, 1)

        dialog.rename_selected()
        _settle()

        assert _tree_item(dialog, 1, 0).text(0) == "Zoe 2"
        assert _tile_names(dialog.gallery.grids[1]) == ["Zoe 2"]

    def test_moved_into_another_folder(self, dialog):
        _pick(dialog, 3)

        dialog.move_into(dialog._moved_ones(), _tree_item(dialog, 1))
        _settle()

        assert _tile_names(dialog.gallery.grids[1]) == ["Zoe", "Sea"]
        assert dialog.gallery.grids[1].selectedItems()

    def test_a_cover_found_shown(self, dialog, rule):
        _pick(dialog, 1)
        _keep(rule, "zoe", "green")

        dialog.covers.progressed.emit()

        assert _tile_colour(dialog.gallery.grids[1].item(0)) == QColor("green").name()
        assert dialog.pane._cover_picture is not None


class TestTheView:
    def test_the_list_a_click_away(self, dialog, values):
        dialog.list_view_button.click()

        assert dialog.views.currentWidget() is dialog.tree
        assert values["favourites/view"] == FavouritesView.LIST

    def test_shown_as_left(self, values, rule, films, previewer):  # noqa: F811
        values["favourites/view"] = FavouritesView.LIST

        made = ManageFavouritesDialog(Favourites([_video("Emma", path=films["emma"])]))

        assert made.views.currentWidget() is made.tree
        assert made.list_view_button.isChecked()

    def test_the_list_s_preview_by_the_mouse_again(self, dialog, previewer):  # noqa: F811
        dialog.list_view_button.click()

        dialog._hovered(_tree_item(dialog, 0))
        dialog._preview_timer.timeout.emit()
        previewer.frame.emit(_frame())

        assert dialog._preview.isVisible()
        assert not dialog.pane.frame.isVisible()


class TestFitted:
    """The whole of a cover fitted in its tile, in the middle, whatever
    its shape; nothing cut off."""

    @staticmethod
    def _striped(width, height):
        """Red, green in the middle third, red."""

        from PyQt5.QtGui import QImage, QPainter

        image = QImage(width, height, QImage.Format_RGB32)
        image.fill(QColor("red"))
        painter = QPainter(image)
        painter.fillRect(width // 3, 0, width // 3, height, QColor("green"))
        painter.end()
        return image

    def test_a_wide_one_whole_across(self):
        from gridplayer.dialogs.favourites_gallery import tile_picture

        picture = tile_picture(self._striped(600, 200), "x", TILE_SIZE).toImage()
        w, middle = picture.width() - 1, picture.height() // 2

        # its edges kept, red both sides; dark above and below it
        assert picture.pixelColor(1, middle).name() == QColor("red").name()
        assert picture.pixelColor(w - 1, middle).name() == QColor("red").name()
        assert picture.pixelColor(w // 2, middle).name() == QColor("green").name()
        assert picture.pixelColor(1, 1).name() == TILE_BACKGROUND.name()

    def test_a_tall_one_whole_down(self):
        from PyQt5.QtGui import QImage

        from gridplayer.dialogs.favourites_gallery import tile_picture

        image = QImage(141, 200, QImage.Format_RGB32)
        image.fill(QColor("blue"))

        picture = tile_picture(image, "x", TILE_SIZE).toImage()
        w, h = picture.width() - 1, picture.height() - 1

        # top to bottom in the middle; dark at the sides
        assert picture.pixelColor(w // 2, 1).name() == QColor("blue").name()
        assert picture.pixelColor(w // 2, h - 1).name() == QColor("blue").name()
        assert picture.pixelColor(1, h // 2).name() == TILE_BACKGROUND.name()
        assert picture.pixelColor(w - 1, h // 2).name() == TILE_BACKGROUND.name()

    def test_one_shaped_as_the_tile_fills_it(self):
        from PyQt5.QtGui import QImage

        from gridplayer.dialogs.favourites_gallery import tile_picture

        image = QImage(TILE_SIZE * 3, QImage.Format_RGB32)
        image.fill(QColor("blue"))

        picture = tile_picture(image, "x", TILE_SIZE).toImage()

        assert picture.pixelColor(0, 0).name() == QColor("blue").name()


class TestTheGrid:
    """Each cover as big as set at the top, 321 by 214 to begin with, as
    many across as the width has room for; every row of a folder shown,
    only the gallery scrolled."""

    @staticmethod
    def _size_picked(dialog, width, height):
        from PyQt5.QtTest import QTest

        dialog.cover_width_box.setValue(width)
        dialog.cover_height_box.setValue(height)
        QTest.qWait(dialog._cover_size_timer.interval() + 100)
        _settle()

    @pytest.fixture
    def many(self, values, rule, films, previewer):  # noqa: F811
        made = ManageFavouritesDialog(
            Favourites(
                [
                    FavouriteFolder(
                        name="Lots",
                        items=[
                            _video(f"Film {i}", path=films["zoe"]) for i in range(11)
                        ],
                    ),
                    FavouriteFolder(
                        name="Few", items=[_video("Sea", path=films["sea"])]
                    ),
                ]
            )
        )
        made.show()
        made.resize(1900, 900)
        made.covers_view.setSizes([1900 - 360, 360])
        _settle()
        made.gallery.lay_out()
        yield made
        made.reject()

    def test_so_many_across(self, many):
        gallery = many.gallery
        grid = gallery.grids[0]
        room = gallery.scroll.viewport().width()

        assert gallery.across == 4
        assert 4 * grid.gridSize().width() <= room
        assert 5 * grid.gridSize().width() > room - 40

    def test_bigger_fewer_across(self, many):
        self._size_picked(many, 600, 400)
        lots = many.gallery.grids[0]

        assert many.gallery.tile_size == QSize(600, 400)

        tops = {lots.visualItemRect(lots.item(i)).top() for i in range(lots.count())}
        lefts = {lots.visualItemRect(lots.item(i)).left() for i in range(lots.count())}

        # eleven, two across: six rows
        assert len(lefts) == 2
        assert len(tops) == 6
        assert lots.height() == 6 * lots.gridSize().height() + 2 * lots.frameWidth()

    def test_as_many_across_as_fit(self, many):
        _settle()
        lots = many.gallery.grids[0]

        lefts = {lots.visualItemRect(lots.item(i)).left() for i in range(lots.count())}

        assert len(lefts) == 4

    def test_as_big_as_set(self, values, rule, films, previewer):  # noqa: F811
        values["favourites/cover_width"] = 200
        values["favourites/cover_height"] = 300

        made = ManageFavouritesDialog(Favourites([_video("Emma", path=films["emma"])]))

        assert made.gallery.tile_size == QSize(200, 300)
        grid = made.gallery.grids[0]
        assert grid.iconSize() == QSize(200, 300)
        assert grid.item(0).icon().availableSizes() == [QSize(200, 300)]

    def test_321_by_214(self, many):
        assert many.gallery.tile_size == QSize(321, 214)

    def test_fewer_across_where_narrow(self, many):
        many.covers_view.setSizes([800, 1100])
        _settle()
        many.gallery.lay_out()

        assert 1 <= many.gallery.across < 4
        grid = many.gallery.grids[0]
        assert many.gallery.across * grid.gridSize().width() <= (
            many.gallery.scroll.viewport().width()
        )

    def test_opens_big_enough_for_four_across(self, values, rule, films, previewer):  # noqa: F811
        from PyQt5.QtWidgets import QApplication

        made = ManageFavouritesDialog(Favourites([_video("Emma", path=films["emma"])]))
        area = QApplication.primaryScreen().availableGeometry()

        wanted = made.gallery.width_for(4)
        assert made.width() >= min(wanted, area.width() * 95 // 100)
        assert made.width() <= max(1100, area.width())

    @pytest.fixture
    def big_screen(self, monkeypatch):
        """A screen as big as most, the test one being smaller than the
        dialog can be."""

        from PyQt5.QtCore import QRect

        screen = SimpleNamespace(availableGeometry=lambda: QRect(0, 0, 1920, 1080))
        monkeypatch.setattr(ManageFavouritesDialog, "screen", lambda _self: screen)

    def test_size_kept_on_closing(self, values, rule, films, previewer, big_screen):  # noqa: F811
        made = ManageFavouritesDialog(Favourites([_video("Emma", path=films["emma"])]))
        made.show()
        made.resize(1000, 700)
        made.covers_view.setSizes([750, 250])
        _settle()

        made.reject()

        assert values["favourites/window_width"] == 1000
        assert values["favourites/window_height"] == 700
        assert values["favourites/pane_width"] == made.covers_view.sizes()[1]
        assert abs(values["favourites/pane_width"] - 250) <= 10

    def test_kept_on_ok_too(self, values, rule, films, previewer, big_screen):  # noqa: F811
        made = ManageFavouritesDialog(Favourites([_video("Emma", path=films["emma"])]))
        made.show()
        made.resize(1010, 710)
        _settle()

        made.accept()

        assert values["favourites/window_width"] == 1010

    def test_reopened_as_left(self, values, rule, films, previewer, big_screen):  # noqa: F811
        values["favourites/window_width"] = 1000
        values["favourites/window_height"] = 700
        values["favourites/pane_width"] = 250

        made = ManageFavouritesDialog(Favourites([_video("Emma", path=films["emma"])]))
        made.show()
        _settle()

        assert (made.width(), made.height()) == (1000, 700)
        assert abs(made.covers_view.sizes()[1] - 250) <= 10
        made.reject()

    def test_no_bigger_than_the_screen(
        self,
        values,
        rule,
        films,
        previewer,  # noqa: F811
        big_screen,
    ):
        values["favourites/window_width"] = 9000
        values["favourites/window_height"] = 9000
        values["favourites/pane_width"] = 8000

        made = ManageFavouritesDialog(Favourites([_video("Emma", path=films["emma"])]))

        assert made.width() <= 1920
        assert made.height() <= 1080
        assert made.covers_view.sizes()[0] > 0

    def test_every_row_shown_none_scrolled_within(self, many):
        _settle()
        lots = many.gallery.grids[0]

        # eleven, four across: three rows
        assert many.gallery.across == 4
        assert lots.height() == 3 * lots.gridSize().height() + 2 * lots.frameWidth()
        assert lots.verticalScrollBar().maximum() == 0
        assert lots.verticalScrollBarPolicy() == Qt.ScrollBarAlwaysOff

    def test_the_gallery_scrolled_to_one_picked(self, many):
        many.resize(many.width(), 400)
        _settle()

        _pick(many, 0, 10)
        _settle()

        assert many.gallery.scroll.verticalScrollBar().value() > 0

    def test_no_more_rows_than_it_has(self, many):
        few = many.gallery.grids[1]

        assert few.height() == few.gridSize().height() + 2 * few.frameWidth()

    def test_set_and_kept(self, many, values):
        self._size_picked(many, 250, 150)

        assert (
            values["favourites/cover_width"],
            values["favourites/cover_height"],
        ) == (
            250,
            150,
        )
        assert many.gallery.tile_size == QSize(250, 150)
        assert many.gallery.grids[0].item(0).icon().availableSizes() == [
            QSize(250, 150)
        ]

    def test_drawn_again_only_once_stopped(self, many):
        many.cover_width_box.setValue(300)

        assert many.gallery.tile_size == QSize(321, 214)
        assert many._cover_size_timer.isActive()

    def test_as_left(self, values, rule, films, previewer):  # noqa: F811
        values["favourites/cover_width"] = 250
        values["favourites/cover_height"] = 150

        made = ManageFavouritesDialog(Favourites([_video("Emma", path=films["emma"])]))

        assert made.cover_width_box.value() == 250
        assert made.cover_height_box.value() == 150
        assert made.gallery.tile_size == QSize(250, 150)

    def test_only_with_the_covers(self, many):
        many.show_view(FavouritesView.LIST)

        assert not many.cover_width_box.isVisible()
        assert not many.cover_height_box.isVisible()

        many.show_view(FavouritesView.COVERS)

        assert many.cover_width_box.isVisible()
        assert many.cover_height_box.isVisible()
