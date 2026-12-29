"""Cells moved from one player into a new window, as handed over between the
two: each as a cell dragged to another player says itself, with the list it
plays from, if it plays from one; and the name the new window goes by, if
it has one (see PlaylistManager.set_window_name), and the names down to the
favourites folder they are opened from, if they are."""

from pydantic import BaseModel, Field

from gridplayer.models.media_list import MediaList
from gridplayer.models.video import VideoBlockMime


class MovedCell(BaseModel):
    cell: VideoBlockMime
    media_list: MediaList | None = None
    # its list read again from its source there, as a playlist's is as it
    # opens: one with only the video it had got to on it so far
    is_list_to_read: bool = False


class MovedCells(BaseModel):
    cells: list[MovedCell] = Field(default_factory=list)
    title: str | None = None
    favourites_folder: list[str] | None = None
