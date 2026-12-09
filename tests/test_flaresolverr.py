"""FlareSolverr for a site Cloudflare checks: the check told from a page,
FlareSolverr asked and what it got reused, started when wanted and stopped
by the last GridPlayer to close."""

import json
import os
import socket
import stat
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from PyQt6.QtCore import QBuffer, QIODevice
from PyQt6.QtGui import QColor, QImage

from gridplayer.models.cover_sources import CoverSource
from gridplayer.utils import covers, flaresolverr
from gridplayer.utils.covers import CoverClient, CoverRule, find_cover
from gridplayer.utils.covers_checkup import CoverCheckup

CHALLENGE = (
    b"<!DOCTYPE html><html><head><title>Just a moment...</title></head>"
    b'<body><script src="/cdn-cgi/challenge-platform/h/b/orchestrate"></script>'
    b"</body></html>"
)


def _png() -> bytes:
    image = QImage(8, 8, QImage.Format.Format_RGB32)
    image.fill(QColor("red"))
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(buffer.data())


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(flaresolverr, "_data_dir", lambda: tmp_path)
    monkeypatch.setattr(covers, "covers_dir", lambda: tmp_path / "covers")
    monkeypatch.setattr(covers, "_cleared", {})
    return tmp_path


class TestTheCheck:
    def test_cloudflares_page(self):
        assert flaresolverr.is_challenge(403, CHALLENGE)
        assert flaresolverr.is_challenge(503, CHALLENGE)

    def test_not_a_page_that_mentions_it(self):
        page = b"<html><title>Results</title><p>cf_chl_opt explained</p></html>"

        assert not flaresolverr.is_challenge(200, page)

    def test_not_a_plain_error(self):
        assert not flaresolverr.is_challenge(403, b"<html>Forbidden</html>")


@pytest.fixture
def site(serving):
    """A site behind Cloudflare: the search page is its check unless the
    cookie FlareSolverr got past it with is sent, with its browser; the
    picture likewise."""

    asked = []

    class Site(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            asked.append((self.path, self.headers.get("User-Agent", "")))
            cleared = "cf_clearance=ok" in (self.headers.get("Cookie") or "")
            same_browser = self.headers.get("User-Agent") == "FlareSolverr Chrome"

            if self.path.startswith("/open/"):
                body, status = b'<div class="r"><img src="/pic.png"></div>', 200
            elif not (cleared and same_browser):
                body, status = CHALLENGE, 403
            elif self.path.startswith("/search/"):
                body, status = b'<div class="r"><img src="/pic.png"></div>', 200
            else:
                body, status = _png(), 200

            if self.path == "/pic.png" and not (cleared and same_browser):
                body, status = CHALLENGE, 403
            elif self.path == "/pic.png":
                body, status = _png(), 200

            self.send_response(status)
            self.end_headers()
            self.wfile.write(body)

    server = serving(ThreadingHTTPServer(("127.0.0.1", 0), Site))
    return f"http://127.0.0.1:{server.server_address[1]}", asked


@pytest.fixture
def solver(serving):
    """FlareSolverr: answering for the site as its browser would."""

    asked = []

    class Solver(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"msg": "FlareSolverr is ready!"}')

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            asked.append(body)
            answer = {
                "status": "ok",
                "solution": {
                    "url": body["url"],
                    "status": 200,
                    "response": '<div class="r"><img src="/pic.png"></div>',
                    "cookies": [{"name": "cf_clearance", "value": "ok"}],
                    "userAgent": "FlareSolverr Chrome",
                },
            }
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps(answer).encode())

    server = serving(ThreadingHTTPServer(("127.0.0.1", 0), Solver))
    return f"http://127.0.0.1:{server.server_address[1]}/v1", asked


def _rule(base, path="search"):
    return CoverRule(
        "x", (CoverSource(search_url=f"{base}/{path}/{{name}}", selector="div.r img"),)
    )


class TestTheSearch:
    def test_as_chrome_does_where_nothing_is_in_the_way(self, site, data_dir):
        base, asked = site

        assert find_cover(_rule(base, "open"), "emma", CoverClient()) is None
        # the page, as Chrome: the picture is behind the check
        assert "Chrome" in asked[0][1]

    def test_through_flaresolverr_and_its_cookies_after(self, site, solver, data_dir):
        base, _site_asked = site
        endpoint, solver_asked = solver

        data = find_cover(_rule(base), "emma", CoverClient(flaresolverr_url=endpoint))

        assert data == _png()
        assert solver_asked[0]["url"] == f"{base}/search/emma"
        assert solver_asked[0]["cmd"] == "request.get"

    def test_blocked_without_it(self, site, data_dir):
        base, _ = site

        page = CoverClient().page(f"{base}/search/emma")

        assert page.is_blocked
        assert not page.is_ok

    def test_flaresolverr_not_there(self, site, data_dir):
        base, _ = site

        page = CoverClient(flaresolverr_url="http://127.0.0.1:9/v1").page(
            f"{base}/search/emma"
        )

        assert page.is_blocked
        assert "not running" in page.error


class TestTheCheckup:
    def _run(self, rule, client):
        checkup = CoverCheckup(rule, "emma", client)
        return [check.run() for check in checkup.checks]

    def test_blocked_said_with_what_to_do(self, site, data_dir):
        base, _ = site

        results = self._run(_rule(base), CoverClient())

        assert results[1].summary == "Blocked by Cloudflare's bot check"
        assert "FlareSolverr" in results[1].hint

    def test_got_past_with_flaresolverr(self, site, solver, data_dir):
        base, _ = site
        endpoint, _ = solver

        results = self._run(_rule(base), CoverClient(flaresolverr_url=endpoint))

        assert [r.status.value for r in results] == ["passed"] * 4
        assert "FlareSolverr" in results[1].summary


