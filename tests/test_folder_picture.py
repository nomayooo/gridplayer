"""A folder's tile in the Library's covers view: the covers of the videos
in it laid on it straight, not turned."""

from PyQt6.QtCore import QSize
from PyQt6.QtGui import QColor, QImage

from gridplayer.dialogs.favourites_gallery import FOLDER_PEEKS, folder_picture

RED = QColor("#ff0000")


def _red(colour: QColor) -> bool:
    return colour.red() > 200 and colour.green() < 60 and colour.blue() < 60


def _red_patches(picture: QImage) -> list[tuple[int, int, int, int, int]]:
    """Each patch of red, as (left, top, right, bottom, how many red), top
    to bottom and left to right."""

    width, height = picture.width(), picture.height()
    is_red = {
        (x, y)
        for y in range(height)
        for x in range(width)
        if _red(picture.pixelColor(x, y))
    }

    patches = []
    while is_red:
        to_see = [min(is_red, key=lambda xy: (xy[1], xy[0]))]
        is_red.discard(to_see[0])
        seen = []
        while to_see:
            x, y = to_see.pop()
            seen.append((x, y))
            for near in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if near in is_red:
                    is_red.discard(near)
                    to_see.append(near)
        xs = [x for x, _ in seen]
        ys = [y for _, y in seen]
        patches.append((min(xs), min(ys), max(xs), max(ys), len(seen)))

    return sorted(patches, key=lambda patch: (patch[1], patch[0]))


def _cover(width=160, height=90) -> QImage:
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(RED)
    return image


def test_each_cover_laid_straight():
    picture = folder_picture([_cover()] * FOLDER_PEEKS, QSize(320, 240)).toImage()

    patches = _red_patches(picture)

    assert len(patches) == FOLDER_PEEKS
    for left, top, right, bottom, count in patches:
        # an upright rectangle fills its bounds; a turned one leaves corners
        assert count == (right - left + 1) * (bottom - top + 1)


def test_side_by_side_level():
    picture = folder_picture([_cover()] * FOLDER_PEEKS, QSize(320, 240)).toImage()

    top_left, top_right, bottom_left, bottom_right = _red_patches(picture)

    assert top_left[1] == top_right[1]
    assert bottom_left[1] == bottom_right[1]
    assert top_left[0] == bottom_left[0]
    assert top_right[0] == bottom_right[0]


def test_fewer_covers_straight_too():
    picture = folder_picture([_cover(), None], QSize(320, 240)).toImage()

    ((left, top, right, bottom, count),) = _red_patches(picture)

    assert count == (right - left + 1) * (bottom - top + 1)
