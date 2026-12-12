"""Next and Previous Bookmark go on past the loop playing: with two loops
and a bookmark in each, between them and after them, Alt+. goes to each in
turn and round, into the other loop, which plays, and out of both."""

from tests.real_app.scenarios.bookmark_keys import _at, _press


def scenario(d):
    from PyQt6.QtCore import Qt

    d.open(d.media.clips[0])
    a = d.wait_for_cell("a.mp4")
    d.wait_until(lambda: a.is_playable, "plays")
    d.run(a, "active", "set_pause", True)
    d.ctx.active_block = a

    for ms in (3_000, 6_000, 9_000, 15_000):
        _at(d, a, ms, f"at {ms // 1000}s")
        _press(d, Qt.Key.Key_M)

    times = [b.time_ms for b in a.bookmarks]
    d.check("four marked", len(times) == 4, times)

    for start, end in ((2_000, 5_000), (8_000, 12_000)):
        _at(d, a, start, f"at {start // 1000}s")
        d.act(a, "Set Loop Start")
        _at(d, a, end, f"at {end // 1000}s")
        d.act(a, "Set Loop End")

    loops = a.video_params.loops
    d.check("two loops", len(loops) == 2, loops)

    _at(d, a, 3_500, "in the first loop, past its bookmark")

    def _next(time_ms, what):
        _press(d, Qt.Key.Key_Period, Qt.KeyboardModifier.AltModifier)
        d.wait_until(lambda: abs(a.time - time_ms) < 400, what)

    _next(times[1], "out of the loop to the one between them")
    _next(times[2], "into the other loop")
    d.check(
        "that loop plays", a.video_params.loop_index == 1, a.video_params.loop_index
    )
    _next(times[3], "out past both")
    _next(times[0], "round to the first, in the first loop")

    _press(d, Qt.Key.Key_Comma, Qt.KeyboardModifier.AltModifier)
    d.wait_until(lambda: abs(a.time - times[3]) < 400, "Alt+, round to the last")
