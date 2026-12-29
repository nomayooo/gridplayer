"""The strip is there to pick from: a click on a video in it shows it big, and
the rest of a double click does nothing to whatever is under it by then."""

from types import SimpleNamespace

import pytest
from PyQt6.QtCore import QEvent, QPointF, Qt
from PyQt6.QtGui import QMouseEvent

from gridplayer.player.managers.actions import ActionsManager

LEFT = Qt.MouseButton.LeftButton
RELEASE = QEvent.Type.MouseButtonRelease
DOUBLE = QEvent.Type.MouseButtonDblClick


class _Event(QMouseEvent):
    """At a time given: Qt 6's events can't be told one."""

    ms = 0

    def timestamp(self) -> int:
        return self.ms


def _event(kind, ms=0, x=0):
    at = QPointF(x, 0)
    event = _Event(kind, at, at, LEFT, LEFT, Qt.KeyboardModifier.NoModifier)
    event.ms = ms
    return event


@pytest.fixture
def clicks():
    """The manager with the default clicks, on a video in the strip or not,
    and the actions it triggered. Shown big, the video is no more in it."""

    state = SimpleNamespace(is_in_strip=True, triggered=[])

    manager = ActionsManager.__new__(ActionsManager)
    manager._ctx = SimpleNamespace(
        is_disable_mouse_click_events=False,
        commands=SimpleNamespace(
            handle_fake_drag_click=lambda _event: False,
            scroll_strip=lambda _event: False,
            is_active_in_strip=lambda: state.is_in_strip,
        ),
    )
    manager._mouse_index = {
        "Click": "Play / Pause",
        "Double Click": "Single Mode ON / OFF",
        "Right Click": "Mute / Unmute",
    }
    manager._shared_mouse_index = {"Click": "Show Big"}
    manager._show_big_click = None
    manager.is_action_available = lambda _action_id: state.is_in_strip

    def trigger(action_id):
        state.triggered.append(action_id)
        if action_id == "Show Big":
            state.is_in_strip = False
        return True

    manager.trigger = trigger
    state.manager = manager
    state.send = lambda *kinds: [manager.handle_mouse_event(_event(k)) for k in kinds]

    def at(*places):
        for ms, x in places:
            # another one of the strip's under the pointer each time
            state.is_in_strip = True
            manager.handle_mouse_event(_event(RELEASE, ms, x))

    state.at = at
    return state


def test_a_click_on_a_strip_video_shows_it_big(clicks):
    assert clicks.send(RELEASE) == [True]
    assert clicks.triggered == ["Show Big"]


@pytest.mark.parametrize("is_other_under_it", [True, False])
def test_clicked_twice_it_is_only_shown_big(clicks, is_other_under_it):
    clicks.send(RELEASE)
    # in the Strip, the one big before comes under the pointer
    clicks.is_in_strip = is_other_under_it
    assert clicks.send(DOUBLE, RELEASE) == [True, True]
    assert clicks.triggered == ["Show Big"]


def test_the_next_click_is_its_own(clicks):
    clicks.send(RELEASE, DOUBLE, RELEASE, RELEASE)
    assert clicks.triggered == ["Show Big", "Play / Pause"]


def test_clicked_twice_the_second_on_another_window(clicks):
    """An overlay's own window: Qt says it is one more click, not a double."""

    clicks.at((0, 0), (150, 2))
    assert clicks.triggered == ["Show Big"]


def test_picked_one_after_another(clicks):
    # quickly, elsewhere in the strip; or later, in the same place
    clicks.at((0, 0), (150, 100), (2000, 100))
    assert clicks.triggered == ["Show Big"] * 3


def test_given_a_double_click_a_click_alone_does_nothing(clicks):
    clicks.manager._shared_mouse_index = {"Double Click": "Show Big"}
    assert clicks.send(RELEASE) == [True]
    assert clicks.triggered == []

    assert clicks.send(DOUBLE, RELEASE) == [True, True]
    assert clicks.triggered == ["Show Big"]


def test_off_the_strip_the_clicks_are_as_ever(clicks):
    clicks.is_in_strip = False
    clicks.send(RELEASE, DOUBLE, RELEASE)
    assert clicks.triggered == ["Play / Pause", "Single Mode ON / OFF", "Play / Pause"]
