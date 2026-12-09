"""The context menu made at once: its submenus filled only as each is opened,
so that a right-click costs the same however many favourites there are; and
the favourites read whole only once they have changed."""

from types import SimpleNamespace

import pytest
from PyQt6.QtCore import QSettings

from gridplayer.models.favourites import FavouriteFolder, Favourites, FavouriteVideo
from gridplayer.player.managers.actions import QDynamicAction
from gridplayer.player.managers.menu import MenuManager
from gridplayer.settings import _Settings
from gridplayer.widgets.custom_menu import CustomMenu
from tests.test_favourites import HERE


def _action(title, parent=None):
    return QDynamicAction(title=title, icon_id="empty", parent=parent)


def _generated(title, make, templates=None):
    """A submenu made by make(), counted made: what it holds is made only
    once it is opened."""

    action = _action(title)
    action.made = 0

    def generator(parent=None):
        action.made += 1
        return [_action(t, parent) for t in make()]

    action.menu_generator = generator
    action.menu_templates = templates or (lambda: list(make()))
    return action


def _manager(actions):
    return MenuManager(context=SimpleNamespace(actions=actions), parent=None)


def _titles(menu):
    return [a.text() for a in menu.actions()]


class TestSubmenusFilledAsOpened:
    def test_a_submenu_empty_until_opened(self):
        manager = _manager({"Play": _action("Play"), "Stop": _action("Stop")})
        menu = CustomMenu()

        manager._add_menu_items(menu, [("Playback", "Play", "Stop")])

        submenu = menu.actions()[0].menu()
        assert menu.actions()[0].text() == "Playback"
        assert submenu.actions() == []

        submenu.aboutToShow.emit()

        assert _titles(submenu) == ["Play", "Stop"]

    def test_filled_once(self):
        manager = _manager({"Play": _action("Play")})
        menu = CustomMenu()
        manager._add_menu_items(menu, [("Playback", "Play")])
        submenu = menu.actions()[0].menu()

        submenu.aboutToShow.emit()
        submenu.aboutToShow.emit()

        assert _titles(submenu) == ["Play"]

    def test_one_with_nothing_to_show_left_out_unmade(self):
        hidden = _action("Play")
        hidden.show_if = lambda: False
        empty = _generated("Recent", list)
        manager = _manager({"Play": hidden, "Recent": empty, "Stop": _action("Stop")})
        menu = CustomMenu()

        manager._add_menu_items(
            menu, [("Playback", "Play", "---", "Recent"), ("Speed", "Stop")]
        )

        assert _titles(menu) == ["Speed"]
        assert empty.made == 0

    def test_within_a_submenu_one_left_out_when_all_in_it_are(self):
        hidden = _action("Play")
        hidden.show_if = lambda: False
        manager = _manager({"Play": hidden, "Stop": _action("Stop")})
        menu = CustomMenu()

        manager._add_menu_items(menu, [("Loop", ("Random Loop", "Play"), "Stop")])
        outer = menu.actions()[0].menu()
        outer.fill()

        assert _titles(outer) == ["Stop"]

    def test_a_generated_submenu_made_only_when_opened(self):
        folder = _generated("Folder", lambda: ["A", "B"])
        manager = _manager({"Folder": folder})
        menu = CustomMenu()

        manager._add_menu_items(menu, [("Favourites", "Folder")])
        favourites = menu.actions()[0].menu()
        favourites.fill()

        assert _titles(favourites) == ["Folder"]
        assert folder.made == 0

        inner = favourites.actions()[0].menu()
        inner.aboutToShow.emit()

        assert folder.made == 1
        assert _titles(inner) == ["A", "B"]

    def test_fill_all_fills_every_one(self):
        folder = _generated("Folder", lambda: ["A"])
        manager = _manager({"Folder": folder, "Play": _action("Play")})
        menu = CustomMenu()

        manager._add_menu_items(menu, [("Favourites", "Folder"), ("Playback", "Play")])
        menu.fill_all()

        favourites, playback = (a.menu() for a in menu.actions())
        assert _titles(favourites.actions()[0].menu()) == ["A"]
        assert _titles(playback) == ["Play"]

    def test_an_inline_list_counted_without_being_made(self):
        listed = _generated("Chapter List", lambda: ["Opening", "Heist"])
        listed.is_menu_inline = True
        manager = _manager({"Chapter List": listed})
        menu = CustomMenu()

        manager._add_menu_items(menu, [("Chapters", "Chapter List")])

        assert _titles(menu) == ["Chapters"]
        assert listed.made == 0

        menu.actions()[0].menu().fill()
        assert _titles(menu.actions()[0].menu()) == ["Opening", "Heist"]


@pytest.fixture
def store(tmp_path):
    """Settings of an ini of our own."""

    made = _Settings.__new__(_Settings)
    made.settings = QSettings(
        str(tmp_path / "settings.ini"), QSettings.Format.IniFormat
    )
    return made


def _favourites(*names):
    return Favourites(
        [
            FavouriteFolder(name=n, items=[FavouriteVideo(name=n, path=HERE)])
            for n in names
        ]
    )


class TestTheFavouritesReadOnce:
    def test_the_same_until_changed(self, store, monkeypatch):
        store.set("favourites", _favourites("A"))
        store.sync()

        first = store.sync_get_shared("favourites")
        monkeypatch.setattr(store, "get", lambda _key: pytest.fail("read whole again"))

        assert store.sync_get_shared("favourites") is first

    def test_read_again_once_set_here(self, store):
        store.set("favourites", _favourites("A"))
        store.sync()
        store.sync_get_shared("favourites")

        store.set("favourites", _favourites("B"))

        assert [f.name for f in store.sync_get_shared("favourites").root] == ["B"]

    def test_read_again_once_another_window_saved(self, store, tmp_path):
        store.set("favourites", _favourites("A"))
        store.sync()
        store.sync_get_shared("favourites")

        # another GridPlayer, writing the same file
        other = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
        other_store = _Settings.__new__(_Settings)
        other_store.settings = other
        other_store.set("favourites", _favourites("Another", "Window"))
        other.sync()

        names = [f.name for f in store.sync_get_shared("favourites").root]
        assert names == ["Another", "Window"]

    def test_read_again_once_reset(self, store):
        store.set("favourites", _favourites("A"))
        store.sync()
        store.sync_get_shared("favourites")

        store.reset("favourites")

        assert not store.sync_get_shared("favourites")
