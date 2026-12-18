"""Windows: a click on a window behind others brings it to the front, before
the application sees the press. A video dragged from a window filling the
screen to a smaller one over it would hide that one under it: the window
answers the press asking to be activated (WM_MOUSEACTIVATE) by staying
where it is, and the press still comes to it."""

from ctypes import wintypes

_WM_MOUSEACTIVATE = 0x0021
_WM_LBUTTONDOWN = 0x0201
_HTCLIENT = 1

# activated not, the press given all the same
MA_NOACTIVATE = 3


def is_left_press_activating(event_type, message) -> bool:
    """Whether a native message is Windows asking a window, as the left
    button is pressed inside it, to be activated."""

    if bytes(event_type) != b"windows_generic_MSG":
        return False

    msg = wintypes.MSG.from_address(int(message))
    if msg.message != _WM_MOUSEACTIVATE:
        return False

    # the hit test, then the mouse message that is coming
    lparam = (msg.lParam or 0) & 0xFFFFFFFF
    return lparam & 0xFFFF == _HTCLIENT and lparam >> 16 == _WM_LBUTTONDOWN
