"""Opening from Manage Favourites: several folders picked, each in a window
of its own, the videos picked into this one; and Open and Close, which
opens them and closes the window as OK does."""

from gridplayer.dialogs.favourites import ManageFavouritesDialog
from gridplayer.models.favourites import FavouriteFolder, Favourites
from tests.test_favourites import (
    _tree_item,
    _video,
    undated,  # noqa: F401 (autouse here too)
)


def _favourites():
    """Two folders, one with a folder in it; a video at the top."""

    return Favourites(
        [
            _video("Loose"),
            FavouriteFolder(
                name="One",
                items=[
                    _video("a"),
                    _video("b"),
                    FavouriteFolder(name="Inner", items=[_video("i")]),
                ],
            ),
            FavouriteFolder(name="Two", items=[_video("c")]),
            FavouriteFolder(name="Empty"),
        ]
    )


def _opened(dialog):
    opened = []
    dialog.open_requested.connect(
        lambda here, apart: opened.append(
            ([v.name for v in here], [[v.name for v in w] for w in apart])
        )
    )
    return opened


def _picked(dialog, *paths):
    for path in paths:
        _tree_item(dialog, *path).setSelected(True)


class TestSeveralFolders:
    def test_each_in_a_window_of_its_own(self):
        dialog = ManageFavouritesDialog(_favourites())
        opened = _opened(dialog)
        _picked(dialog, (1,), (2,))

        dialog.open_selected()

        # One's own, then the folder within it, then Two's
        assert opened == [([], [["a", "b"], ["i"], ["c"]])]

    def test_the_videos_picked_with_them_into_this_one(self):
        dialog = ManageFavouritesDialog(_favourites())
        opened = _opened(dialog)
        _picked(dialog, (0,), (1,), (2,), (1, 1))

        dialog.open_selected()

        # "b", within One picked, goes with it
        assert opened == [(["Loose"], [["a", "b"], ["i"], ["c"]])]

    def test_an_empty_one_opens_no_window(self):
        dialog = ManageFavouritesDialog(_favourites())
        opened = _opened(dialog)
        _picked(dialog, (2,), (3,))

        dialog.open_selected()

        assert opened == [([], [["c"]])]

    def test_one_within_another_picked_is_not_a_second(self):
        dialog = ManageFavouritesDialog(_favourites())
        opened = _opened(dialog)
        _picked(dialog, (1,), (1, 2))

        dialog.open_selected()

        # One alone: its own here, as ever
        assert opened == [(["a", "b"], [["i"]])]

    def test_one_alone_still_opens_its_own_here(self):
        dialog = ManageFavouritesDialog(_favourites())
        opened = _opened(dialog)
        _picked(dialog, (2,), (0,))

        dialog.open_selected()

        assert opened == [(["Loose", "c"], [])]


def test_videos_alone_into_this_one():
    dialog = ManageFavouritesDialog(_favourites())
    opened = _opened(dialog)
    _picked(dialog, (0,), (1, 0), (2, 0))

    dialog.open_selected()

    assert opened == [(["Loose", "a", "c"], [])]


class TestOpenAndClose:
    def test_opened_then_closed_as_ok(self):
        dialog = ManageFavouritesDialog(_favourites())
        opened = _opened(dialog)
        _picked(dialog, (1, 0))

        dialog.open_close_button.click()

        assert opened == [(["a"], [])]
        assert dialog.result() == ManageFavouritesDialog.DialogCode.Accepted

    def test_changes_kept_as_on_ok(self, monkeypatch):
        def picked_and_renamed(self):
            _tree_item(self, 0).setText(0, "Renamed")
            _tree_item(self, 0).setSelected(True)
            self.open_close_button.click()
            return self.result()

        monkeypatch.setattr(ManageFavouritesDialog, "exec", picked_and_renamed)
        opened = []

        edited = ManageFavouritesDialog.edit(
            None,
            _favourites(),
            on_open=lambda here, apart: opened.append([v.name for v in here]),
        )

        assert opened == [["Renamed"]]
        assert edited.root[0].name == "Renamed"

    def test_only_with_something_to_open(self):
        dialog = ManageFavouritesDialog(_favourites())

        assert not dialog.open_close_button.isEnabled()

        _picked(dialog, (3,))
        assert not dialog.open_close_button.isEnabled()

        _picked(dialog, (2,))
        assert dialog.open_close_button.isEnabled()

    def test_beside_ok(self):
        dialog = ManageFavouritesDialog(_favourites())
        box = dialog.open_close_button.parent()

        assert dialog.open_close_button in box.buttons()


