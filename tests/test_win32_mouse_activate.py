import ctypes
from ctypes import wintypes

import pytest

from gridplayer.utils.win32_mouse_activate import is_left_press_activating

_WINDOWS_MSG = b"windows_generic_MSG"


def _message(message, lparam):
    msg = wintypes.MSG()
    msg.message = message
    msg.lParam = lparam
    return msg


@pytest.mark.parametrize(
    ("message", "lparam", "expected"),
    [
        # WM_MOUSEACTIVATE: in the window, the left button
        (0x0021, (0x0201 << 16) | 1, True),
        # the right button
        (0x0021, (0x0204 << 16) | 1, False),
        # on the title bar (HTCAPTION)
        (0x0021, (0x0201 << 16) | 2, False),
        # a press itself, not the activation asked for it
        (0x0201, (0x0201 << 16) | 1, False),
    ],
)
def test_the_left_press_inside_the_window_asking_to_activate_it(
    message, lparam, expected
):
    msg = _message(message, lparam)

    assert is_left_press_activating(_WINDOWS_MSG, ctypes.addressof(msg)) is expected


def test_other_platforms_messages_are_not_read():
    msg = _message(0x0021, (0x0201 << 16) | 1)

    assert not is_left_press_activating(b"xcb_generic_event_t", ctypes.addressof(msg))
