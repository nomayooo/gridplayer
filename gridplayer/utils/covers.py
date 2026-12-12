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
import json
import logging
import re
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote, quote_plus, urljoin

from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtGui import QImage

from gridplayer.models.cover_sources import CoverSource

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
    """Which files have covers, and where they are looked for, each site in
    turn: the settings."""

    pattern: str
    sources: tuple[CoverSource, ...] = ()
    # taken out of the name before it is searched for (see search_name)
    removals: tuple[str, ...] = ()

    @property
    def usable_sources(self) -> tuple[CoverSource, ...]:
        return tuple(source for source in self.sources if source.is_set)

    @property
    def is_set(self) -> bool:
        return bool(self.pattern.strip() and self.usable_sources)


def rule_from_settings() -> CoverRule:
    from gridplayer.settings import Settings

    settings = Settings()

    return CoverRule(
        pattern=settings.get("covers/path_pattern"),
        sources=tuple(settings.get("covers/sources")),
        removals=tuple(settings.get("covers/name_removals")),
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


# left at the ends of a name once text is taken out of it: hello.1080p
# without 1080p is hello., searched for as hello
NAME_EDGES = " \t.-_"


def search_name(name: str, removals) -> str:
    """The name searched for: each of the removals taken out of it wherever
    it is, whatever the case, as it is written (not a pattern), the longest
    first, so that .1080p goes whole even with 1080p there too; then the
    spaces left doubled made one, and the dots, dashes, underscores and
    spaces left at its ends taken off. The name as it is where none is in
    it, or where nothing would be left."""

    searched = name

    for removal in sorted({r for r in removals if r.strip()}, key=len, reverse=True):
        searched = re.sub(re.escape(removal), "", searched, flags=re.IGNORECASE)

    if searched == name:
        return name

    searched = re.sub(r"\s{2,}", " ", searched).strip(NAME_EDGES)

    return searched or name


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
    against the page's own address. None for none.

    A site that answers in JSON (an API) is read by field instead: the
    selector is then the path to the field, see json_link_in."""

    data = json_of(page)

    if data is not None:
        return json_link_in(data, selector, page_url)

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


def json_of(page: str | bytes):
    """What a page in JSON holds; None for a page that is not JSON."""

    text = page.decode("utf-8", "replace") if isinstance(page, bytes) else page
    text = text.lstrip("\ufeff \t\r\n")

    if not text.startswith(("{", "[")):
        return None

    try:
        return json.loads(text)
    except ValueError:
        return None


def json_paths(selector: str) -> list[str]:
    """The paths a selector for JSON names, each tried in turn: commas
    between them, dots between the fields of each, a number for a place
    in a list (images.jacket_image.large2, items.0.cover)."""

    return [path.strip() for path in selector.split(",") if path.strip()]


def json_value_at(data, path: str):
    """The value at a path, or None where it leads nowhere."""

    for field in path.split("."):
        field = field.strip()

        if isinstance(data, dict):
            data = data.get(field)
        elif isinstance(data, list) and field.lstrip("-").isdigit():
            index = int(field)
            data = data[index] if -len(data) <= index < len(data) else None
        else:
            return None

        if data is None:
            return None

    return data


def json_link_in(data, selector: str, page_url: str) -> str | None:
    """The first of the paths that leads to a link, made whole against
    the page's address; a blank value passed over, as r18.dev's "large"
    can be."""

    for path in json_paths(selector):
        value = json_value_at(data, path)

        if isinstance(value, str) and value.strip():
            return urljoin(page_url, value.strip())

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
    """What a cover is kept under: a file of the same name has the same
    cover, wherever it is, and whichever site it was found on. One kept as
    it was before there could be several sites is taken as it."""

    key = hashlib.sha1(f"cover\n{name}".encode()).hexdigest()

    _adopt_old_cover(rule, name, key)

    return key


# the names whose covers kept the old way have been looked for, by folder
_adopted: set[tuple[Path, str]] = set()


def _adopt_old_cover(rule: CoverRule, name: str, key: str) -> None:
    """A cover kept under its search and selector, as each was kept when
    there was one site, kept under its name alone."""

    folder = covers_dir()

    if (folder, name) in _adopted:
        return

    _adopted.add((folder, name))

    if (folder / key).exists():
        return

    for source in rule.sources:
        said = f"{source.search_url.strip()}\n{source.selector.strip()}\n{name}"
        old = folder / hashlib.sha1(said.encode("utf-8")).hexdigest()

        try:
            old.rename(folder / key)
        except OSError:
            continue

        return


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
        path = folder / key
        # a frame cover's key has its folder in it (utils.frame_covers)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    except OSError as e:
        _log.warning(f"Cover not kept: {e}")


def find_cover(
    rule: CoverRule, name: str, client=None, is_again: bool = False
) -> bytes | None:
    """The cover for a file of this name: kept, or else searched for,
    fetched and kept. None where none is found.

    Again: searched for even if one is kept, the one found kept in its
    place, the one kept still had where none is."""

    data, _ = look_for_cover(rule, name, client, is_again)

    return data


def look_for_cover(
    rule: CoverRule, name: str, client=None, is_again: bool = False
) -> tuple[bytes | None, bool]:
    """As find_cover, and whether it was found by searching just now."""

    key = cover_key(rule, name)

    data = kept_cover(key)

    if data is not None and not _is_picture(data):
        data = None

    if data is not None and not is_again:
        return data, False

    found = _searched_cover(rule, name, client)

    if found is None:
        return data, False

    keep_cover(key, found)

    return found, True


def _searched_cover(rule: CoverRule, name: str, client=None) -> bytes | None:
    """Each site in turn, until one has it."""

    if client is None:
        client = CoverClient.from_settings()

    # kept under the name as it is still (cover_key), for a cover kept to
    # stay the file's whatever is taken out of the name
    name = search_name(name, rule.removals)

    for source in rule.usable_sources:
        found = _searched_on(source, name, client)

        if found is not None:
            return found

    return None


def _searched_on(source: CoverSource, name: str, client) -> bytes | None:
    page_url = search_url_for(source.search_url, name)
    page = client.page(page_url)

    if not page.is_ok:
        _log.info(f"Cover search failed: {page_url}: {page.why}")
        return None

    link = cover_link_in(page.data, source.selector, page_url)

    if link is None:
        _log.info(f"No cover on {page_url} for {source.selector!r}")
        return None

    picture = client.get(link, MAX_COVER_BYTES)

    if not picture.is_ok or not _is_picture(picture.data):
        _log.info(f"Cover at {link} is not a picture: {picture.why}")
        return None

    return picture.data


# a page's own picture, where a link to a page is given for a cover
PAGE_PICTURE_SELECTOR = 'meta[property="og:image"], meta[name="twitter:image"]'


def picture_at(url: str, client=None) -> tuple[bytes | None, str]:
    """The picture a link given for a cover is of (Set Cover from URL),
    and why there is none: the picture itself; or a page's own, the one it
    gives to be shown for it where it is shared; or a picture file on this
    computer, by its path or a file:// link."""

    url = url.strip()

    if not url:
        return None, "no link"

    local = _local_path(url)

    if local is not None:
        try:
            data = local.read_bytes()
        except OSError as e:
            return None, str(e)

        if not _is_picture(data):
            return None, "not a picture"

        return data, ""

    if client is None:
        client = CoverClient.from_settings()

    fetched = client.get(url, MAX_COVER_BYTES)

    if not fetched.is_ok:
        if fetched.is_blocked and client.has_flaresolverr:
            fetched = client.page(url)
        if not fetched.is_ok:
            return None, fetched.why

    if _is_picture(fetched.data):
        return fetched.data, ""

    link = cover_link_in(fetched.data, PAGE_PICTURE_SELECTOR, url)

    if link is None:
        return None, "not a picture, nor a page with one of its own"

    picture = client.get(link, MAX_COVER_BYTES)

    if not picture.is_ok or not _is_picture(picture.data):
        return None, f"the page's picture at {link}: {picture.why or 'not a picture'}"

    return picture.data, ""


def _local_path(url: str) -> Path | None:
    if url.casefold().startswith("file:"):
        from PyQt6.QtCore import QUrl

        return Path(QUrl(url).toLocalFile())

    if "://" in url:
        return None

    path = Path(url.strip('"'))

    return path if path.is_absolute() else None


def _is_picture(data: bytes) -> bool:
    return not QImage.fromData(data).isNull()


@dataclass(frozen=True)
class Fetched:
    """What came back for a URL: the status and the body; or why nothing
    did. Whether it was a check of Cloudflare's in the way, and whether it
    came through FlareSolverr."""

    status: int = 0
    data: bytes = b""
    error: str = ""
    is_blocked: bool = False
    is_solved: bool = False

    @property
    def is_ok(self) -> bool:
        return not self.error and not self.is_blocked and 0 < self.status < 400

    @property
    def why(self) -> str:
        if self.error:
            return self.error
        if self.is_blocked:
            return "blocked by Cloudflare"
        return f"answered {self.status}"


# the cookies and the browser FlareSolverr got past a site's check with, by
# its host: sent with what is fetched from it next, for the rest of the run
_cleared: dict[str, tuple[dict, str]] = {}


class CoverClient:
    """Fetches for the cover search: as Chrome does, where curl_cffi is
    there (not in the 32-bit Windows build), through the network settings
    and with the cookies; a page Cloudflare checks fetched again through
    FlareSolverr, if it is set."""

    def __init__(
        self,
        net_opts=None,
        is_cookies=True,
        flaresolverr_url: str = "",
        flaresolverr_program: str = "",
    ):
        self._net_opts = net_opts
        self._is_cookies = is_cookies
        self._flaresolverr_url = flaresolverr_url.strip()
        self._flaresolverr_program = flaresolverr_program.strip()

    @classmethod
    def from_settings(cls) -> "CoverClient":
        from gridplayer.settings import Settings

        settings = Settings()

        return cls(
            is_cookies=settings.get("cookies/enabled"),
            flaresolverr_url=settings.get("covers/flaresolverr_url"),
            flaresolverr_program=settings.get("covers/flaresolverr_path"),
        )

    @property
    def has_flaresolverr(self) -> bool:
        return bool(self._flaresolverr_url)

    def page(self, url: str) -> Fetched:
        """A page: through FlareSolverr where Cloudflare's check is in the
        way and it is set."""

        fetched = self.get(url, MAX_PAGE_BYTES)

        if not fetched.is_blocked or not self._flaresolverr_url:
            return fetched

        return self._solve(url)

    def get(self, url: str, limit: int) -> Fetched:
        try:
            status, data = self._http_get(url, limit + 1)
        except Exception as e:
            return Fetched(error=str(e) or type(e).__name__)

        if len(data) > limit:
            return Fetched(status=status, error="too large")

        from gridplayer.utils.flaresolverr import is_challenge

        return Fetched(status=status, data=data, is_blocked=is_challenge(status, data))

    def _solve(self, url: str) -> Fetched:
        from gridplayer.utils import flaresolverr

        if not flaresolverr.ensure_running(
            self._flaresolverr_url, self._flaresolverr_program
        ):
            return Fetched(
                error=f"FlareSolverr not running at {self._flaresolverr_url}",
                is_blocked=True,
            )

        try:
            solved = flaresolverr.solve(
                self._flaresolverr_url, url, proxy=self._opts().proxy
            )
        except flaresolverr.FlareSolverrError as e:
            return Fetched(error=f"FlareSolverr: {e}", is_blocked=True)

        _cleared[_host(url)] = (solved.cookies, solved.user_agent)

        return Fetched(
            status=solved.status,
            data=solved.html,
            is_blocked=flaresolverr.is_challenge(solved.status, solved.html),
            is_solved=True,
        )

    def _opts(self):
        if self._net_opts is not None:
            return self._net_opts

        from gridplayer.utils.network import network_opts

        return network_opts()

    def _http_get(self, url: str, limit: int) -> tuple[int, bytes]:
        try:
            from curl_cffi import requests as curl_requests
        except ImportError:
            return self._streamlink_get(url, limit)

        opts = self._opts()
        cleared_cookies, cleared_agent = _cleared.get(_host(url), ({}, ""))

        session = curl_requests.Session(
            impersonate="chrome",
            timeout=opts.timeout or 20,
            verify=opts.verify_tls,
            trust_env=opts.use_env,
            proxies={"http": opts.proxy, "https": opts.proxy} if opts.proxy else None,
        )

        try:
            jar = self._jar()
            if jar is not None:
                for cookie in jar:
                    session.cookies.set(
                        cookie.name, cookie.value or "", domain=cookie.domain
                    )

            for name, value in cleared_cookies.items():
                session.cookies.set(name, value, domain=_host(url))

            user_agent = cleared_agent or opts.user_agent
            headers = {"User-Agent": user_agent} if user_agent else None

            response = session.get(url, headers=headers, stream=True)

            try:
                data = bytearray()
                for chunk in response.iter_content():
                    data += chunk
                    if len(data) >= limit:
                        break
                return response.status_code, bytes(data[:limit])
            finally:
                response.close()
        finally:
            session.close()

    def _streamlink_get(self, url: str, limit: int) -> tuple[int, bytes]:
        from streamlink import Streamlink

        from gridplayer.utils.network import configure_session, fetch_capped

        session = Streamlink()
        configure_session(session, self._net_opts)

        cleared_cookies, cleared_agent = _cleared.get(_host(url), ({}, ""))
        headers = {"User-Agent": cleared_agent} if cleared_agent else {}

        return fetch_capped(
            session, url, limit, headers=headers, cookies=cleared_cookies or None
        )

    def _jar(self):
        if not self._is_cookies:
            return None

        from gridplayer.utils.cookies import cookie_store, jar_or_none

        return jar_or_none(cookie_store().jar)


def _host(url: str) -> str:
    from urllib.parse import urlsplit

    return (urlsplit(url).hostname or "").casefold()


class CoverFetcher(QObject):
    """Covers looked up off the GUI thread, a couple at a time, each once
    a run: those found as pictures, those not as None. Looked up again
    when asked to (Manage Favourites' Find Cover)."""

    # the key, and the picture or None
    found = pyqtSignal(str, object)
    # the key, and whether it was found by searching just now; after found
    searched = pyqtSignal(str, bool)
    # a cover set from a link (set_from_url) could not be: its key and why
    not_set = pyqtSignal(str, str)

    _came = pyqtSignal(str, object, bool)
    _not_set = pyqtSignal(str, str)

    def __init__(self, parent=None):
        super().__init__(parent)

        self._pool = ThreadPoolExecutor(
            max_workers=COVERS_AT_ONCE, thread_name_prefix="cover"
        )
        self._found: dict[str, QImage | None] = {}
        # those being looked up, or waiting to be
        self._asked: dict[str, Future] = {}

        self._came.connect(self._on_came)
        self._not_set.connect(self._on_not_set)

    def cover(self, rule: CoverRule, name: str, is_again: bool = False) -> str:
        """Looked up, unless it has been: the key it comes as. Found before,
        it comes again at once. Again: searched for anew, even if found or
        kept (see find_cover)."""

        key = cover_key(rule, name)

        if key in self._asked:
            return key

        # one kept comes at once, not waiting behind searches that may take
        # minutes; one that is not a picture is searched for
        if not is_again and key not in self._found:
            image = _kept_image(key)

            if image is not None:
                self._on_came(key, image, False)
                return key

        if key in self._found and not is_again:
            self.found.emit(key, self._found[key])
        else:
            self._asked[key] = self._pool.submit(
                self._look_up, key, rule, name, is_again
            )

        return key

    def set_from_url(self, rule: CoverRule, name: str, url: str) -> str:
        """The cover of a file of this name set to the picture at a link
        (see picture_at), kept in place of any kept before: come as found,
        and searched (True); or else said not_set, with why, the one kept
        before still had, then searched (False). The key it comes as."""

        key = cover_key(rule, name)

        if key in self._asked:
            self.cancel(key)

        self._asked[key] = self._pool.submit(self._fetch_url, key, url)

        return key

    def set_from_image(self, rule: CoverRule, name: str, data: bytes) -> str:
        """The cover of a file of this name set to this picture, kept in
        place of any kept before: come as found, and searched (True), at
        once. The key it comes as."""

        key = cover_key(rule, name)

        if key in self._asked:
            self.cancel(key)

        keep_cover(key, data)
        self._on_came(key, QImage.fromData(data), True)

        return key

    def _fetch_url(self, key: str, url: str):
        try:
            data, why = picture_at(url)
        except Exception as e:
            _log.exception("Cover not fetched from a link")
            data, why = None, str(e) or type(e).__name__

        if data is None:
            self._not_set.emit(key, why)
            return

        keep_cover(key, data)
        self._came.emit(key, QImage.fromData(data), True)

    def _on_not_set(self, key: str, why: str):
        self._asked.pop(key, None)

        self.not_set.emit(key, why)
        # the one kept before, if any, still had
        self._found[key] = _kept_image(key)
        self.searched.emit(key, False)

    def is_asked(self, key: str) -> bool:
        return key in self._asked

    def cancel(self, key: str) -> bool:
        """Not looked up, if it is still waiting to be: whether it was."""

        future = self._asked.get(key)

        if future is None or not future.cancel():
            return False

        del self._asked[key]

        return True

    def stop(self):
        self._pool.shutdown(wait=False, cancel_futures=True)

    def _look_up(self, key: str, rule: CoverRule, name: str, is_again: bool):
        try:
            data, is_new = look_for_cover(rule, name, is_again=is_again)
        except Exception:
            _log.exception("Cover not looked up")
            data, is_new = None, False

        # a QImage made here and handed over: it is not tied to a thread
        image = QImage.fromData(data) if data else None

        self._came.emit(key, image, is_new)

    def _on_came(self, key: str, image, is_new: bool):
        self._asked.pop(key, None)
        self._found[key] = image

        self.found.emit(key, image)
        self.searched.emit(key, is_new)


def _kept_image(key: str) -> QImage | None:
    data = kept_cover(key)

    if data is None:
        return None

    image = QImage.fromData(data)

    return None if image.isNull() else image


_fetcher: CoverFetcher | None = None


def fetcher() -> CoverFetcher:
    """The one for the player."""

    global _fetcher

    if _fetcher is None:
        _fetcher = CoverFetcher()

    return _fetcher
