"""A search list (Search Files) and what it is made from: what was asked
for, and a favourite of it, kept at the video it had got to."""

from gridplayer.dialogs.search_files import (
    ORDER_NAME,
    ORDER_NEWEST,
    ORDER_OLDEST,
    SearchChoice,
)
from gridplayer.models.favourites import FavouriteSearch
from gridplayer.models.media_list import ListItem, MediaList
from gridplayer.params.static import ListSort, ListSourceKind
from gridplayer.utils.file_search import search_source
from gridplayer.utils.list_order import in_order


def search_list(choice: SearchChoice, items, favourite_id=None) -> MediaList:
    """The list of what was found, in the order asked for: by name, or by
    when each was last changed; kept in that order as it is read again."""

    source = search_source(choice.words, choice.folders, choice.is_recursive)

    media_list = MediaList.read_from(choice.words, items, source)

    if choice.order in (ORDER_NEWEST, ORDER_OLDEST):
        update = {
            "sort": ListSort.MODIFIED,
            "is_reversed": choice.order == ORDER_OLDEST,
        }
    else:
        update = {"sort": ListSort.NAME}

    update["favourite_id"] = favourite_id

    return in_order(media_list.model_copy(update=update))


def is_search_list(media_list: MediaList | None) -> bool:
    return (
        media_list is not None
        and media_list.source is not None
        and media_list.source.kind == ListSourceKind.SEARCH
    )


def order_of(media_list: MediaList) -> str:
    if media_list.sort == ListSort.MODIFIED:
        return ORDER_OLDEST if media_list.is_reversed else ORDER_NEWEST

    return ORDER_NAME


def favourite_search_of(media_list: MediaList) -> FavouriteSearch:
    """A search list as a favourite keeps it: the one it was opened from,
    if it was, kept by the same id, to be put in its place."""

    source = media_list.source
    fields = {
        "words": str(source.location),
        "folders": list(source.folders),
        "is_recursive": source.is_recursive,
        "order": order_of(media_list),
    }

    if media_list.favourite_id is not None:
        fields["id"] = media_list.favourite_id

    return FavouriteSearch(**fields)


def search_choice_of(search: FavouriteSearch, is_new_window: bool) -> SearchChoice:
    return SearchChoice(
        words=search.words,
        folders=tuple(search.folders),
        is_recursive=search.is_recursive,
        order=search.order,
        is_new_window=is_new_window,
    )


def opened_search_list(favourite) -> MediaList:
    """A search favourite's list as it opens: the video it had got to alone
    on it, until the search is run again."""

    return search_list(
        search_choice_of(favourite.search, False),
        (ListItem(uri=favourite.path),),
        favourite_id=favourite.search.id,
    )
