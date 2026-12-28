"""The strip is there to pick from: a click on a video in it does nothing,
and none of a double click's own clicks plays or pauses it."""

from types import SimpleNamespace

import pytest
from PyQt6.QtCore import QEvent, QPointF, Qt
from PyQt6.QtGui import QMouseEvent

from gridplayer.player.managers.actions import ActionsManager

LEFT = Qt.MouseButton.LeftButton
RELEASE = QEvent.Type.MouseButtonRelease
DOUBLE = QEvent.Type.MouseButtonDblClick


def _event(kind, button=LEFT):
    at = QPointF(0, 0)
    return QMouseEvent(kind, at, at, button, button, Qt.KeyboardModifier.NoModifier)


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
    manager._shared_mouse_index = {"Double Click": "Show Big"}
    manager._show_big_button = None
    manager.is_action_available = lambda _action_id: state.is_in_strip

    def trigger(action_id):
        state.triggered.append(action_id)
        if action_id == "Show Big":
            state.is_in_strip = False
        return True

    manager.trigger = trigger
    state.send = lambda *kinds: [manager.handle_mouse_event(_event(k)) for k in kinds]
    return state


def test_a_click_on_a_strip_video_does_nothing(clicks):
    assert clicks.send(RELEASE) == [True]
    assert clicks.triggered == []


def test_a_double_click_on_a_strip_video_only_shows_it_big(clicks):
    clicks.send(RELEASE, DOUBLE, RELEASE)
    assert clicks.triggered == ["Show Big"]


def test_the_next_click_on_the_big_one_plays_or_pauses(clicks):
    clicks.send(RELEASE, DOUBLE, RELEASE, RELEASE)
    assert clicks.triggered == ["Show Big", "Play / Pause"]


def test_off_the_strip_the_clicks_are_as_ever(clicks):
    clicks.is_in_strip = False
    clicks.send(RELEASE, DOUBLE, RELEASE)
    assert clicks.triggered == ["Play / Pause", "Single Mode ON / OFF", "Play / Pause"]