def _opened_apart(dialog):
    opened = []
    dialog.open_apart_requested.connect(
        lambda windows: opened.append(
            [([v.name for v in w], getattr(w, "name", None)) for w in windows]
        )
    )
    return opened


class TestOpenInNewWindow:
    """Those picked opened as Open opens them, but nothing here: what Open
    puts in this window goes into a new one of its own."""

    def test_videos_picked_together_in_one_new_window(self):
        dialog = ManageFavouritesDialog(_favourites())
        here = _opened(dialog)
        apart = _opened_apart(dialog)
        _picked(dialog, (0,), (1, 0), (2, 0))

        dialog.new_window_button.click()

        assert apart == [[(["Loose", "a", "c"], None)]]
        assert here == []

    def test_a_folder_alone_named_after_it(self):
        dialog = ManageFavouritesDialog(_favourites())
        apart = _opened_apart(dialog)
        _picked(dialog, (2,))

        dialog.new_window_button.click()

        assert apart == [[(["c"], "Two")]]

    def test_its_folders_within_each_a_window_as_ever(self):
        dialog = ManageFavouritesDialog(_favourites())
        apart = _opened_apart(dialog)
        _picked(dialog, (1,))

        dialog.new_window_button.click()

        # One's own in one, Inner's in another
        assert apart == [[(["a", "b"], "One"), (["i"], "Inner")]]

    def test_several_folders_each_their_own_the_videos_another(self):
        dialog = ManageFavouritesDialog(_favourites())
        apart = _opened_apart(dialog)
        _picked(dialog, (0,), (1,), (2,))

        dialog.new_window_button.click()

        assert [videos for videos, _name in apart[0]] == [
            ["Loose"],
            ["a", "b"],
            ["i"],
            ["c"],
        ]

    def test_the_window_left_open(self):
        dialog = ManageFavouritesDialog(_favourites())
        dialog.show()
        _picked(dialog, (0,))

        dialog.new_window_button.click()

        assert dialog.isVisible()
        dialog.reject()

    def test_only_with_something_to_open(self):
        dialog = ManageFavouritesDialog(_favourites())

        assert not dialog.new_window_button.isEnabled()

        _picked(dialog, (3,))
        assert not dialog.new_window_button.isEnabled()

        _picked(dialog, (0,))
        assert dialog.new_window_button.isEnabled()

    def test_in_a_playlist_folder_too(self):
        dialog = ManageFavouritesDialog(_favourites(), is_read_only=True, title="P")
        apart = _opened_apart(dialog)
        _picked(dialog, (0,))

        assert not dialog.new_window_button.isHidden()
        dialog.new_window_button.click()

        assert apart == [[(["Loose"], None)]]

    def test_passed_on_by_edit(self, monkeypatch):
        def picked_and_opened(self):
            _tree_item(self, 0).setSelected(True)
            self.new_window_button.click()
            return 0

        monkeypatch.setattr(ManageFavouritesDialog, "exec", picked_and_opened)
        opened = []

        ManageFavouritesDialog.edit(
            None,
            _favourites(),
            on_open=lambda here, apart: opened.append("here"),
            on_open_apart=lambda windows: opened.append(
                [[v.name for v in w] for w in windows]
            ),
        )

        assert opened == [[["Loose"]]]

    def test_passed_on_by_browse(self, monkeypatch):
        def picked_and_opened(self):
            _tree_item(self, 2).setSelected(True)
            self.new_window_button.click()
            return 0

        monkeypatch.setattr(ManageFavouritesDialog, "exec", picked_and_opened)
        opened = []

        ManageFavouritesDialog.browse(
            None,
            _favourites(),
            title="P",
            on_open_apart=lambda windows: opened.append(
                [[v.name for v in w] for w in windows]
            ),
        )

        assert opened == [[["c"]]]
