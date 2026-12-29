"""Show Big, which shares its keys: by default the click Play / Pause has
too. On a strip video, a click shows it big and playing, paused before or not,
and pauses the one big till then; clicked twice, no more than that. On the big
one a click plays or pauses it, and a double click leaves Single Mode. Given
Next Video's key, N, Show Big takes it on a strip video, and Next Video keeps
it on the big one.
"""

from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtGui import QCursor
from PyQt6.QtTest import QTest


def _big(d):
    return d.ctx.commands.single_mode_video()


def _middle(cell) -> QPoint:
    return cell.mapToGlobal(QPoint(cell.width() // 2, cell.height() // 2))


def _point_at(d, cell):
    QCursor.setPos(_middle(cell))
    d.ctx.active_block = cell
    d.pump(0.2)


def _double_click(d, cell):
    _point_at(d, cell)
    window = d.player.windowHandle()
    local = window.mapFromGlobal(_middle(cell))
    QTest.mouseDClick(
        window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, local
    )
    d.pump(0.5)


def _click(d, cell):
    _point_at(d, cell)
    window = d.player.windowHandle()
    local = window.mapFromGlobal(_middle(cell))
    QTest.mouseClick(
        window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, local
    )
    d.pump(0.5)


def _press_n(d, cell):
    _point_at(d, cell)
    QTest.keyClick(d.player, Qt.Key.Key_N)
    d.pump(0.5)


def scenario(d):
    d.open(*d.media.clips)
    d.wait_until(lambda: len(d.cells) == 3, "three cells")
    first, second, third = d.cells
    d.act(first, "Single Mode ON / OFF")
    d.act(first, "Single Mode Strip")
    d.pump(0.5)

    _click(d, second)
    d.check("a click on a strip video shows it big", _big(d) is second)

    _double_click(d, first)
    d.check("a double click does no more", _big(d) is first)
    d.check("still single mode", d.ctx.is_single_mode)

    _double_click(d, first)
    d.check("a double click on the big one leaves", not d.ctx.is_single_mode)

    d.act(first, "Single Mode ON / OFF")
    d.pump(0.5)
    d.ctx.actions_manager.apply_bindings({"Show Big": ["N"]})
    d.check(
        "N kept by Next Video's QAction",
        "N" in [k.toString() for k in d.ctx.actions["Next Video"].shortcuts()],
    )
    d.player.activateWindow()

    _press_n(d, third)
    d.check("N on a strip video shows it big", _big(d) is third)

    _press_n(d, third)
    d.check("N on the big one is Next Video", _big(d) is first)

    d.ctx.actions_manager.apply_bindings({})
    d.act(first, "Single Mode Strip")
    for is_paused in (True, False):
        before = _big(d)
        picked = next(c for c in d.cells if c is not before)
        state = "paused" if is_paused else "playing"
        before.set_pause(False)
        picked.set_pause(is_paused)
        d.wait_until(
            lambda b=before, c=picked, p=is_paused: (
                c.video_params.is_paused == p and not b.video_params.is_paused
            ),
            f"it is {state}, the big one playing",
        )

        _click(d, picked)
        d.check(f"a click on a {state} one shows it big", _big(d) is picked)
        d.check(f"the {state} one plays", not picked.video_params.is_paused)
        d.check("the one big before is paused", before.video_params.is_paused)

    # picked one right after another, before the last has started
    for c in d.cells:
        c.set_pause(True)
    d.wait_until(lambda: all(c.video_params.is_paused for c in d.cells), "all paused")
    for _ in range(5):
        for c in d.cells:
            d.ctx.active_block = c
            d.ctx.commands.show_big()
    d.wait_until(
        lambda: [c for c in d.cells if not c.video_params.is_paused] == [_big(d)],
        "only the big one plays",
    )

    # the big one's click is Play / Pause as ever
    big = _big(d)
    _click(d, big)
    d.wait_until(lambda: big.video_params.is_paused, "a click pauses the big one")
