"""FlareSolverr: a program of its own, run on this computer or another,
that opens a page in a real browser and hands back what the page was, for
a site that puts Cloudflare's "checking your browser" page in the way of
anything else (see utils.covers).

Asked over HTTP at the address set. Where that address is this computer's
and the program is set, it is started when it is wanted and not running,
left running while any GridPlayer is open, and stopped by the last one to
close; never one GridPlayer did not start.

Every GridPlayer holds a lock file of its own in the app's data while it
runs, so the one closing can tell whether it is the last: a lock whose
process is gone is stale, and Qt says so.
"""

import json
import logging
import os
import subprocess
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from gridplayer.params import env

_log = logging.getLogger(__name__)

# how long FlareSolverr is given to get past a check, and to start
SOLVE_TIMEOUT_S = 60
START_TIMEOUT_S = 60

# what Cloudflare's checks say on their pages
CHALLENGE_MARKERS = (
    b"<title>Just a moment...</title>",
    b"cf-browser-verification",
    b"challenge-platform",
    b"cf_chl_opt",
    b"Attention Required! | Cloudflare",
    b"cf-error-details",
)

# where the GridPlayers say they are running, and what was started
RUNNING_DIR = "running"
STARTED_FILE = "flaresolverr.json"
STARTING_LOCK = "flaresolverr-start.lock"

_LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1", "0.0.0.0")


class FlareSolverrError(Exception):
    """FlareSolverr could not be reached, or did not get past the check."""


@dataclass(frozen=True)
class Solved:
    """A page as FlareSolverr's browser had it: with the cookies and the
    browser it was had with, for whatever is fetched from the site next."""

    html: bytes
    status: int
    cookies: dict
    user_agent: str


def is_challenge(status: int, body: bytes) -> bool:
    """Whether a site answered with one of Cloudflare's checks rather than
    the page."""

    if not any(marker in body[:200_000] for marker in CHALLENGE_MARKERS):
        return False

    return status in (403, 429, 503) or b"Just a moment" in body[:5000]


def is_local(endpoint: str) -> bool:
    return (urlsplit(endpoint).hostname or "") in _LOCAL_HOSTS


def is_up(endpoint: str, timeout_s: float = 2) -> bool:
    """Whether FlareSolverr answers at the address."""

    parts = urlsplit(endpoint)
    root = f"{parts.scheme}://{parts.netloc}/"

    try:
        with _opener(endpoint).open(root, timeout=timeout_s) as response:
            return response.status == 200
    except (OSError, ValueError):
        return False


