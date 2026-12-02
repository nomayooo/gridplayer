"""Covers: a picture shown on a video's cell, opened paused from Favourites
or a playlist, until it is first played.

Looked up for a file whose path matches the pattern set: the file's name
added to the search URL set, the page that comes back read for the picture
the CSS selector set points at, and that picture kept in the covers folder
of the app's data, so it is fetched once.

The pure part (what matches, the URL asked, the picture's link on a page)
is apart from the fetching, done off the GUI thread by CoverFetcher.
"""

import fnmatch
import hashlib
import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote, quote_plus, urljoin

from PyQt5.QtCore import QObject, pyqtSignal
from PyQt5.QtGui import QImage

_log = logging.getLogger(__name__)

# where the file's name goes in the search URL, if it says; else at its end
NAME_PLACEHOLDER = "{name}"

# their folder in the app's data
COVERS_DIR = "covers"

# a page or a picture larger than this is not one to read
MAX_PAGE_BYTES = 5 * 1024 * 1024
MAX_COVER_BYTES = 10 * 1024 * 1024

# the attributes of the element picked that may hold the picture's link,
# the first there taken: an <img>'s, a lazily loaded one's, a link's, a
# <meta property="og:image">'s
LINK_ATTRIBUTES = ("src", "data-src", "data-original", "srcset", "href", "content")

# how many are looked up at once
COVERS_AT_ONCE = 2


@dataclass(frozen=True)
class CoverRule:
    """Which files have covers, and how they are found: the settings."""

    pattern: str
    search_url: str
    selector: str

    @property
    def is_set(self) -> bool:
        return bool(
            self.pattern.strip() and self.search_url.strip() and self.selector.strip()
        )


def rule_from_settings() -> CoverRule:
    from gridplayer.settings import Settings

    settings = Settings()

    return CoverRule(
        pattern=settings.get("covers/path_pattern"),
        search_url=settings.get("covers/search_url"),
        selector=settings.get("covers/image_selector"),
    )


def is_matching(path: Path, pattern: str) -> bool:
    """Whether a file's path matches: containing the text, whatever the
    case, wherever it is ("birthday" for D:\\Videos\\Birthday 2024\\a.mp4 and
    /mnt/b/birthday/x.mkv alike); or, with * or ? in it, matching it as a
    wildcard pattern against the whole path."""

    pattern = pattern.strip()

    if not pattern:
        return False

    text = path.as_posix().casefold()
    pattern = pattern.replace("\\", "/").casefold()

    if any(char in pattern for char in "*?["):
        return fnmatch.fnmatchcase(text, pattern)

    return pattern in text


def search_url_for(template: str, name: str) -> str:
    """The URL a cover is searched for at: the name in place of {name}, or
    else added to the end, as a query string's last value. In a query a
    space is +, in the path before it %20."""

    template = template.strip()

    if NAME_PLACEHOLDER not in template:
        return template + quote_plus(name)

    path, is_query, query = template.partition("?")

    path = path.replace(NAME_PLACEHOLDER, quote(name, safe=""))
    query = query.replace(NAME_PLACEHOLDER, quote_plus(name))

    return path + is_query + query


def cover_link_in(page: str | bytes, selector: str, page_url: str) -> str | None:
    """The link to the picture on a page: the first element the selector
    picks, by the first of its attributes that holds one, made whole
    against the page's own address. None for none."""

    from cssselect import SelectorError

    try:
        picked = elements_picked(page, selector)
    except SelectorError as e:
        _log.warning(f"Cover selector not understood: {selector!r}: {e}")
        return None

    for element in picked:
        link = link_of(element, page_url)
        if link is not None:
            return link

    return None


def elements_picked(page: str | bytes, selector: str) -> list:
    """The elements of a page the selector picks; none for a page that
    cannot be read. A selector not understood raises SelectorError."""

    import lxml.html

    try:
        document = lxml.html.fromstring(page)
    except (ValueError, lxml.etree.ParserError):
        return []

    return document.cssselect(selector.strip())


def link_of(element, page_url: str) -> str | None:
    """The link an element holds, by the first of its attributes that has
    one, made whole against the page's address."""

    for attribute in LINK_ATTRIBUTES:
        value = (element.get(attribute) or "").strip()

        if attribute == "srcset" and value:
            # the first of its pictures
            value = value.split(",")[0].strip().split(" ")[0]

        if value and not value.startswith("data:"):
            return urljoin(page_url, value)

    return None


