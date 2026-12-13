"""A search made a favourite: kept by its own id as it plays along, opened
again at the video it had got to and searched again, kept at the video it
has got to as its cell or window closes."""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock
from uuid import uuid4

import pytest
from PyQt6.QtWidgets import QWidget

from gridplayer.dialogs.favourites import ManageFavouritesDialog
from gridplayer.dialogs.search_files import ORDER_NAME, ORDER_NEWEST, ORDER_OLDEST
from gridplayer.models.favourites import (
    Favourites,
    FavouriteSearch,
    FavouriteVideo,
)
from gridplayer.models.media_list import ListItem, MediaList
from gridplayer.params.static import FavouritesSort, ListSort, ListSourceKind
from gridplayer.player.managers import favourites as manager_module
from gridplayer.player.managers.add_videos import AddVideosManager
from gridplayer.player.managers.favourites import FavouritesManager
from gridplayer.utils.file_search import search_source
from gridplayer.utils.search_lists import (
    favourite_search_of,
    opened_search_list,
    search_choice_of,
)
from tests.test_favourites import HERE, NEW, _block, _tree_item, undated  # noqa: F401

GONE = HERE.parent / "no such video.mp4"


def _search(**fields) -> FavouriteSearch:
    kept = {"words": "dandy", "folders": [HERE.parent], "order": ORDER_NEWEST}
    kept.update(fields)
    return FavouriteSearch(**kept)


def _search_favourite(name="Dandy", path=HERE, search=None, position=5000):
    return FavouriteVideo(
        name=name, path=path, position=position, search=search or _search()
    )


def _search_media_list(favourite_id=None, order=ListSort.MODIFIED, is_reversed=False):
    return MediaList.read_from(
        "dandy",
        (ListItem(uri=HERE), ListItem(uri=NEW)),
        search_source("dandy", [HERE.parent], True),
    ).model_copy(
        update={"sort": order, "is_reversed": is_reversed, "favourite_id": favourite_id}
    )


# the model


class TestTheModel:
    def test_a_search_kept_in_the_settings_as_it_was(self):
        favourites = Favourites([_search_favourite()])

        again = Favourites.model_validate_json(favourites.model_dump_json())

        assert again == favourites
        assert again.root[0].search.words == "dandy"

    def test_put_again_by_its_id_whatever_video_it_is_at(self):
        favourite = _search_favourite()
        favourites = Favourites([favourite])

        further = favourite.model_copy(update={"path": NEW, "position": 100})
        favourites.put_video((), further)

        assert favourites.root == [further]

    def test_a_video_alone_of_the_same_file_left_as_it_is(self):
        alone = FavouriteVideo(name="Dandy", path=HERE)
        favourites = Favourites([alone])

        favourites.put_video((), _search_favourite())

        assert len(favourites.root) == 2
        assert favourites.find_video(HERE) == ((), alone)
        assert favourites.names_of(HERE) == {"Dandy"}

    def test_found_by_its_id(self):
        favourite = _search_favourite()
        favourites = Favourites([FavouriteVideo(name="x", path=HERE), favourite])

        assert favourites.find_search(favourite.search.id) == ((), favourite)
        assert favourites.find_search(uuid4()) is None


# a search list and its favourite


class TestKeptAs:
    @pytest.mark.parametrize(
        ("sort", "is_reversed", "order"),
        [
            (ListSort.NAME, False, ORDER_NAME),
            (ListSort.MODIFIED, False, ORDER_NEWEST),
            (ListSort.MODIFIED, True, ORDER_OLDEST),
        ],
    )
    def test_the_list_as_a_favourite_keeps_it(self, sort, is_reversed, order):
        search = favourite_search_of(_search_media_list(None, sort, is_reversed))

        assert (search.words, search.folders, search.order) == (
            "dandy",
            [HERE.parent],
            order,
        )

    def test_the_favourite_it_was_opened_from_kept_by_its_id(self):
        kept_id = uuid4()

        assert favourite_search_of(_search_media_list(kept_id)).id == kept_id

    def test_opened_at_the_video_it_had_got_to_alone(self):
        favourite = _search_favourite(search=_search(order=ORDER_OLDEST))

        media_list = opened_search_list(favourite)

        assert [item.uri for item in media_list.items] == [HERE]
        assert media_list.source.kind == ListSourceKind.SEARCH
        assert media_list.source.location == "dandy"
        assert media_list.is_linked
        assert (media_list.sort, media_list.is_reversed) == (ListSort.MODIFIED, True)
        assert media_list.favourite_id == favourite.search.id

    def test_asked_again_as_it_was(self):
        choice = search_choice_of(_search(folders=[]), is_new_window=True)

        assert (choice.words, choice.folders, choice.is_new_window) == (
            "dandy",
            (),
            True,
        )


