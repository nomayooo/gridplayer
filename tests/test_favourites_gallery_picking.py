"""Picking several in the covers view of the Library (Manage Favourites, and
Open Playlist Folder, shown the same way): with Ctrl, across folders; with
Shift, a run of them; all with Ctrl+A. Picked in the tree as well, for the
buttons to work on all of them, covers and frames among them."""

import pytest
from PyQt6.QtCore import QCoreApplication, Qt
from PyQt6.QtGui import QImage
from PyQt6.QtTest import QTest

from gridplayer.dialogs.favourites import ManageFavouritesDialog
from gridplayer.models.favourites import FavouriteFolder, Favourites
from gridplayer.utils import frame_covers
from gridplayer.utils.covers import CoverRule
from tests.test_covers import _png
from tests.test_favourites import (
    _video,
    undated,  # noqa: F401 (fixture)
)
from tests.test_favourites_gallery import rule, values  # noqa: F401 (fixtures)
from tests.test_favourites_hover_preview import (  # noqa: F401 (fixture)
    previewer,
)


@pytest.fixture
def films(tmp_path):
    made = {}
    for name in ("emma", "zoe", "sea", "sand", "sun"):
        path = tmp_path / f"{name}.mp4"
        path.write_bytes(b"video")
        made[name] = path
    return made


@pytest.fixture
def dialog(values, rule, films, previewer):  # noqa: F811
    made = ManageFavouritesDialog(
        Favourites(
            [
                _video("Emma", path=films["emma"]),
                FavouriteFolder(name="Party", items=[_video("Zoe", path=films["zoe"])]),
                FavouriteFolder(
                    name="Beach",
                    items=[
                        _video("Sea", path=films["sea"]),
                        _video("Sand", path=films["sand"]),
                        _video("Sun", path=films["sun"]),
                    ],
                ),
                FavouriteFolder(name="Trips", items=[FavouriteFolder(name="Pool")]),
            ]
        )
    )
    made.resize(1400, 900)
    made.show()
    QTest.qWaitForWindowExposed(made)
    yield made
    made.stop_preview()
    made.reject()