class TestFlareSolverr:
    def test_its_answer(self, solver):
        endpoint, _ = solver

        solved = flaresolverr.solve(endpoint, "https://site.example/")

        assert solved.cookies == {"cf_clearance": "ok"}
        assert solved.user_agent == "FlareSolverr Chrome"
        assert solved.status == 200

    def test_up(self, solver):
        assert flaresolverr.is_up(solver[0])
        assert not flaresolverr.is_up("http://127.0.0.1:9/v1")

    def test_this_computers(self):
        assert flaresolverr.is_local("http://localhost:8191/v1")
        assert flaresolverr.is_local("http://127.0.0.1:8191/v1")
        assert not flaresolverr.is_local("http://192.168.1.20:8191/v1")


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def program(tmp_path):
    """A stand-in for flaresolverr: answering on PORT as it does."""

    path = tmp_path / "bin" / "flaresolverr"
    path.parent.mkdir()
    path.write_text(
        f"#!{sys.executable}\n"
        "import os\n"
        "from http.server import BaseHTTPRequestHandler, HTTPServer\n"
        "class H(BaseHTTPRequestHandler):\n"
        "    def do_GET(self):\n"
        "        self.send_response(200); self.end_headers()\n"
        "    def log_message(self, *a): pass\n"
        "HTTPServer((os.environ['HOST'], int(os.environ['PORT'])), H)"
        ".serve_forever()\n"
    )
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return path


def _gone(pid: int) -> bool:
    try:
        waited, _ = os.waitpid(pid, os.WNOHANG)
    except ChildProcessError:
        waited = pid
    if waited == pid:
        return True
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    return False


def _wait(predicate, timeout=10):
    end = time.monotonic() + timeout
    while not predicate():
        if time.monotonic() > end:
            return False
        time.sleep(0.05)
    return True


@pytest.mark.skipif(sys.platform == "win32", reason="the stand-in is a script")
class TestStartedAndStopped:
    @pytest.fixture
    def started(self, data_dir, program):
        endpoint = f"http://127.0.0.1:{_free_port()}/v1"

        assert flaresolverr.ensure_running(endpoint, str(program))

        pid = json.loads((data_dir / flaresolverr.STARTED_FILE).read_text())["pid"]

        yield endpoint, pid

        if not _gone(pid):
            os.kill(pid, 9)

    def test_started_when_wanted(self, started):
        endpoint, _ = started

        assert flaresolverr.is_up(endpoint)

    def test_stopped_by_the_last_to_close(self, started, data_dir):
        _endpoint, pid = started
        flaresolverr.register_instance()

        flaresolverr.stop_if_last()

        assert _wait(lambda: _gone(pid))
        assert not (data_dir / flaresolverr.STARTED_FILE).exists()

    def test_left_running_while_another_is_open(self, started, data_dir):
        from PyQt6.QtCore import QLockFile

        endpoint, pid = started
        # another GridPlayer, alive
        other = QLockFile(str(data_dir / flaresolverr.RUNNING_DIR / "other.lock"))
        (data_dir / flaresolverr.RUNNING_DIR).mkdir(exist_ok=True)
        assert other.tryLock(0)

        flaresolverr.stop_if_last()

        assert flaresolverr.is_up(endpoint)
        assert not _gone(pid)
        other.unlock()

    def test_one_that_is_gone_does_not_count(self, started, data_dir):
        _endpoint, pid = started
        running = data_dir / flaresolverr.RUNNING_DIR
        running.mkdir(exist_ok=True)
        # a GridPlayer that crashed: its lock left, its process long gone
        (running / "4194300.lock").write_text(
            f"4194300\n{Path(sys.argv[0]).name}\n{socket.gethostname()}\n"
        )

        flaresolverr.stop_if_last()

        assert _wait(lambda: _gone(pid))

    def test_already_running_left_to_whoever_started_it(
        self, solver, data_dir, program
    ):
        endpoint, _ = solver

        assert flaresolverr.ensure_running(endpoint, str(program))
        assert not (data_dir / flaresolverr.STARTED_FILE).exists()

    def test_not_started_for_another_computer(self, data_dir, program):
        assert not flaresolverr.ensure_running("http://192.0.2.1:8191/v1", str(program))

    def test_not_started_without_a_program(self, data_dir):
        assert not flaresolverr.ensure_running("http://127.0.0.1:9/v1", "")


def test_not_stopped_if_none_was_started(data_dir, monkeypatch):
    stopped = []
    monkeypatch.setattr(flaresolverr, "_stop", stopped.append)

    flaresolverr.stop_if_last()

    assert stopped == []


def test_not_one_that_took_its_number_since(data_dir, monkeypatch):
    stopped = []
    monkeypatch.setattr(flaresolverr, "_stop", stopped.append)
    (data_dir / flaresolverr.STARTED_FILE).write_text(
        json.dumps({"pid": os.getpid(), "program": "/x/flaresolverr.exe"})
    )

    flaresolverr.stop_if_last()

    assert stopped == []
    assert not (data_dir / flaresolverr.STARTED_FILE).exists()