# making one


@pytest.fixture
def stored(monkeypatch):
    values = {"favourites": Favourites(), "favourites/sort": FavouritesSort.OWN}

    monkeypatch.setattr(
        manager_module,
        "Settings",
        lambda: SimpleNamespace(
            get=values.get,
            sync_get=values.get,
            sync_get_shared=values.get,
            set=values.__setitem__,
            sync=lambda: None,
        ),
    )

    return values


class _Blocks(list):
    """The cells open, none of them in the grid's order (no window named)."""

    def blocks_for_ids(self, _ids):
        return []


def _manager(active=None, blocks=()):
    ctx = SimpleNamespace(
        active_block=active,
        commands=MagicMock(),
        lists=MagicMock(),
        video_blocks=_Blocks(blocks),
    )
    ctx.commands.selected_cells = list

    return FavouritesManager(context=ctx)


class TestMakingOne:
    def test_a_cell_playing_a_search_makes_the_search_a_favourite(
        self, stored, monkeypatch
    ):
        asked = Mock(side_effect=lambda **kw: (kw["favourites"], (), kw["name"]))
        monkeypatch.setattr(manager_module.AddFavouriteDialog, "ask", asked)
        media_list = _search_media_list()
        block = _block(uri=NEW, position=7000, media_list=media_list)
        manager = _manager(active=block)

        manager.cmd_add_to_favourites()

        # offered under the words, not the file's name
        assert asked.call_args.kwargs["name"] == "dandy"
        (added,) = stored["favourites"].root
        assert (added.path, added.position) == (NEW, 7000)
        assert added.search.words == "dandy"
        # the list kept by it from now on
        (put,) = manager._ctx.lists.put.call_args.args
        assert put.favourite_id == added.search.id

    def test_made_again_it_replaces_itself(self, stored, monkeypatch):
        kept = _search_favourite(name="My dandy")
        stored["favourites"] = Favourites([kept])
        asked = Mock(side_effect=lambda **kw: (kw["favourites"], (), kw["name"]))
        monkeypatch.setattr(manager_module.AddFavouriteDialog, "ask", asked)
        block = _block(uri=NEW, media_list=_search_media_list(kept.search.id))

        _manager(active=block).cmd_add_to_favourites()

        assert asked.call_args.kwargs["name"] == "My dandy"
        (added,) = stored["favourites"].root
        assert (added.name, added.path, added.search.id) == (
            "My dandy",
            NEW,
            kept.search.id,
        )

    def test_a_list_of_no_search_still_makes_the_video_one(self, stored, monkeypatch):
        asked = Mock(side_effect=lambda **kw: (kw["favourites"], (), kw["name"]))
        monkeypatch.setattr(manager_module.AddFavouriteDialog, "ask", asked)
        block = _block(uri=NEW, media_list=MediaList(items=(ListItem(uri=NEW),)))

        _manager(active=block).cmd_add_to_favourites()

        (added,) = stored["favourites"].root
        assert added.search is None


class TestKeepingItsPlace:
    def test_kept_at_the_video_a_closing_cell_had_got_to(self, stored):
        kept = _search_favourite(name="My dandy")
        stored["favourites"] = Favourites([kept])
        block = _block(
            uri=NEW, position=12_000, media_list=_search_media_list(kept.search.id)
        )

        _manager().keep_search_places([block])

        (now,) = stored["favourites"].root
        assert (now.name, now.path, now.position) == ("My dandy", NEW, 12_000)
        assert now.search == kept.search

    def test_every_cell_as_the_window_closes(self, stored):
        kept = _search_favourite()
        stored["favourites"] = Favourites([kept])
        block = _block(
            uri=NEW, position=3_000, media_list=_search_media_list(kept.search.id)
        )

        _manager(blocks=[block]).keep_search_places()

        assert stored["favourites"].root[0].position == 3_000

    def test_one_taken_out_meanwhile_stays_out(self, stored):
        block = _block(uri=NEW, media_list=_search_media_list(uuid4()))

        _manager().keep_search_places([block])

        assert stored["favourites"].root == []

    def test_cells_of_no_search_favourite_change_nothing(self, stored):
        kept = _search_favourite()
        stored["favourites"] = Favourites([kept])

        _manager().keep_search_places(
            [_block(uri=NEW), _block(uri=NEW, media_list=_search_media_list())]
        )

        assert stored["favourites"].root == [kept]