@pytest.fixture(autouse=True)
def _keys_let_go():
    """Ctrl and Shift let go after each: the application keeps the keys
    held with the last event it had, into the next test."""

    yield

    from PyQt6.QtWidgets import QLabel

    label = QLabel()
    label.show()
    QTest.mouseClick(label, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    label.close()


def _settle():
    for _ in range(3):
        QCoreApplication.processEvents()


def _grid_with(dialog, name):
    for grid in dialog.gallery.grids:
        for index in range(grid.count()):
            if grid.item(index).text() == name:
                return grid, grid.item(index)
    raise AssertionError(name)


def _click(dialog, name, modifier=Qt.KeyboardModifier.NoModifier):
    grid, tile = _grid_with(dialog, name)
    grid.scrollToItem(tile)
    dialog.gallery.scroll_to(grid, tile)
    _settle()
    centre = grid.visualItemRect(tile).center()
    QTest.mouseClick(grid.viewport(), Qt.MouseButton.LeftButton, modifier, centre)
    _settle()


def _picked_in_tree(dialog):
    return sorted(item.text(0) for item in dialog.tree.selectedItems())


def _picked_tiles(dialog):
    return sorted(
        tile.text() for grid in dialog.gallery.grids for tile in grid.selectedItems()
    )


class TestPickingSeveral:
    def test_one_alone_by_a_click(self, dialog):
        _click(dialog, "Sea")

        assert _picked_in_tree(dialog) == ["Sea"]

    def test_more_with_ctrl_across_folders(self, dialog):
        _click(dialog, "Zoe")
        _click(dialog, "Sea", Qt.KeyboardModifier.ControlModifier)
        _click(dialog, "Emma", Qt.KeyboardModifier.ControlModifier)

        assert _picked_in_tree(dialog) == ["Emma", "Sea", "Zoe"]
        assert _picked_tiles(dialog) == ["Emma", "Sea", "Zoe"]
        assert dialog.tree.currentItem().text(0) == "Emma"

    def test_one_let_go_with_ctrl(self, dialog):
        _click(dialog, "Zoe")
        _click(dialog, "Sea", Qt.KeyboardModifier.ControlModifier)

        _click(dialog, "Zoe", Qt.KeyboardModifier.ControlModifier)

        assert _picked_in_tree(dialog) == ["Sea"]

    def test_a_run_with_shift(self, dialog):
        _click(dialog, "Sea")
        _click(dialog, "Sun", Qt.KeyboardModifier.ShiftModifier)

        assert _picked_in_tree(dialog) == ["Sand", "Sea", "Sun"]

    def test_back_to_one_by_a_plain_click(self, dialog):
        _click(dialog, "Zoe")
        _click(dialog, "Sea", Qt.KeyboardModifier.ControlModifier)

        _click(dialog, "Sand")

        assert _picked_in_tree(dialog) == ["Sand"]
        assert _picked_tiles(dialog) == ["Sand"]

    def test_a_folder_picked_not_gone_into_with_ctrl(self, dialog):
        _click(dialog, "Zoe")
        _click(dialog, "Pool", Qt.KeyboardModifier.ControlModifier)

        assert _picked_in_tree(dialog) == ["Pool", "Zoe"]
        # still at the top: every row shown
        assert len(dialog.gallery.grids) == 4

    def test_all_shown_with_ctrl_a(self, dialog):
        dialog.gallery.scroll.setFocus()
        QTest.keyClick(
            dialog.gallery, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier
        )
        _settle()

        assert _picked_in_tree(dialog) == [
            "Emma",
            "Pool",
            "Sand",
            "Sea",
            "Sun",
            "Zoe",
        ]

    def test_kept_through_the_list(self, dialog):
        from gridplayer.params.static import FavouritesView

        _click(dialog, "Zoe")
        _click(dialog, "Sea", Qt.KeyboardModifier.ControlModifier)

        dialog.show_view(FavouritesView.LIST)
        assert _picked_in_tree(dialog) == ["Sea", "Zoe"]

        dialog.show_view(FavouritesView.COVERS)
        _settle()
        assert _picked_tiles(dialog) == ["Sea", "Zoe"]

    def test_picked_in_the_list_shown_here(self, dialog):
        from gridplayer.params.static import FavouritesView

        dialog.show_view(FavouritesView.LIST)
        for item in (
            dialog.tree.topLevelItem(0),
            dialog.tree.topLevelItem(1).child(0),
        ):
            item.setSelected(True)

        dialog.show_view(FavouritesView.COVERS)
        _settle()

        assert _picked_tiles(dialog) == ["Emma", "Zoe"]


class TestTheButtonsOnAll:
    @pytest.fixture
    def framing(self, monkeypatch, tmp_path):
        # no sites: Find Covers takes frames alone
        monkeypatch.setattr(
            "gridplayer.utils.covers.rule_from_settings", lambda: CoverRule("")
        )
        monkeypatch.setattr(frame_covers, "is_on", lambda: True)

    def test_frames_taken_of_each_picked(
        self,
        framing,
        values,  # noqa: F811
        films,
        previewer,  # noqa: F811
        frame_fetcher,
    ):
        made = ManageFavouritesDialog(
            Favourites(
                [
                    _video("Emma", path=films["emma"]),
                    FavouriteFolder(
                        name="Beach",
                        items=[
                            _video("Sea", path=films["sea"]),
                            _video("Sand", path=films["sand"]),
                        ],
                    ),
                ]
            )
        )
        made.resize(1400, 900)
        made.show()
        QTest.qWaitForWindowExposed(made)

        _click(made, "Emma")
        _click(made, "Sand", Qt.KeyboardModifier.ControlModifier)

        assert made.find_cover_button.isEnabled()
        made.find_cover_button.click()

        assert sorted(path.name for path, _ in frame_fetcher.asked) == [
            "emma.mp4",
            "sand.mp4",
        ]

        for name in ("emma", "sand"):
            frame_fetcher.answer(films[name], QImage.fromData(_png()))

        made.new_frame_button.click()

        assert sorted((path.name, again) for path, again in frame_fetcher.asked) == [
            ("emma.mp4", True),
            ("sand.mp4", True),
        ]

        made.reject()


class TestPickedShownInBlue:
    """Those picked framed in blue, easy to tell from the rest: in a row
    with the focus, and in one without, where the theme's highlight would
    be a paler grey."""

    @staticmethod
    def _frame_colour(dialog, name):
        from gridplayer.dialogs.favourites_gallery import PICKED_FRAME_WIDTH

        grid, tile = _grid_with(dialog, name)
        _settle()
        shown = grid.viewport().grab().toImage()
        rect = grid.visualItemRect(tile)
        # halfway down its left side, in the frame
        return shown.pixelColor(
            rect.left() + PICKED_FRAME_WIDTH // 2, rect.center().y()
        )

    def test_one_picked_framed_in_blue(self, dialog):
        from gridplayer.dialogs.favourites_gallery import PICKED_FRAME

        _click(dialog, "Sea")

        assert self._frame_colour(dialog, "Sea") == PICKED_FRAME

    def test_not_picked_not_framed(self, dialog):
        from gridplayer.dialogs.favourites_gallery import PICKED_FRAME

        _click(dialog, "Sea")

        assert self._frame_colour(dialog, "Sand") != PICKED_FRAME

    def test_blue_in_a_row_without_the_focus(self, dialog):
        from gridplayer.dialogs.favourites_gallery import PICKED_FRAME

        _click(dialog, "Zoe")
        _click(dialog, "Sea", Qt.KeyboardModifier.ControlModifier)

        # the focus in the Beach row: Party's, with Zoe, inactive
        assert self._frame_colour(dialog, "Zoe") == PICKED_FRAME
        assert self._frame_colour(dialog, "Sea") == PICKED_FRAME
