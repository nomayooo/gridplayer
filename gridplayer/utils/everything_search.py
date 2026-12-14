"""Files found by name with Everything, by voidtools: Windows only.

Everything keeps the names of every file on the computer's drives and
answers a search for them at once, where going through the drives takes
minutes. It is asked the way its own command-line search, ES, asks it
(github.com/voidtools/ES, MIT licensed): a WM_COPYDATA message to its
window with the search, answered with another to a window of ours. Nothing
to install besides Everything itself, which has to be running.

What is asked is built and what comes back is read here apart from the
Windows calls, for both to be tried on any system.
"""

import ctypes
import logging
import struct
import sys
import threading
import time
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath

_log = logging.getLogger(__name__)

# its window, as 1.4 names it, and 1.5 run as an instance of its own
_WINDOW_CLASSES = (
    "EVERYTHING_TASKBAR_NOTIFICATION",
    "EVERYTHING_TASKBAR_NOTIFICATION_(1.5a)",
)

# messages to its window (EVERYTHING_WM_IPC, WM_USER) and what they ask
_EVERYTHING_WM_IPC = 0x0400
_GET_MAJOR_VERSION = 0
_GET_MINOR_VERSION = 1
_GET_REVISION = 2
_IS_DB_LOADED = 401

# the query that asks for files by what of them is wanted, from 1.4.1
_COPYDATA_QUERY2W = 18
_REQUEST_FULL_PATH_AND_NAME = 0x00000004
_REQUEST_ATTRIBUTES = 0x00000100
_SORT_NAME_ASCENDING = 1

# what the answer is told apart from others by: ours, any number
_REPLY_ID = 0x47505345

# an item found is a folder, or a drive
_ITEM_FOLDER = 0x00000001
_ITEM_DRIVE = 0x00000002

# a file's attributes, as Windows has them
FILE_ATTRIBUTE_HIDDEN = 0x2
FILE_ATTRIBUTE_SYSTEM = 0x4

# the query struct, before the search text: reply window, reply id, search
# flags, offset, how many, what is wanted of each, and the order
_QUERY = struct.Struct("<7I")
# the answer: found in all, here, from, what each has, the order
_LIST = struct.Struct("<5I")
# each item: whether a folder or drive, and where its data starts
_ITEM = struct.Struct("<2I")
_DWORD = struct.Struct("<I")

# how long it is given to answer, and to finish loading its files' names
# when it has just started
ANSWER_TIMEOUT_S = 30
LOADING_TIMEOUT_S = 10

# the oldest one that answers a QUERY2: 1.4.1
_LEAST_VERSION = (1, 4, 1)


class EverythingError(OSError):
    """Everything could not be asked, or did not answer."""


class EverythingNotRunning(EverythingError):
    """Everything is not running, or this is not Windows."""


@dataclass(frozen=True)
class Found:
    path: str
    # a folder, or a drive, rather than a file
    is_folder: bool = False
    # its attributes, as Windows has them
    attributes: int = 0

    @property
    def is_hidden(self) -> bool:
        return bool(self.attributes & (FILE_ATTRIBUTE_HIDDEN | FILE_ATTRIBUTE_SYSTEM))


def quoted(text: str) -> str:
    """A word or a path as Everything takes it as it is, in quotes: a
    space, or | < > !, would be read as part of the search's own syntax.
    It has no way of quoting a quote, which no file name has on Windows."""

    return '"' + text.replace('"', "") + '"'


def search_text(
    words: Sequence[str],
    extensions: Iterable[str],
    folder: str | Path | None = None,
    is_recursive: bool = True,
) -> str:
    """What Everything is asked: files whose names have every one of the
    words in them, of these kinds, within the folder if one is given,
    and the folders under it as well if asked.

    A term with a backslash in it is matched against the whole path, the
    others against the name alone.
    """

    terms = ["file:"]

    if folder is not None:
        location = str(PureWindowsPath(str(folder)))

        if is_recursive:
            terms.append(quoted(location.rstrip("\\") + "\\"))
        else:
            terms.append("parent:" + quoted(location.rstrip("\\") or location))

    terms.extend(quoted(word) for word in words if word.replace('"', ""))

    kinds = sorted({ext.lower().lstrip(".") for ext in extensions if ext})

    if kinds:
        terms.append("ext:" + ";".join(kinds))

    return " ".join(terms)


