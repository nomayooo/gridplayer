"""Bookmarks on their own keys, as the viewer presses them: M marks where the
video is, Alt+. and Alt+, go to the next and the one before, round again,
Ctrl+Shift+M takes away the one last gone to; and Bookmarks in the video's menu itself, not in Playback."""


def _press(d, key, modifiers=None):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication

    QTest.keyClick(
        QApplication.focusWidget() or d.player,
        key,
        modifiers or Qt.KeyboardModifier.NoModifier,
    )
    d.pump()


def _at(d, a, ms, what):
    d.run(a, "active", "seek", ms)
    d.wait_until(lambda: abs(a.time - ms) < 400, what)


def scenario(d):
    from PyQt6.QtCore import Qt
    from PyQt6.QtWidgets import QApplication

    from gridplayer.player.managers.menu import MenuManager

    clip = d.media.clips[0]
    d.open(clip)
    a = d.wait_for_cell("a.mp4")
    d.wait_until(lambda: a.is_playable, "plays")
    d.run(a, "active", "set_pause", True)
    d.ctx.active_block = a

    for ms in (3_000, 9_000, 15_000):
        _at(d, a, ms, f"at {ms // 1000}s")
        _press(d, Qt.Key.Key_M)

    times = [b.time_ms for b in a.bookmarks]
    d.check("three marked with M", len(times) == 3, times)

    _at(d, a, 5_000, "at 5s")
    _press(d, Qt.Key.Key_Period, Qt.KeyboardModifier.AltModifier)
    d.wait_until(lambda: abs(a.time - times[1]) < 400, "Alt+. to the next")

    _press(d, Qt.Key.Key_Period, Qt.KeyboardModifier.AltModifier)
    d.wait_until(lambda: abs(a.time - times[2]) < 400, "and the next")

    _press(d, Qt.Key.Key_Period, Qt.KeyboardModifier.AltModifier)
    d.wait_until(lambda: abs(a.time - times[0]) < 400, "round to the first")

    _press(d, Qt.Key.Key_Comma, Qt.KeyboardModifier.AltModifier)
    d.wait_until(lambda: abs(a.time - times[2]) < 400, "Alt+, round to the last")

    _at(d, a, 17_000, "played on to 17s")
    _press(
        d,
        Qt.Key.Key_M,
        Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier,
    )
    left = [b.time_ms for b in a.bookmarks]
    d.check("Ctrl+Shift+M takes the one skipped to", left == times[:2], left)

    # offscreen, the clipboard has nothing at all until something is put on
    # it, which Add - Clipboard asks of it as the Add menu is made
    QApplication.clipboard().setText("text")

    (manager,) = d.player.findChildren(MenuManager)
    menu = manager.make_menu()
    # its submenus made as each is opened
    menu.fill_all()
    top = [action.text() for action in menu.actions()]
    d.check("Bookmarks at the top of the menu", "Bookmarks" in top, top)
    playback = next(x for x in menu.actions() if x.text() == "Playback").menu()
    inside = [action.text() for action in playback.actions()]
    d.check("not in Playback", "Bookmarks" not in inside, inside)
    menu.deleteLater()
