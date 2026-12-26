"""Which of the videos open are one and the same: the same file, a copy of
it wherever it is and whatever its name, or the same link.

Copies are told by what is in them (see utils.file_fingerprint): the same
film encoded anew is another file, and is not found.
"""

import zlib
from collections import Counter
from pathlib import Path

from gridplayer.utils.bookmarks import file_key
from gridplayer.utils.file_fingerprint import file_fingerprint
from gridplayer.utils.strm import StrmError, is_strm_file, read_strm


def video_identity(uri: Path | str) -> str:
    """The same for two videos that are one. Reads the file: not for the
    interface thread."""

    if is_strm_file(uri):
        try:
            uri = read_strm(uri)
        except (OSError, StrmError):
            return file_key(uri)

    # a file that can't be read is still told by where it is
    return file_fingerprint(uri) or file_key(uri)


def duplicate_colors(uris: list[Path | str], color_count: int) -> list[int | None]:
    """For each video, which colour those the same as it are marked in,
    None for one there is no other of.

    The order they come in makes no difference, for every window to come to
    the same colours by itself; and each set starts looking for a free one
    from its own, to mostly keep it as other sets come and go.
    """

    identities = [video_identity(uri) for uri in uris]
    repeated = sorted(key for key, n in Counter(identities).items() if n > 1)

    colors: dict[str, int] = {}

    for key in repeated:
        first = zlib.crc32(key.encode("utf-8", "surrogatepass")) % color_count
        in_turn = [(first + i) % color_count for i in range(color_count)]
        taken = set(colors.values())
        colors[key] = next((c for c in in_turn if c not in taken), first)

    return [colors.get(key) for key in identities]