def query_bytes(text: str, reply_hwnd: int, max_results: int) -> bytes:
    """The QUERY2 sent: its fields, then the search, null ended, in UTF-16."""

    head = _QUERY.pack(
        reply_hwnd & 0xFFFFFFFF,
        _REPLY_ID,
        # the words matched against the name, the case not counting
        0,
        0,
        max_results,
        _REQUEST_FULL_PATH_AND_NAME | _REQUEST_ATTRIBUTES,
        _SORT_NAME_ASCENDING,
    )

    return head + text.encode("utf-16-le") + b"\0\0"


def parse_reply(data: bytes) -> tuple[int, list[Found]]:
    """How many there are in all, and those sent, from Everything's answer.

    Each item's data is where it says it is from the start of the answer:
    its full path, a DWORD length in characters and the text, null ended;
    then its attributes, a DWORD. Raises EverythingError for an answer
    that does not hold together.
    """

    try:
        total, count, _offset, flags, _sort = _LIST.unpack_from(data, 0)
    except struct.error as e:
        raise EverythingError(f"Everything's answer is cut short: {e}") from e

    has_path = bool(flags & _REQUEST_FULL_PATH_AND_NAME)
    has_attributes = bool(flags & _REQUEST_ATTRIBUTES)

    found = []

    try:
        for index in range(count):
            item_flags, offset = _ITEM.unpack_from(
                data, _LIST.size + index * _ITEM.size
            )

            path = ""

            if has_path:
                (length,) = _DWORD.unpack_from(data, offset)
                offset += _DWORD.size
                end = offset + length * 2

                if end > len(data):
                    raise EverythingError("Everything's answer is cut short")

                path = data[offset:end].decode("utf-16-le", errors="replace")
                offset = end + 2

            attributes = 0

            if has_attributes:
                (attributes,) = _DWORD.unpack_from(data, offset)

            found.append(
                Found(
                    path=path,
                    is_folder=bool(item_flags & (_ITEM_FOLDER | _ITEM_DRIVE)),
                    attributes=attributes,
                )
            )
    except struct.error as e:
        raise EverythingError(f"Everything's answer is cut short: {e}") from e

    return total, found


def is_running() -> bool:
    """Whether Everything is there to be asked: this is Windows, and it is
    running. Quick: only its window is looked for."""

    if sys.platform != "win32":
        return False

    try:
        return _api().find_window() is not None
    except OSError as e:
        _log.debug(f"Everything not looked for: {e}")
        return False


def search(text: str, max_results: int = 0xFFFFFFFF) -> tuple[int, list[Found]]:
    """What Everything finds for the search, in its syntax, and how many
    there are in all, of which at most max_results are sent. Raises
    EverythingNotRunning where it cannot be asked, and EverythingError
    where it does not answer.

    Waits for the answer, for as long as ANSWER_TIMEOUT_S: meant for off
    the interface thread.
    """

    if sys.platform != "win32":
        raise EverythingNotRunning("Everything is only on Windows")

    return parse_reply(_api().ask(text, max_results))


_api_instance = None
_api_lock = threading.Lock()


def _api():
    global _api_instance

    with _api_lock:
        if _api_instance is None:
            _api_instance = _Win32()

        return _api_instance


