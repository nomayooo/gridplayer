"""Manage Favourites as covers: a row for each folder, its videos' covers
in it, the one the mouse rests on shown moving in its tile; picked in the
tree too, for the buttons; and the list a click away."""

from pathlib import Path
from types import SimpleNamespace

import pytest
from PyQt6.QtCore import QCoreApplication, QEvent, QPoint, QPointF, QSize, Qt
from PyQt6.QtGui import QColor, QMouseEvent
from PyQt6.QtWidgets import QApplication, QLabel

from gridplayer.dialogs import favourites as dialogs
from gridplayer.dialogs.favourites import ManageFavouritesDialog
from gridplayer.dialogs.favourites_gallery import (
    FOLDER_SEPARATOR,
    TILE_BACKGROUND,
    TILE_SIZE,
)
from gridplayer.models.favourites import FavouriteFolder, Favourites
from gridplayer.params import theme
from gridplayer.params.static import ColorScheme, FavouritesSort, FavouritesView
from gridplayer.utils import covers, darkmode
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
                FavouriteFolder(name="Party", items=[_video("Zoe", path=films["zoe"])]),
                FavouriteFolder(
                    name="Holiday", items=[_video("Sea", path=films["sea"])]
                ),
                FavouriteFolder(
                    name="Trips",
                    items=[
                        FavouriteFolder(
                            name="Pool", items=[_video("Deep", path=films["deep"])]
                        ),
                    ],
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
        assert dialog.views.currentWidget() is dialog.gallery
        assert dialog.covers_view_button.isChecked()

    def test_one_for_each_folder_those_in_none_first(self, dialog):
        assert dialog.gallery.titles() == [
            "Favourites",
            "Party",
            "Holiday",
            "Trips",
            "Empty",
        ]

    def test_each_folder_s_own_videos_in_it(self, dialog):
        assert [_tile_names(row) for row in dialog.gallery.grids] == [
            ["Emma"],
            ["Zoe"],
            ["Sea"],
            ["Pool"],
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


def _folders(values, films):
    return ManageFavouritesDialog(
        Favourites(
            [
                FavouriteFolder(
                    name="Films",
                    items=[
                        FavouriteFolder(
                            name="Pool",
                            items=[
                                _video("Deep", path=films["deep"]),
                                FavouriteFolder(
                                    name="Night",
                                    items=[_video("Zoe", path=films["zoe"])],
                                ),
                            ],
                        ),
                        _video("Sea", path=films["sea"]),
                        FavouriteFolder(name="Empty", items=[]),
                    ],
                )
            ]
        )
    )


class TestFolders:
    """A folder in a folder shown as a folder, the covers in it on it; gone
    into with a click, its videos shown there, and out again."""

    @pytest.fixture
    def made(self, values, rule, films, previewer):  # noqa: F811
        made = _folders(values, films)
        made.show()
        yield made
        made.stop_preview()
        made.reject()

    def test_shown_as_folders_their_videos_not(self, made):
        assert made.gallery.titles() == ["Films"]
        # folders first, as a file manager has them
        assert _tile_names(made.gallery.grids[0]) == ["Pool", "Empty", "Sea"]

    def test_counted(self, made):
        band = made.gallery.title_of(made.tree.topLevelItem(0)).parent()
        texts = [label.text() for label in band.findChildren(QLabel)]

        assert "2 folders, 1 video" in texts

    def test_drawn_as_a_folder(self, made):
        from gridplayer.dialogs.favourites_gallery import FOLDER_FRONT

        pool = made.gallery.grids[0].item(0)

        assert _tile_colour(pool) != TILE_BACKGROUND.name()
        image = pool.icon().pixmap(TILE_SIZE).toImage()
        assert image.pixelColor(image.width() // 2, image.height() - 4).name() == (
            FOLDER_FRONT.name()
        )

    def test_yellow_as_on_windows(self):
        from gridplayer.dialogs.favourites_gallery import FOLDER_BACK, FOLDER_FRONT

        for colour in (FOLDER_BACK, FOLDER_FRONT):
            # warm: much more red and green than blue
            assert colour.red() > 200
            assert colour.green() > 150
            assert colour.blue() < 120

        # the back darker than the front
        assert FOLDER_BACK.lightness() < FOLDER_FRONT.lightness()

    def test_the_covers_in_it_on_it(self, made, rule):
        _keep(rule, "deep", "green")
        made.covers.progressed.emit()

        pool = made.gallery.grids[0].item(0)
        image = pool.icon().pixmap(TILE_SIZE).toImage()
        colours = {
            image.pixelColor(x, y).name()
            for x in range(0, image.width(), 4)
            for y in range(0, image.height(), 4)
        }

        assert QColor("green").name() in colours

    def test_gone_into_with_a_click(self, made):
        grid = made.gallery.grids[0]

        grid.itemClicked.emit(grid.item(0))
        _settle()

        assert made.gallery.folder is made.tree.topLevelItem(0).child(0)
        assert made.gallery.titles() == [f"Films{FOLDER_SEPARATOR}Pool"]
        assert _tile_names(made.gallery.grids[0]) == ["Night", "Deep"]

    def test_picked_for_the_buttons_going_in(self, made):
        grid = made.gallery.grids[0]

        grid.setCurrentRow(0)
        grid.itemClicked.emit(grid.item(0))
        _settle()

        pool = made.tree.topLevelItem(0).child(0)
        assert made.tree.selectedItems() == [pool]
        assert made.gallery.title_of(pool).isChecked()

    def test_and_further_in(self, made):
        pool = made.tree.topLevelItem(0).child(0)
        made.gallery.enter(pool)

        grid = made.gallery.grids[0]
        grid.itemClicked.emit(grid.item(0))
        _settle()

        assert made.gallery.titles() == [
            FOLDER_SEPARATOR.join(["Films", "Pool", "Night"])
        ]
        assert _tile_names(made.gallery.grids[0]) == ["Zoe"]

    def test_back_out(self, made):
        pool = made.tree.topLevelItem(0).child(0)
        made.gallery.enter(pool)
        made.gallery.enter(pool.child(1))

        made.gallery.back_button.click()
        assert made.gallery.folder is pool

        made.gallery.back_button.click()
        assert made.gallery.folder is None
        assert made.gallery.titles() == ["Films"]

    def test_back_where_it_came_from(self, made):
        night = made.tree.topLevelItem(0).child(0).child(1)
        made.gallery.enter(night)

        made.gallery.go_back()
        assert made.gallery.folder is None

    def test_back_up_with_nothing_before(self, made):
        pool = made.tree.topLevelItem(0).child(0)
        made.gallery.enter(pool.child(1))
        made.gallery._back.clear()

        made.gallery.go_back()
        assert made.gallery.folder is pool

        # Films has a row of its own at the top
        made.gallery.go_back()
        assert made.gallery.folder is None

    def test_forward_again(self, made):
        pool = made.tree.topLevelItem(0).child(0)
        night = pool.child(1)
        made.gallery.enter(pool)
        made.gallery.enter(night)

        made.gallery.go_back()
        made.gallery.go_back()
        assert made.gallery.folder is None
        assert made.gallery.can_go_forward

        made.gallery.go_forward()
        assert made.gallery.folder is pool
        made.gallery.go_forward()
        assert made.gallery.folder is night
        assert not made.gallery.can_go_forward

        # nothing further
        made.gallery.go_forward()
        assert made.gallery.folder is night

    def test_forward_forgotten_once_gone_elsewhere(self, made):
        pool = made.tree.topLevelItem(0).child(0)
        made.gallery.enter(pool)
        made.gallery.go_back()

        made.gallery.enter(pool.child(1))

        assert not made.gallery.can_go_forward

    def test_a_folder_gone_skipped(self, made):
        films = made.tree.topLevelItem(0)
        pool = films.child(0)
        made.gallery.enter(pool)
        made.gallery.go_back()
        films.removeChild(pool)

        made.gallery.go_forward()

        assert made.gallery.folder is None

    @pytest.mark.parametrize(
        ("button", "after"),
        [(Qt.MouseButton.BackButton, None), (Qt.MouseButton.ForwardButton, "pool")],
    )
    def test_the_mouse_buttons(self, made, button, after):
        pool = made.tree.topLevelItem(0).child(0)
        made.gallery.enter(pool)
        if button == Qt.MouseButton.ForwardButton:
            made.gallery.go_back()
        _settle()

        grid = made.gallery.grids[0]
        press = QMouseEvent(
            QEvent.Type.MouseButtonPress,
            QPointF(5, 5),
            button,
            button,
            Qt.KeyboardModifier.NoModifier,
        )
        QApplication.sendEvent(grid.viewport(), press)

        assert made.gallery.folder is (pool if after else None)

    def test_the_mouse_buttons_only_while_shown(self, made):
        pool = made.tree.topLevelItem(0).child(0)
        made.gallery.enter(pool)
        made.gallery.hide()

        grid = made.gallery.grids[0]
        press = QMouseEvent(
            QEvent.Type.MouseButtonPress,
            QPointF(5, 5),
            Qt.MouseButton.BackButton,
            Qt.MouseButton.BackButton,
            Qt.KeyboardModifier.NoModifier,
        )
        QApplication.sendEvent(grid.viewport(), press)

        assert made.gallery.folder is pool

    def test_back_where_the_top_was_scrolled_to(self, made, monkeypatch):
        bar = made.gallery.scroll.verticalScrollBar()
        monkeypatch.setattr(bar, "value", lambda: 37)
        set_to = []
        monkeypatch.setattr(bar, "setValue", set_to.append)

        made.gallery.enter(made.tree.topLevelItem(0).child(0))
        assert set_to[-1] == 0

        made.gallery.go_up()
        assert set_to[-1] == 37

    def test_back_and_forward_where_each_was_scrolled_to(self, made, monkeypatch):
        bar = made.gallery.scroll.verticalScrollBar()
        at = {"value": 0}
        monkeypatch.setattr(bar, "value", lambda: at["value"])
        monkeypatch.setattr(bar, "setValue", lambda value: at.update(value=value))
        pool = made.tree.topLevelItem(0).child(0)

        at["value"] = 37
        made.gallery.enter(pool)
        assert at["value"] == 0
        at["value"] = 120
        made.gallery.enter(pool.child(1))
        assert at["value"] == 0
        at["value"] = 55

        made.gallery.go_back()
        assert made.gallery.folder is pool
        assert at["value"] == 120

        made.gallery.go_back()
        assert at["value"] == 37

        made.gallery.go_forward()
        assert at["value"] == 120
        made.gallery.go_forward()
        assert at["value"] == 55

    def test_scrolled_back_further_than_the_rows_before_reached(self, values, films):
        many = [_video(f"More {n}", path=films["sea"]) for n in range(40)]
        made = ManageFavouritesDialog(
            Favourites(
                [
                    FavouriteFolder(
                        name="Films",
                        items=[
                            FavouriteFolder(
                                name="Pool", items=[_video("Deep", path=films["deep"])]
                            ),
                            *many,
                        ],
                    )
                ]
            )
        )
        made.show()
        _settle()
        bar = made.gallery.scroll.verticalScrollBar()
        far = bar.maximum()
        assert far > 0
        bar.setValue(far)

        # a short folder: the bar reaches less far there
        made.gallery.enter(made.tree.topLevelItem(0).child(0))
        _settle()
        assert bar.maximum() < far

        made.gallery.go_back()

        assert bar.value() == far
        made.reject()

    def test_no_back_at_the_top(self, made):
        assert made.gallery.back_button is None

    def test_a_double_click_on_one_opens_nothing(self, made):
        asked = []
        made.open_requested.connect(lambda here, apart: asked.append(here))
        grid = made.gallery.grids[0]

        grid.itemDoubleClicked.emit(grid.item(0))

        assert asked == []

    def test_not_played_under_the_mouse(self, made, previewer):  # noqa: F811
        _hover(made, 0, 0)

        assert not made._preview_timer.isActive()

    def test_the_videos_in_it_played(self, made, previewer, films):  # noqa: F811
        made.gallery.enter(made.tree.topLevelItem(0).child(0))
        _settle()

        _hover(made, 0, 1)
        made._preview_timer.timeout.emit()

        assert previewer.played == [films["deep"]]

    def test_back_at_the_top_once_it_is_gone(self, made):
        films_item = made.tree.topLevelItem(0)
        made.gallery.enter(films_item.child(0))

        films_item.removeChild(films_item.child(0))
        _settle()

        assert made.gallery.folder is None
        assert _tile_names(made.gallery.grids[0]) == ["Empty", "Sea"]

    def test_kept_in_it_as_the_tree_changes(self, made, monkeypatch):
        pool = made.tree.topLevelItem(0).child(0)
        made.gallery.enter(pool)

        pool.child(0).setText(0, "Deeper")
        _settle()

        assert made.gallery.folder is pool
        assert _tile_names(made.gallery.grids[0]) == ["Night", "Deeper"]


class TestTheNames:
    def test_no_tooltip(self, dialog):
        assert not dialog.gallery.grids[0].item(0).toolTip()

    def test_bigger_than_the_window_s(self, dialog):
        grid = dialog.gallery.grids[0]

        assert grid.font().pointSizeF() == pytest.approx(
            dialog.font().pointSizeF() * 1.2, abs=0.05
        )

    def test_room_for_them(self, dialog):
        grid = dialog.gallery.grids[0]

        assert grid.gridSize().height() - grid.iconSize().height() >= (
            grid.fontMetrics().height()
        )


class TestPicked:
    def test_picked_in_the_tree(self, dialog):
        _pick(dialog, 1)

        assert dialog.tree.selectedItems() == [_tree_item(dialog, 1, 0)]
        assert dialog.open_button.isEnabled()
        assert dialog.rename_button.isEnabled()

    def test_only_one_across_the_rows(self, dialog):
        _pick(dialog, 1)
        _pick(dialog, 2)

        assert not dialog.gallery.grids[1].selectedItems()
        assert dialog.tree.selectedItems() == [_tree_item(dialog, 2, 0)]

    def test_picking_one_plays_nothing(self, dialog, previewer):  # noqa: F811
        _pick(dialog, 1)

        assert previewer.played == []

    def test_a_folder_by_its_title(self, dialog, previewer):  # noqa: F811
        dialog.gallery.title_of(_tree_item(dialog, 1)).click()

        assert dialog.tree.selectedItems() == [_tree_item(dialog, 1)]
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

        assert dialog.gallery.grids[2].selectedItems()


def _hover(dialog, row_index, tile_index=0):
    """The mouse brought onto a tile, as the grid hears of it."""

    from PyQt6.QtCore import QEvent, QPointF
    from PyQt6.QtGui import QMouseEvent

    grid = dialog.gallery.grids[row_index]
    spot = grid.visualItemRect(grid.item(tile_index)).center()
    QCoreApplication.sendEvent(
        grid.viewport(),
        QMouseEvent(
            QEvent.Type.MouseMove,
            QPointF(spot),
            Qt.MouseButton.NoButton,
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
        ),
    )


def _mouse_gone(dialog, row_index):
    from PyQt6.QtCore import QEvent

    QCoreApplication.sendEvent(
        dialog.gallery.grids[row_index].viewport(), QEvent(QEvent.Type.Leave)
    )


class TestHovered:
    """The cover the mouse rests on for half a second shown moving in its
    tile, its cover back once it has gone."""

    def test_not_at_once(self, dialog, previewer):  # noqa: F811
        _hover(dialog, 1)

        assert previewer.played == []
        assert dialog._preview_timer.isActive()
        assert dialog._preview_timer.interval() == 500

    def test_after_half_a_second(self, dialog, previewer, films):  # noqa: F811
        _hover(dialog, 1)
        dialog._preview_timer.timeout.emit()

        assert previewer.played == [films["zoe"]]

    def test_as_big_as_the_tile(self, dialog, previewer):  # noqa: F811
        _hover(dialog, 1)
        dialog._preview_timer.timeout.emit()

        tile = dialog.gallery.tile_size
        assert previewer.sizes == [max(tile.width(), tile.height())]

    def test_shown_in_its_tile(self, dialog, previewer):  # noqa: F811
        _hover(dialog, 0)
        dialog._preview_timer.timeout.emit()

        previewer.frame.emit(_frame(TILE_SIZE.width(), TILE_SIZE.height()))

        tile = dialog.gallery.grids[0].item(0)
        assert _tile_colour(tile) == QColor("red").name()
        assert not dialog._preview.isVisible()

    def test_its_cover_back_once_gone(self, dialog, previewer):  # noqa: F811
        _hover(dialog, 0)
        dialog._preview_timer.timeout.emit()
        previewer.frame.emit(_frame(TILE_SIZE.width(), TILE_SIZE.height()))

        _mouse_gone(dialog, 0)

        tile = dialog.gallery.grids[0].item(0)
        assert _tile_colour(tile) == QColor("blue").name()
        assert previewer.stopped >= 1

    def test_gone_before_half_a_second_never_played(self, dialog, previewer):  # noqa: F811
        _hover(dialog, 1)
        _mouse_gone(dialog, 1)

        assert not dialog._preview_timer.isActive()
        assert previewer.played == []

    def test_another_stops_the_one_before(self, dialog, previewer, films):  # noqa: F811
        _hover(dialog, 1)
        dialog._preview_timer.timeout.emit()
        _hover(dialog, 2)
        dialog._preview_timer.timeout.emit()

        assert previewer.stopped >= 1
        assert previewer.played == [films["zoe"], films["sea"]]

    def test_its_file_not_asked_after_here(
        self,
        dialog,
        previewer,  # noqa: F811
        monkeypatch,
        films,
    ):
        # on a drive asleep it takes seconds, the scrolling held up meanwhile
        asked = []
        is_file = Path.is_file
        monkeypatch.setattr(
            Path, "is_file", lambda path: asked.append(path) or is_file(path)
        )

        _hover(dialog, 1)
        dialog._preview_timer.timeout.emit()

        assert films["zoe"] not in asked
        assert previewer.played == [films["zoe"]]

    def _loading(self, dialog):
        _hover(dialog, 0)
        dialog._preview_timer.timeout.emit()
        return dialog.gallery.grids[0].item(0)

    def test_a_spinner_once_it_takes_its_time(self, dialog, previewer):  # noqa: F811
        tile = self._loading(dialog)

        # most show at once: nothing flashed on those
        assert not dialog.gallery.is_spinning
        assert _tile_colour(tile) == QColor("blue").name()

        dialog.gallery._loading_timer.stop()
        dialog.gallery._loading_timer.timeout.emit()

        assert dialog.gallery.is_spinning
        before = tile.icon().pixmap(TILE_SIZE).toImage()
        dialog.gallery._spin()
        assert tile.icon().pixmap(TILE_SIZE).toImage() != before

    def test_no_spinner_once_it_shows(self, dialog, previewer):  # noqa: F811
        tile = self._loading(dialog)
        dialog.gallery._loading_timer.stop()
        dialog.gallery._loading_timer.timeout.emit()

        previewer.frame.emit(_frame(TILE_SIZE.width(), TILE_SIZE.height()))
        assert _tile_colour(tile) == QColor("red").name()
        dialog.gallery._spin()
        assert not dialog.gallery.is_spinning

        _mouse_gone(dialog, 0)
        assert _tile_colour(tile) == QColor("blue").name()
        assert not dialog.gallery.is_spinning

    @pytest.mark.parametrize("how", ["gone", "failed"])
    def test_no_spinner_once_given_up(self, dialog, previewer, how):  # noqa: F811
        tile = self._loading(dialog)
        dialog.gallery._loading_timer.stop()
        dialog.gallery._loading_timer.timeout.emit()

        if how == "gone":
            _mouse_gone(dialog, 0)
        else:
            previewer.failed.emit()

        dialog.gallery._spin()
        assert _tile_colour(tile) == QColor("blue").name()
        assert not dialog.gallery.is_spinning

    def test_scrolling_stops_it(self, dialog, previewer):  # noqa: F811
        _hover(dialog, 1)
        dialog._preview_timer.timeout.emit()

        dialog.gallery.scroll.verticalScrollBar().valueChanged.emit(10)

        assert dialog._preview_item is None
        assert previewer.stopped >= 1


class TestLookingFor:
    """A spinner turning on the tiles whose covers are being looked for,
    and beside what is said of it."""

    @pytest.fixture
    def looking(self, dialog, monkeypatch):
        zoe = _tree_item(dialog, 1, 0)
        monkeypatch.setattr(dialog.covers, "_looking", {"x"})
        monkeypatch.setattr(
            dialog.covers,
            "is_looking_for",
            lambda tree_item: tree_item is zoe,
        )
        dialog.covers.progressed.emit()
        return dialog

    def test_a_spinner_on_those_looked_for(self, looking):
        zoe = looking.gallery.grids[1].item(0)
        emma = looking.gallery.grids[0].item(0)

        # darkened, the spinner turning on it
        assert looking.gallery.is_spinning
        assert _tile_colour(emma) == QColor("blue").name()
        assert _tile_colour(zoe) != TILE_BACKGROUND.name()

    def test_turning(self, looking):
        zoe = looking.gallery.grids[1].item(0)
        before = zoe.icon().pixmap(TILE_SIZE).toImage()

        looking.gallery._spin()

        assert zoe.icon().pixmap(TILE_SIZE).toImage() != before

    def test_one_by_the_progress(self, looking):
        looking.show()

        assert looking.covers_spinner.isVisible()
        assert looking.covers_spinner.is_turning

    def test_gone_once_done(self, looking, monkeypatch):
        looking.show()
        monkeypatch.setattr(looking.covers, "_looking", set())
        monkeypatch.setattr(looking.covers, "is_looking_for", lambda tree_item: False)

        looking.covers.progressed.emit()

        assert not looking.covers_spinner.isVisible()
        assert not looking.gallery.is_spinning
        zoe = looking.gallery.grids[1].item(0)
        assert _tile_colour(zoe) == TILE_BACKGROUND.name()


class TestHeadings:
    def test_bigger_than_the_names(self, dialog):
        title = dialog.gallery.title_of(_tree_item(dialog, 1))

        assert title.font().pointSizeF() >= 1.5 * dialog.font().pointSizeF() - 0.01
        assert title.font().bold()

    def test_on_a_band_of_their_own(self, dialog):
        title = dialog.gallery.title_of(_tree_item(dialog, 1))

        assert title.parent().objectName() == "folderHeading"

    @pytest.mark.parametrize("scheme", [ColorScheme.DARK, ColorScheme.LIGHT])
    def test_the_name_read_in_either_theme(self, dialog, monkeypatch, request, scheme):
        monkeypatch.setattr(darkmode, "app_color_scheme", lambda: scheme)
        before = QApplication.palette()
        request.addfinalizer(lambda: QApplication.setPalette(before))
        QApplication.setPalette(theme.fusion_palette())
        _settle()
        title = dialog.gallery.title_of(_tree_item(dialog, 1))

        picture = title.parent().grab().toImage()
        # just inside the button, beside its text: what the name is on
        spot = title.geometry().topLeft() + QPoint(3, title.height() // 2)
        behind = picture.pixelColor(spot)
        name = title.palette().color(title.foregroundRole())
        assert name.name() == theme.current_colors()["text"]

        print(
            "DBG",
            theme.is_dark_mode(),
            name.name(),
            behind.name(),
            spot,
            picture.size(),
            title.geometry(),
            title.palette().midlight().color().name(),
            dialog.palette().midlight().color().name(),
            dialogs.__file__,
        )
        assert abs(name.lightness() - behind.lightness()) > 120


class TestChanged:
    def test_one_removed_gone(self, dialog):
        _pick(dialog, 2)

        dialog.remove_selected()
        _settle()

        assert [_tile_names(row) for row in dialog.gallery.grids] == [
            ["Emma"],
            ["Zoe"],
            ["Pool"],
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
        _pick(dialog, 2)

        dialog.move_into(dialog._moved_ones(), _tree_item(dialog, 1))
        _settle()

        assert _tile_names(dialog.gallery.grids[1]) == ["Zoe", "Sea"]
        assert dialog.gallery.grids[1].selectedItems()

    def test_a_cover_found_shown(self, dialog, rule):
        _pick(dialog, 1)
        _keep(rule, "zoe", "green")

        dialog.covers.progressed.emit()

        assert _tile_colour(dialog.gallery.grids[1].item(0)) == QColor("green").name()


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


class TestFitted:
    """The whole of a cover fitted in its tile, in the middle, whatever
    its shape; nothing cut off."""

    @staticmethod
    def _striped(width, height):
        """Red, green in the middle third, red."""

        from PyQt6.QtGui import QImage, QPainter

        image = QImage(width, height, QImage.Format.Format_RGB32)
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
        from PyQt6.QtGui import QImage

        from gridplayer.dialogs.favourites_gallery import tile_picture

        image = QImage(141, 200, QImage.Format.Format_RGB32)
        image.fill(QColor("blue"))

        picture = tile_picture(image, "x", TILE_SIZE).toImage()
        w, h = picture.width() - 1, picture.height() - 1

        # top to bottom in the middle; dark at the sides
        assert picture.pixelColor(w // 2, 1).name() == QColor("blue").name()
        assert picture.pixelColor(w // 2, h - 1).name() == QColor("blue").name()
        assert picture.pixelColor(1, h // 2).name() == TILE_BACKGROUND.name()
        assert picture.pixelColor(w - 1, h // 2).name() == TILE_BACKGROUND.name()

    def test_one_shaped_as_the_tile_fills_it(self):
        from PyQt6.QtGui import QImage

        from gridplayer.dialogs.favourites_gallery import tile_picture

        image = QImage(TILE_SIZE * 3, QImage.Format.Format_RGB32)
        image.fill(QColor("blue"))

        picture = tile_picture(image, "x", TILE_SIZE).toImage()

        assert picture.pixelColor(0, 0).name() == QColor("blue").name()


class TestTheGrid:
    """Each cover as big as set at the top, 321 by 214 to begin with, as
    many across as the width has room for; every row of a folder shown,
    only the gallery scrolled."""

    @staticmethod
    def _size_picked(dialog, width, height):
        from PyQt6.QtTest import QTest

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
        made.resize(1500, 900)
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
        many.resize(820, 900)
        _settle()
        many.gallery.lay_out()

        assert 1 <= many.gallery.across < 4
        grid = many.gallery.grids[0]
        assert many.gallery.across * grid.gridSize().width() <= (
            many.gallery.scroll.viewport().width()
        )

    def test_opens_big_enough_for_four_across(self, values, rule, films, previewer):  # noqa: F811
        from PyQt6.QtWidgets import QApplication

        made = ManageFavouritesDialog(Favourites([_video("Emma", path=films["emma"])]))
        area = QApplication.primaryScreen().availableGeometry()

        wanted = made.gallery.width_for(4)
        assert made.width() >= min(wanted, area.width() * 95 // 100)
        assert made.width() <= max(1100, area.width())

    @pytest.fixture
    def big_screen(self, monkeypatch):
        """A screen as big as most, the test one being smaller than the
        dialog can be."""

        from PyQt6.QtCore import QRect

        screen = SimpleNamespace(availableGeometry=lambda: QRect(0, 0, 1920, 1080))
        monkeypatch.setattr(ManageFavouritesDialog, "screen", lambda _self: screen)

    def test_size_kept_on_closing(self, values, rule, films, previewer, big_screen):  # noqa: F811
        made = ManageFavouritesDialog(Favourites([_video("Emma", path=films["emma"])]))
        made.show()
        made.resize(1000, 700)
        _settle()

        made.reject()

        assert values["favourites/window_width"] == 1000
        assert values["favourites/window_height"] == 700
        assert values["favourites/window_maximized"] is False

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

        made = ManageFavouritesDialog(Favourites([_video("Emma", path=films["emma"])]))
        made.show()
        _settle()

        assert (made.width(), made.height()) == (1000, 700)
        made.reject()

    def test_it_can_be_maximized(self, values, rule, films, previewer):  # noqa: F811
        made = ManageFavouritesDialog(Favourites([_video("Emma", path=films["emma"])]))

        assert made.windowFlags() & Qt.WindowType.WindowMaximizeButtonHint

    def test_maximized_kept_and_the_size_before(
        self,
        values,
        rule,
        films,
        previewer,  # noqa: F811
        big_screen,
        monkeypatch,
    ):
        from PyQt6.QtCore import QRect

        made = ManageFavouritesDialog(Favourites([_video("Emma", path=films["emma"])]))
        monkeypatch.setattr(made, "isMaximized", lambda: True)
        monkeypatch.setattr(made, "normalGeometry", lambda: QRect(0, 0, 1000, 700))

        made.show()
        made.reject()

        assert values["favourites/window_maximized"] is True
        assert values["favourites/window_width"] == 1000
        assert values["favourites/window_height"] == 700

    def test_reopened_maximized(self, values, rule, films, previewer, big_screen):  # noqa: F811
        values["favourites/window_width"] = 1000
        values["favourites/window_height"] = 700
        values["favourites/window_maximized"] = True

        made = ManageFavouritesDialog(Favourites([_video("Emma", path=films["emma"])]))

        assert made.windowState() & Qt.WindowState.WindowMaximized
        made.showNormal()
        assert (made.width(), made.height()) == (1000, 700)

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

        made = ManageFavouritesDialog(Favourites([_video("Emma", path=films["emma"])]))

        assert made.width() <= 1920
        assert made.height() <= 1080

    def test_every_row_shown_none_scrolled_within(self, many):
        _settle()
        lots = many.gallery.grids[0]

        # eleven, four across: three rows
        assert many.gallery.across == 4
        assert lots.height() == 3 * lots.gridSize().height() + 2 * lots.frameWidth()
        assert lots.verticalScrollBar().maximum() == 0
        assert lots.verticalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff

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


class TestDrawnAsSeen:
    """A great many covers: only those in view, or nearly, read."""

    @pytest.fixture
    def lots(self, values, rule, films, previewer):  # noqa: F811
        _keep(rule, "zoe")
        made = ManageFavouritesDialog(
            Favourites([_video(f"Film {i:03}", path=films["zoe"]) for i in range(200)])
        )
        made.resize(1500, 700)
        made.show()
        self._drawn_out(made.gallery)
        yield made
        made.reject()

    @staticmethod
    def _drawn_out(gallery):
        _settle()
        while gallery._draw_timer.isActive():
            QCoreApplication.processEvents()

    def test_those_in_view_only(self, lots):
        grid = lots.gallery.grids[0]

        assert _tile_colour(grid.item(0)) == QColor("blue").name()
        assert _tile_colour(grid.item(199)) == TILE_BACKGROUND.name()
        assert len(lots.gallery._drawn_with) < 60

    def test_those_scrolled_to(self, lots):
        bar = lots.gallery.scroll.verticalScrollBar()
        bar.setValue(bar.maximum())
        self._drawn_out(lots.gallery)

        grid = lots.gallery.grids[0]
        assert _tile_colour(grid.item(199)) == QColor("blue").name()
        assert _tile_colour(grid.item(100)) == TILE_BACKGROUND.name()

    @staticmethod
    def _painted(gallery, grid, index) -> str:
        """The colour seen in the middle of a tile's place in the grid,
        wherever the tile was laid out."""

        cell = grid.gridSize()
        across = gallery.across
        spot = QPoint(
            index % across * cell.width() + cell.width() // 2,
            index // across * cell.height() + gallery.tile_size.height() // 4,
        )
        view = gallery.scroll.viewport()
        image = view.grab().toImage()
        at = grid.viewport().mapTo(view, spot)
        assert image.rect().contains(at)
        return image.pixelColor(at).name()

    @pytest.mark.parametrize("is_resized", [False, True])
    def test_seen_whole_once_scrolled_to(self, lots, is_resized):
        if is_resized:
            lots.gallery.set_cover_size(QSize(400, 268))
            self._drawn_out(lots.gallery)

        bar = lots.gallery.scroll.verticalScrollBar()
        bar.setValue(bar.maximum())
        self._drawn_out(lots.gallery)

        grid = lots.gallery.grids[0]
        assert self._painted(lots.gallery, grid, 199) == QColor("blue").name()
        # as big as the first ones drawn
        assert (
            grid.visualItemRect(grid.item(199)).size()
            == grid.visualItemRect(grid.item(0)).size()
        )

    def test_a_folder_scrolled_to_seen_whole(self, values, rule, films, previewer):  # noqa: F811
        _keep(rule, "zoe")
        made = ManageFavouritesDialog(
            Favourites(
                [
                    FavouriteFolder(
                        name=f"Row {i}", items=[_video("Zoe", path=films["zoe"])]
                    )
                    for i in range(40)
                ]
            )
        )
        made.resize(1500, 700)
        made.show()
        self._drawn_out(made.gallery)

        bar = made.gallery.scroll.verticalScrollBar()
        bar.setValue(bar.maximum())
        self._drawn_out(made.gallery)

        # a grid none of whose tiles were drawn when it was laid out
        assert (
            self._painted(made.gallery, made.gallery.grids[39], 0)
            == QColor("blue").name()
        )
        made.reject()

    def test_the_rest_left_as_covers_come(self, lots):
        drawn = len(lots.gallery._drawn_with)

        lots.covers.progressed.emit()

        assert len(lots.gallery._drawn_with) == drawn

    def test_a_spinner_turns_on_one_scrolled_to(self, lots, monkeypatch):
        last = lots.tree.topLevelItem(199)
        monkeypatch.setattr(
            lots.covers, "is_looking_for", lambda tree_item: tree_item is last
        )
        lots.covers.progressed.emit()
        assert not lots.gallery.is_spinning

        bar = lots.gallery.scroll.verticalScrollBar()
        bar.setValue(bar.maximum())
        self._drawn_out(lots.gallery)

        assert lots.gallery.is_spinning