# opening one


@pytest.fixture
def adder():
    parent = QWidget()
    lists = MagicMock()
    lists.add.side_effect = lambda media_list: media_list
    ctx = SimpleNamespace(
        commands=MagicMock(),
        lists=lists,
        video_blocks=SimpleNamespace(by_video_id=lambda _id: object()),
    )

    manager = AddVideosManager(context=ctx, parent=parent)
    manager.kept_parent = parent
    manager.added = []
    manager.videos_added.connect(manager.added.append)
    manager.errors = []
    manager.error.connect(manager.errors.append)

    return manager


class TestOpeningOne:
    def test_at_the_video_it_had_got_to_and_searched_again(self, adder):
        favourite = _search_favourite(position=5000)

        adder.add_favourite_videos([favourite])

        ((video,),) = adder.added
        (media_list,) = adder._ctx.lists.add.call_args.args
        assert (video.uri, video.current_position) == (HERE, 5000)
        assert (video.list_id, video.list_index) == (media_list.id, 0)
        assert media_list.favourite_id == favourite.search.id
        adder._ctx.commands.read_list_now.assert_called_once_with(media_list.id)

    def test_its_video_gone_the_search_run_from_the_start(self, adder):
        favourite = _search_favourite(path=GONE)

        adder.add_favourite_videos([favourite])

        assert adder.added == []
        assert adder.errors == []
        choice, favourite_id = adder._ctx.commands.run_search.call_args.args
        assert (choice.words, choice.is_new_window) == ("dandy", False)
        assert favourite_id == favourite.search.id

    def test_in_a_window_of_its_own_its_list_taken_along(self, stored):
        favourite = _search_favourite()
        manager = _manager()
        manager._ctx.commands.is_videos.return_value = True

        manager.open_favourites([], [[favourite]], is_here_left=True)

        (videos,) = manager._ctx.commands.open_in_new_window.call_args.args
        lists = manager._ctx.commands.open_in_new_window.call_args.kwargs["lists"]
        (video,) = videos
        assert lists[video.id].favourite_id == favourite.search.id
        assert video.list_id == lists[video.id].id


class TestShown:
    def test_with_the_search_icon_and_what_it_searches_for(self):
        dialog = ManageFavouritesDialog(Favourites([_search_favourite()]))

        item = _tree_item(dialog, 0)

        assert item.toolTip(0) == f"Search for dandy in {HERE.parent}"

    def test_in_the_menu_with_the_search_icon(self, stored):
        stored["favourites"] = Favourites(
            [_search_favourite(), FavouriteVideo(name="a", path=HERE)]
        )

        menu = _manager().menu_generator_favourites()

        assert [item["icon"] for item in menu] == ["zoom", "add-files"]


def test_a_search_favourite_nobody_could_open_before():
    # one kept before searches were: no search, read as before
    favourite = FavouriteVideo.model_validate({"name": "a", "path": str(HERE)})

    assert favourite.search is None
    assert Path(favourite.path) == HERE


class TestSavedWithOthers:
    """Add All to Favourites and Save Session keep a search as Add to
    Favourites does."""

    def test_save_session_keeps_the_search(self, stored):
        media_list = _search_media_list()
        search_cell = _block(uri=NEW, position=4_000, media_list=media_list)
        alone = _block(uri=HERE)
        manager = _manager(blocks=[search_cell, alone])
        manager._ctx.video_blocks.blocks_for_ids = lambda _ids: [search_cell, alone]

        saved = manager.session_favourites()

        assert [(f.name, f.search is not None) for f in saved] == [
            ("dandy", True),
            ("Shown title", False),
        ]
        (put,) = manager._ctx.lists.put.call_args.args
        assert put.favourite_id == saved[0].search.id

        # and opened from the session folder, a search again
        manager.save_session_favourites("Session", [saved])
        (session,) = stored["favourites"].root
        (window,) = session.items
        assert window.items[0].search == saved[0].search

    def test_add_all_keeps_the_search(self, stored, monkeypatch):
        monkeypatch.setattr(
            manager_module.AddAllFavouritesDialog,
            "ask",
            Mock(side_effect=lambda **kw: (kw["favourites"], ())),
        )
        search_cell = _block(uri=NEW, media_list=_search_media_list())
        manager = _manager(blocks=[search_cell])
        manager._ctx.video_blocks.blocks_for_ids = lambda _ids: [search_cell]

        manager.cmd_add_all_to_favourites()

        (added,) = stored["favourites"].root
        assert (added.name, added.search.words) == ("dandy", "dandy")
