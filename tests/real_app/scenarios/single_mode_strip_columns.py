"""Single Mode's strip as wide as set and in the columns set, the videos
shared evenly between them, in each strip mode; set in the Playlist window,
it is seen at once. Its edge moved by hand is kept until another width is
set."""

from collections import Counter

from gridplayer.widgets.strip_handle import StripHandle

# less the strip's handle, along the window's edge
WIDTH, HEIGHT = 1000, 500


def _strip(d):
    big = d.ctx.commands.single_mode_video()
    return [c.geometry() for c in d.cells if c is not big]


def _by_column(d):
    return sorted(Counter(g.x() for g in _strip(d)).values(), reverse=True)


def _big_width(d):
    return d.ctx.commands.single_mode_video().width()


def scenario(d):
    from gridplayer.utils.layout.strip import strip_weights

    d.player.resize(WIDTH + StripHandle.bar_width, HEIGHT)
    d.pump(0.3)
    d.open(*d.media.clips)
    d.open(*d.media.clips)
    d.open(*d.media.clips[:2])
    d.wait_until(lambda: len(d.cells) == 8, "eight cells")
    d.wait_until(lambda: all(c.picture_shape for c in d.cells), "shapes known")
    first = d.cells[0]
    d.act(first, "Single Mode ON / OFF")
    d.act(first, "Single Mode Strip")
    d.pump(0.4)

    def set_them(width, columns):
        def fill(window):
            window.widget("playlist/single_mode_strip_width").setValue(width)
            window.widget("playlist/single_mode_strip_columns").setValue(columns)
            window.accept()

        d.through_modal(
            lambda: d.ctx.commands.playlist_settings(), "playlist settings", fill
        )
        d.pump(0.4)

    set_them(50, 3)
    d.check("half the window", abs(_big_width(d) - 500) <= 1, _big_width(d))
    d.check("three columns, evenly", _by_column(d) == [3, 2, 2], _strip(d))
    d.shot("1_strip")

    d.act(first, "Single Mode Vertical Strip")
    d.pump(0.4)
    d.check("the Vertical Strip too", _by_column(d) == [3, 2, 2], _strip(d))
    d.check("as wide", abs(_big_width(d) - 500) <= 1, _big_width(d))
    d.shot("2_vertical")

    d.act(first, "Strip Side Left")
    d.pump(0.4)
    d.check(
        "on the left",
        first.geometry().right() == d.player.width() - 1,
        first.geometry(),
    )
    d.act(first, "Strip Side Right")

    d.ctx.commands.set_grid_weights(strip_weights(0.2))
    d.pump(0.4)
    d.check("moved by hand", abs(_big_width(d) - 800) <= 1, _big_width(d))
    set_them(50, 1)
    d.check("kept, the width not set", abs(_big_width(d) - 800) <= 1, _big_width(d))
    d.check("one column", _by_column(d) == [7], _strip(d))
    set_them(40, 2)
    d.check("another width set", abs(_big_width(d) - 600) <= 1, _big_width(d))
    d.check("two columns", _by_column(d) == [4, 3], _strip(d))
    d.shot("3_two")

    d.act(first, "Single Mode ON / OFF")
    d.pump(0.3)
    d.check(
        "the grid as ever",
        all(d.player.rect().contains(c.geometry()) for c in d.cells),
    )