def solve(endpoint: str, url: str, proxy: str = "") -> Solved:
    """The page at the URL, through FlareSolverr's browser."""

    asked = {"cmd": "request.get", "url": url, "maxTimeout": SOLVE_TIMEOUT_S * 1000}
    if proxy:
        asked["proxy"] = {"url": proxy}

    request = urllib.request.Request(
        endpoint,
        data=json.dumps(asked).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with _opener(endpoint).open(request, timeout=SOLVE_TIMEOUT_S + 15) as response:
            answer = json.loads(response.read())
    except urllib.error.HTTPError as e:
        # it says why, in the same shape
        try:
            answer = json.loads(e.read())
        except ValueError:
            raise FlareSolverrError(f"answered {e.code}") from None
    except (OSError, ValueError) as e:
        raise FlareSolverrError(str(e) or type(e).__name__) from None

    if answer.get("status") != "ok":
        raise FlareSolverrError(answer.get("message") or "did not get past the check")

    solution = answer.get("solution") or {}

    return Solved(
        html=(solution.get("response") or "").encode("utf-8"),
        status=int(solution.get("status") or 200),
        cookies={
            cookie["name"]: cookie["value"]
            for cookie in solution.get("cookies") or []
            if "name" in cookie and "value" in cookie
        },
        user_agent=solution.get("userAgent") or "",
    )


def _opener(endpoint: str):
    # one on this computer is not reached through a proxy
    if is_local(endpoint):
        return urllib.request.build_opener(urllib.request.ProxyHandler({}))

    return urllib.request.build_opener()


# started when wanted


def ensure_running(endpoint: str, program: str) -> bool:
    """Whether FlareSolverr answers at the address: started first, from the
    program set, where it does not and the address is this computer's."""

    if is_up(endpoint):
        return True

    program_path = Path(program.strip()) if program.strip() else None

    if program_path is None or not is_local(endpoint):
        return False

    if not program_path.is_file():
        _log.warning(f"FlareSolverr program not found: {program_path}")
        return False

    from PyQt6.QtCore import QLockFile

    # one GridPlayer starting it at a time; the others wait for it
    starting = QLockFile(str(_data_dir() / STARTING_LOCK))
    if not starting.tryLock(START_TIMEOUT_S * 1000):
        return is_up(endpoint)

    try:
        if not is_up(endpoint):
            pid = _start(program_path, endpoint)
            _write_started(pid, program_path)
            _log.info(f"FlareSolverr started: {program_path} (pid {pid})")
    except OSError as e:
        _log.warning(f"FlareSolverr not started: {e}")
        return False
    finally:
        starting.unlock()

    end = time.monotonic() + START_TIMEOUT_S
    while time.monotonic() < end:
        if is_up(endpoint):
            return True
        time.sleep(0.5)

    return False


def _start(program: Path, endpoint: str) -> int:
    port = urlsplit(endpoint).port or 8191

    environment = {**os.environ, "PORT": str(port), "HOST": "127.0.0.1"}

    if env.IS_WINDOWS:
        creation = (
            subprocess.CREATE_NO_WINDOW
            | subprocess.CREATE_NEW_PROCESS_GROUP
            | subprocess.DETACHED_PROCESS
        )
        process = subprocess.Popen(
            [str(program)],
            cwd=str(program.parent),
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=creation,
            close_fds=True,
        )
    else:
        process = subprocess.Popen(
            [str(program)],
            cwd=str(program.parent),
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            close_fds=True,
        )

    return process.pid


# the GridPlayers running

_own_lock = None


def register_instance():
    """This GridPlayer said to be running, until it ends."""

    global _own_lock

    from PyQt6.QtCore import QLockFile

    folder = _data_dir() / RUNNING_DIR
    folder.mkdir(parents=True, exist_ok=True)

    lock = QLockFile(str(folder / f"{os.getpid()}.lock"))
    lock.setStaleLockTime(0)

    if lock.tryLock(0):
        _own_lock = lock


def others_running() -> bool:
    """Whether another GridPlayer is running: those gone, whose locks are
    stale, cleared away on the way."""

    from PyQt6.QtCore import QLockFile

    folder = _data_dir() / RUNNING_DIR
    own = f"{os.getpid()}.lock"

    for path in sorted(folder.glob("*.lock")) if folder.is_dir() else []:
        if path.name == own:
            continue

        other = QLockFile(str(path))
        other.setStaleLockTime(0)

        if other.tryLock(0):
            # its process gone: no longer running
            other.unlock()
            continue

        if other.error() == QLockFile.LockError.LockFailedError:
            return True

    return False


def stop_if_last():
    """FlareSolverr stopped as this GridPlayer closes, if a GridPlayer
    started it and no other is still running."""

    started = _read_started()

    if started is None or others_running():
        return

    pid, program = started

    if _is_that_program(pid, program):
        _log.info(f"Stopping FlareSolverr (pid {pid})")
        _stop(pid)

    _forget_started()


def _stop(pid: int):
    try:
        if env.IS_WINDOWS:
            # with the browsers it opened
            subprocess.run(
                ["taskkill", "/PID", str(pid), "/T", "/F"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW,
                timeout=10,
                check=False,
            )
        else:
            import signal

            os.killpg(pid, signal.SIGTERM)
    except (OSError, subprocess.SubprocessError) as e:
        _log.warning(f"FlareSolverr not stopped: {e}")


def _is_that_program(pid: int, program: str) -> bool:
    """Whether the process is still the program started, not another that
    took its number since."""

    name = Path(program).name.casefold()

    try:
        if env.IS_WINDOWS:
            said = subprocess.run(
                ["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"],
                capture_output=True,
                text=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
                timeout=10,
                check=False,
            ).stdout
        elif Path(f"/proc/{pid}/cmdline").exists():
            said = Path(f"/proc/{pid}/cmdline").read_bytes().decode(errors="replace")
        else:
            said = subprocess.run(
                ["ps", "-p", str(pid), "-o", "command="],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            ).stdout
    except (OSError, subprocess.SubprocessError):
        return False

    return name in said.casefold()


def _write_started(pid: int, program: Path):
    path = _data_dir() / STARTED_FILE
    path.write_text(json.dumps({"pid": pid, "program": str(program)}))


def _read_started() -> tuple[int, str] | None:
    try:
        said = json.loads((_data_dir() / STARTED_FILE).read_text())
        return int(said["pid"]), str(said["program"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _forget_started():
    (_data_dir() / STARTED_FILE).unlink(missing_ok=True)


def _data_dir() -> Path:
    from gridplayer.utils.app_dir import get_app_data_dir

    return get_app_data_dir()
