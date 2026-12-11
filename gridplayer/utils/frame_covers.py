"""Frame covers: a picture taken from the video itself, at a random point
of it, for a video that has no cover of its own (see utils.covers).

Taken by ffmpeg somewhere between a tenth of the way in and nine tenths, past
an opening and before the credits; a frame almost all one colour (black,
a fade) tried again elsewhere, the best of a few kept. Kept once, in a
folder of the covers folder, under the file's path: the same picture every
time, until another is asked for (New Random Frame). Taken only when
asked, as covers are looked for: by Manage Favourites' Find Covers, or by
New Random Cover Frame. A cover found for the video is shown in its place:
the frame is only had where there is none.

The pure part (where in the video, the command, whether a frame is flat) is
apart from the taking, done off the GUI thread by FrameFetcher.
"""

import hashlib
import logging
import random
import subprocess
import threading
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path

from PyQt6.QtCore import QObject, Qt, pyqtSignal
from PyQt6.QtGui import QImage

from gridplayer.params import env
from gridplayer.utils import covers, ffmpeg_tool

_log = logging.getLogger(__name__)

# their folder, in the covers folder: a frame's key is its path from there,
# for covers.kept_cover and the like to read it as they read a cover
FRAMES_DIR = "frames"

# where in the video, as a share of its length
FIRST_POINT = 0.10
LAST_POINT = 0.90

# how many points are tried for one that is not flat
TRIES = 3

# no wider than this it is kept
MAX_WIDTH = 1280

# flat: its brightness varies less than this, out of 255, over the picture,
# or it is darker than this all over
FLAT_SPREAD = 12
DARK_MEAN = 16

# how long ffmpeg is given to say what is in the file, and to take a frame
PROBE_TIMEOUT_S = 20
GRAB_TIMEOUT_S = 40

# how many are taken at once
FRAMES_AT_ONCE = 2


def frame_key(path: Path) -> str:
    """What the frame of a file is kept under: its path, wherever it is
    put, a folder of its own in the covers folder."""

    said = f"frame\n{Path(path).as_posix()}"

    return f"{FRAMES_DIR}/{hashlib.sha1(said.encode('utf-8')).hexdigest()}"


def is_kept(path: Path) -> bool:
    return covers.is_kept(frame_key(path))


def is_on() -> bool:
    from gridplayer.settings import Settings

    return bool(Settings().get("covers/random_frame"))


def random_point_ms(length_ms: int | None, rng=random) -> int | None:
    """A point between a tenth and nine tenths of the way in; None for a
    video whose length is not known, its first frame taken."""

    if not length_ms or length_ms <= 0:
        return None

    return round(rng.uniform(FIRST_POINT, LAST_POINT) * length_ms)


def grab_command(ffmpeg: Path, source: Path, at_ms: int | None) -> list[str]:
    """ffmpeg made to write one frame, as a JPEG, no wider than MAX_WIDTH,
    on its output. Seeking before the input: to the keyframe before,
    then decoded up to the point, quick even in a long file."""

    command = [str(ffmpeg), "-hide_banner", "-nostdin", "-loglevel", "error"]

    if at_ms is not None:
        command += ["-ss", f"{at_ms / 1000:.3f}"]

    return [
        *command,
        "-i",
        str(source),
        "-map",
        "0:v:0",
        "-frames:v",
        "1",
        "-vf",
        f"scale='min({MAX_WIDTH},iw)':-2",
        "-q:v",
        "3",
        "-f",
        "image2pipe",
        "-c:v",
        "mjpeg",
        "pipe:1",
    ]


def spread_of(image: QImage) -> tuple[float, float]:
    """How bright it is on the whole, and how much that varies over it
    (the standard deviation), each out of 255: read off it made small."""

    # made grey after it is made small: made small, it is no longer grey
    small = image.scaled(
        32,
        32,
        Qt.AspectRatioMode.IgnoreAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    ).convertToFormat(QImage.Format.Format_Grayscale8)

    values = []
    for y in range(small.height()):
        line = small.constScanLine(y)
        line.setsize(small.bytesPerLine())
        values.extend(bytes(line)[: small.width()])

    if not values:
        return 0.0, 0.0

    mean = sum(values) / len(values)
    spread = (sum((v - mean) ** 2 for v in values) / len(values)) ** 0.5

    return mean, spread


def is_flat(image: QImage) -> bool:
    """Almost all one colour, or almost black: a fade, a title card's
    background, the dark between scenes."""

    mean, spread = spread_of(image)

    return spread < FLAT_SPREAD or mean < DARK_MEAN


def _run(command: list[str], timeout: float) -> subprocess.CompletedProcess:
    flags = subprocess.CREATE_NO_WINDOW if env.IS_WINDOWS else 0

    return subprocess.run(
        command,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=timeout,
        creationflags=flags,
        check=False,
    )


def length_ms_of(ffmpeg: Path, source: Path) -> int | None:
    from gridplayer.utils.loop_export import info_in, probe_command

    try:
        probed = _run(probe_command(ffmpeg, source), PROBE_TIMEOUT_S)
    except (OSError, subprocess.SubprocessError) as e:
        _log.info(f"Length of {source} not had: {e}")
        return None

    return info_in(probed.stderr.decode("utf-8", "replace")).length_ms