def cover_key(rule: CoverRule, name: str) -> str:
    """What a cover is kept under: the same name searched the same way is
    the same cover, wherever the file is."""

    said = f"{rule.search_url.strip()}\n{rule.selector.strip()}\n{name}"

    return hashlib.sha1(said.encode("utf-8")).hexdigest()


def covers_dir() -> Path:
    from gridplayer.utils.app_dir import get_app_data_dir

    return get_app_data_dir() / COVERS_DIR


def is_kept(key: str) -> bool:
    return (covers_dir() / key).is_file()


def kept_cover(key: str) -> bytes | None:
    path = covers_dir() / key

    try:
        return path.read_bytes()
    except OSError:
        return None


def keep_cover(key: str, data: bytes) -> None:
    folder = covers_dir()

    try:
        folder.mkdir(parents=True, exist_ok=True)
        (folder / key).write_bytes(data)
    except OSError as e:
        _log.warning(f"Cover not kept: {e}")


def find_cover(rule: CoverRule, name: str, session=None) -> bytes | None:
    """The cover for a file of this name: kept, or else searched for,
    fetched and kept. None where none is found."""

    key = cover_key(rule, name)

    data = kept_cover(key)

    if data is not None and _is_picture(data):
        return data

    if session is None:
        session = _session()

    page_url = search_url_for(rule.search_url, name)
    page = _fetch(session, page_url, MAX_PAGE_BYTES)

    if page is None:
        return None

    link = cover_link_in(page, rule.selector, page_url)

    if link is None:
        _log.info(f"No cover on {page_url} for {rule.selector!r}")
        return None

    data = _fetch(session, link, MAX_COVER_BYTES)

    if data is None or not _is_picture(data):
        _log.info(f"Cover at {link} is not a picture")
        return None

    keep_cover(key, data)

    return data


def _fetch(session, url: str, limit: int) -> bytes | None:
    from gridplayer.utils.network import fetch_capped

    try:
        status, data = fetch_capped(session, url, limit + 1)
    except Exception as e:
        _log.info(f"Cover search failed: {url}: {e}")
        return None

    if status >= 400 or len(data) > limit:
        _log.info(f"Cover search failed: {url}: {status}, {len(data)} bytes")
        return None

    return data


def _is_picture(data: bytes) -> bool:
    return not QImage.fromData(data).isNull()


def _session():
    from streamlink import Streamlink

    from gridplayer.utils.network import configure_session

    session = Streamlink()
    configure_session(session)

    return session


class CoverFetcher(QObject):
    """Covers looked up off the GUI thread, a couple at a time, each once
    a run: those found as pictures, those not as None."""

    # the key, and the picture or None
    found = pyqtSignal(str, object)

    _came = pyqtSignal(str, object)

    def __init__(self, parent=None):
        super().__init__(parent)

        self._pool = ThreadPoolExecutor(
            max_workers=COVERS_AT_ONCE, thread_name_prefix="cover"
        )
        self._found: dict[str, QImage | None] = {}
        self._asked: set[str] = set()

        self._came.connect(self._on_came)

    def cover(self, rule: CoverRule, name: str) -> str:
        """Looked up, unless it has been: the key it comes as. Found before,
        it comes again at once."""

        key = cover_key(rule, name)

        if key in self._found:
            self.found.emit(key, self._found[key])
        elif key not in self._asked:
            self._asked.add(key)
            self._pool.submit(self._look_up, key, rule, name)

        return key

    def stop(self):
        self._pool.shutdown(wait=False, cancel_futures=True)

    def _look_up(self, key: str, rule: CoverRule, name: str):
        try:
            data = find_cover(rule, name)
        except Exception:
            _log.exception("Cover not looked up")
            data = None

        # a QImage made here and handed over: it is not tied to a thread
        image = QImage.fromData(data) if data else None

        self._came.emit(key, image)

    def _on_came(self, key: str, image):
        self._asked.discard(key)
        self._found[key] = image

        self.found.emit(key, image)


_fetcher: CoverFetcher | None = None


def fetcher() -> CoverFetcher:
    """The one for the player."""

    global _fetcher

    if _fetcher is None:
        _fetcher = CoverFetcher()

    return _fetcher