class _Win32:
    """The Windows calls: Everything's window found, asked, and its answer
    waited for in a window of ours that only takes messages, made on the
    thread that asks."""

    _CLASS_NAME = "GridPlayerEverythingReply"
    _HWND_MESSAGE = -3
    _WM_COPYDATA = 0x004A
    _PM_REMOVE = 0x0001
    _QS_ALLINPUT = 0x04FF
    _SMTO_ABORTIFHUNG = 0x0002
    _ERROR_CLASS_ALREADY_EXISTS = 1410

    def __init__(self):
        from ctypes import wintypes

        self._wintypes = wintypes

        self._user32 = ctypes.WinDLL("user32", use_last_error=True)
        self._kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

        lresult = ctypes.c_ssize_t
        self._WNDPROC = ctypes.WINFUNCTYPE(
            lresult, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
        )

        class COPYDATASTRUCT(ctypes.Structure):
            _fields_ = [
                ("dwData", ctypes.c_size_t),
                ("cbData", wintypes.DWORD),
                ("lpData", ctypes.c_void_p),
            ]

        class WNDCLASSW(ctypes.Structure):
            _fields_ = [
                ("style", wintypes.UINT),
                ("lpfnWndProc", self._WNDPROC),
                ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int),
                ("hInstance", wintypes.HINSTANCE),
                ("hIcon", wintypes.HICON),
                ("hCursor", wintypes.HANDLE),
                ("hbrBackground", wintypes.HBRUSH),
                ("lpszMenuName", wintypes.LPCWSTR),
                ("lpszClassName", wintypes.LPCWSTR),
            ]

        self._COPYDATASTRUCT = COPYDATASTRUCT
        self._WNDCLASSW = WNDCLASSW

        user32 = self._user32

        user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
        user32.FindWindowW.restype = wintypes.HWND

        user32.SendMessageTimeoutW.argtypes = [
            wintypes.HWND,
            wintypes.UINT,
            wintypes.WPARAM,
            wintypes.LPARAM,
            wintypes.UINT,
            wintypes.UINT,
            ctypes.POINTER(ctypes.c_size_t),
        ]
        user32.SendMessageTimeoutW.restype = lresult

        user32.DefWindowProcW.argtypes = [
            wintypes.HWND,
            wintypes.UINT,
            wintypes.WPARAM,
            wintypes.LPARAM,
        ]
        user32.DefWindowProcW.restype = lresult

        user32.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
        user32.RegisterClassW.restype = wintypes.ATOM

        user32.CreateWindowExW.argtypes = [
            wintypes.DWORD,
            wintypes.LPCWSTR,
            wintypes.LPCWSTR,
            wintypes.DWORD,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            wintypes.HWND,
            wintypes.HMENU,
            wintypes.HINSTANCE,
            wintypes.LPVOID,
        ]
        user32.CreateWindowExW.restype = wintypes.HWND

        user32.DestroyWindow.argtypes = [wintypes.HWND]
        user32.DestroyWindow.restype = wintypes.BOOL

        user32.PeekMessageW.argtypes = [
            ctypes.POINTER(wintypes.MSG),
            wintypes.HWND,
            wintypes.UINT,
            wintypes.UINT,
            wintypes.UINT,
        ]
        user32.PeekMessageW.restype = wintypes.BOOL

        user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
        user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
        user32.DispatchMessageW.restype = lresult

        user32.MsgWaitForMultipleObjects.argtypes = [
            wintypes.DWORD,
            ctypes.c_void_p,
            wintypes.BOOL,
            wintypes.DWORD,
            wintypes.DWORD,
        ]
        user32.MsgWaitForMultipleObjects.restype = wintypes.DWORD

        self._kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
        self._kernel32.GetModuleHandleW.restype = wintypes.HMODULE

        # the answers come in by the window they are sent to
        self._replies: dict[int, list] = {}
        self._replies_lock = threading.Lock()

        # kept for as long as the class is registered: for good
        self._wndproc = self._WNDPROC(self._on_message)
        self._register_class()

    def _register_class(self):
        window_class = self._WNDCLASSW()
        window_class.lpfnWndProc = self._wndproc
        window_class.hInstance = self._kernel32.GetModuleHandleW(None)
        window_class.lpszClassName = self._CLASS_NAME

        if not self._user32.RegisterClassW(ctypes.byref(window_class)):
            error = ctypes.get_last_error()

            if error != self._ERROR_CLASS_ALREADY_EXISTS:
                raise EverythingError(f"Window class not registered: {error}")

    def _on_message(self, hwnd, message, wparam, lparam):
        if message == self._WM_COPYDATA and lparam:
            copied = ctypes.cast(lparam, ctypes.POINTER(self._COPYDATASTRUCT)).contents

            if copied.dwData == _REPLY_ID:
                data = ctypes.string_at(copied.lpData, copied.cbData)

                with self._replies_lock:
                    waiting = self._replies.get(hwnd or 0)

                if waiting is not None:
                    waiting.append(data)

                return 1

        return self._user32.DefWindowProcW(hwnd, message, wparam, lparam)

    def find_window(self) -> int | None:
        for class_name in _WINDOW_CLASSES:
            hwnd = self._user32.FindWindowW(class_name, None)

            if hwnd:
                return hwnd

        return None

    def _send(self, hwnd, message, wparam, lparam, timeout_s: float) -> int | None:
        """What its window returns for a message, None where it did not
        take it in time."""

        result = ctypes.c_size_t(0)

        if not self._user32.SendMessageTimeoutW(
            hwnd,
            message,
            wparam,
            lparam,
            self._SMTO_ABORTIFHUNG,
            int(timeout_s * 1000),
            ctypes.byref(result),
        ):
            return None

        return result.value

    def _version(self, hwnd) -> tuple[int, int, int]:
        return tuple(
            self._send(hwnd, _EVERYTHING_WM_IPC, what, 0, 5) or 0
            for what in (_GET_MAJOR_VERSION, _GET_MINOR_VERSION, _GET_REVISION)
        )

    def _wait_loaded(self, hwnd) -> None:
        """Everything just started has the files' names to load first, and
        finds nothing until it has."""

        deadline = time.monotonic() + LOADING_TIMEOUT_S

        while not self._send(hwnd, _EVERYTHING_WM_IPC, _IS_DB_LOADED, 0, 5):
            if time.monotonic() > deadline:
                raise EverythingError("Everything is still loading its index")

            time.sleep(0.2)

    def ask(self, text: str, max_results: int) -> bytes:
        everything = self.find_window()

        if everything is None:
            raise EverythingNotRunning("Everything is not running")

        version = self._version(everything)

        if version < _LEAST_VERSION:
            raise EverythingError(
                "Everything {} is too old: 1.4.1 or later is needed".format(
                    ".".join(map(str, version))
                )
            )

        self._wait_loaded(everything)

        reply_window = self._user32.CreateWindowExW(
            0,
            self._CLASS_NAME,
            "",
            0,
            0,
            0,
            0,
            0,
            self._wintypes.HWND(self._HWND_MESSAGE),
            None,
            self._kernel32.GetModuleHandleW(None),
            None,
        )

        if not reply_window:
            raise EverythingError(
                f"Window for the answer not made: {ctypes.get_last_error()}"
            )

        answers: list[bytes] = []

        with self._replies_lock:
            self._replies[reply_window] = answers

        try:
            return self._ask_from(everything, reply_window, text, max_results, answers)
        finally:
            with self._replies_lock:
                self._replies.pop(reply_window, None)

            self._user32.DestroyWindow(reply_window)

    def _ask_from(self, everything, reply_window, text, max_results, answers):
        query = query_bytes(text, reply_window, max_results)
        query_buffer = ctypes.create_string_buffer(query, len(query))

        copied = self._COPYDATASTRUCT()
        copied.dwData = _COPYDATA_QUERY2W
        copied.cbData = len(query)
        copied.lpData = ctypes.cast(query_buffer, ctypes.c_void_p)

        is_taken = self._send(
            everything,
            self._WM_COPYDATA,
            reply_window,
            ctypes.addressof(copied),
            ANSWER_TIMEOUT_S,
        )

        if not is_taken:
            raise EverythingError("Everything did not take the search")

        deadline = time.monotonic() + ANSWER_TIMEOUT_S
        message = self._wintypes.MSG()

        while not answers:
            left_ms = int((deadline - time.monotonic()) * 1000)

            if left_ms <= 0:
                raise EverythingError("Everything did not answer in time")

            self._user32.MsgWaitForMultipleObjects(
                0, None, False, min(left_ms, 200), self._QS_ALLINPUT
            )

            # messages sent from another program are taken as this is asked
            while self._user32.PeekMessageW(
                ctypes.byref(message), None, 0, 0, self._PM_REMOVE
            ):
                self._user32.TranslateMessage(ctypes.byref(message))
                self._user32.DispatchMessageW(ctypes.byref(message))

        return answers[0]