def grab_at(ffmpeg: Path, source: Path, at_ms: int | None) -> bytes | None:
    """The frame at a point, as a JPEG; None where none came."""

    try:
        grabbed = _run(grab_command(ffmpeg, source, at_ms), GRAB_TIMEOUT_S)
    except (OSError, subprocess.SubprocessError) as e:
        _log.info(f"No frame of {source} at {at_ms} ms: {e}")
        return None

    data = grabbed.stdout

    if grabbed.returncode != 0 or not data or QImage.fromData(data).isNull():
        error = grabbed.stderr.decode("utf-8", "replace").strip()[-300:]
        _log.info(f"No frame of {source} at {at_ms} ms: {error}")
        return None

    return data


def take_frame(ffmpeg: Path, source: Path, rng=random) -> bytes | None:
    """A frame from a random point of the video: tried again at another
    while it comes flat, the one that varies most kept of them; None
    where none came at all."""

    length_ms = length_ms_of(ffmpeg, source)

    best: tuple[float, bytes] | None = None

    for _ in range(TRIES if length_ms else 1):
        data = grab_at(ffmpeg, source, random_point_ms(length_ms, rng))

        if data is None:
            continue

        image = QImage.fromData(data)

        if not is_flat(image):
            return data

        _mean, spread = spread_of(image)

        if best is None or spread > best[0]:
            best = (spread, data)

    return None if best is None else best[1]


class _Ffmpeg:
    """The ffmpeg frames are taken by: the one fetched for the player, or
    the system's; on Windows, where few have one, fetched the first time
    one is needed, once a run."""

    def __init__(self):
        self._lock = threading.Lock()
        self._is_fetch_tried = False

    def path(self) -> Path | None:
        from gridplayer.utils.app_dir import get_app_data_dir

        data_dir = get_app_data_dir()

        with self._lock:
            found = ffmpeg_tool.find_ffmpeg(data_dir)

            if found is not None or not ffmpeg_tool.can_fetch():
                return found

            if self._is_fetch_tried:
                return None

            self._is_fetch_tried = True

            return self._fetched(data_dir)

    @staticmethod
    def _fetched(data_dir: Path) -> Path | None:
        from streamlink import Streamlink

        from gridplayer.utils.network import apply_to_streamlink

        session = Streamlink()
        apply_to_streamlink(session)

        _log.info("Fetching ffmpeg for frame covers")

        try:
            return ffmpeg_tool.fetch_ffmpeg(data_dir, session.http)
        except Exception as e:
            _log.warning(f"ffmpeg not fetched, no frame covers: {e}")
            return None


class FrameFetcher(QObject):
    """Frames taken off the GUI thread, a couple at a time: each kept and
    come as a picture, or None where none could be taken. One kept comes
    at once, unless another is asked for (is_again)."""

    # the frame's key, and the picture or None
    found = pyqtSignal(str, object)

    _came = pyqtSignal(str, object)

    def __init__(self, parent=None):
        super().__init__(parent)

        self._pool = ThreadPoolExecutor(
            max_workers=FRAMES_AT_ONCE, thread_name_prefix="frame"
        )
        self._asked: dict[str, Future] = {}
        # those none could be taken of, not tried again this run unless asked
        self._failed: set[str] = set()
        self._ffmpeg = _Ffmpeg()

        self._came.connect(self._on_came)

    def frame(self, path: Path, is_again: bool = False) -> str:
        """Taken, unless it is kept or being taken: the key it comes as."""

        key = frame_key(path)

        if key in self._asked:
            return key

        if not is_again:
            image = _kept_image(key)

            if image is not None:
                self.found.emit(key, image)
                return key

            if key in self._failed:
                self.found.emit(key, None)
                return key

        self._failed.discard(key)
        self._asked[key] = self._pool.submit(self._take, key, Path(path))

        return key

    def is_asked(self, key: str) -> bool:
        return key in self._asked

    def cancel(self, key: str) -> bool:
        """Not taken, if it is still waiting to be: whether it was."""

        future = self._asked.get(key)

        if future is None or not future.cancel():
            return False

        del self._asked[key]

        return True

    def stop(self):
        self._pool.shutdown(wait=False, cancel_futures=True)

    def _take(self, key: str, path: Path):
        image = None

        try:
            ffmpeg = self._ffmpeg.path()

            if ffmpeg is None:
                _log.info("No ffmpeg, no frame covers")
            elif path.is_file():
                data = take_frame(ffmpeg, path)

                if data is not None:
                    covers.keep_cover(key, data)
                    # a QImage made here and handed over: not tied to a thread
                    image = QImage.fromData(data)
        except Exception:
            _log.exception("Frame not taken")

        self._came.emit(key, image)

    def _on_came(self, key: str, image):
        self._asked.pop(key, None)

        if image is None or image.isNull():
            self._failed.add(key)
            image = None

        self.found.emit(key, image)


def _kept_image(key: str) -> QImage | None:
    data = covers.kept_cover(key)

    if data is None:
        return None

    image = QImage.fromData(data)

    return None if image.isNull() else image


_fetcher: FrameFetcher | None = None


def fetcher() -> FrameFetcher:
    """The one for the player."""

    global _fetcher

    if _fetcher is None:
        _fetcher = FrameFetcher()

    return _fetcher
