"""Find Duplicates: the same file twice, a copy of another by another name,
each two bordered in a colour of their own, with the controls out of sight
too; and let go as one is closed or goes on to another file."""

SETTINGS = {"playlist/overlay_hide_on_timeout": True}


def scenario(d):
    import shutil

    a_clip, b_clip, c_clip = d.media.clips[:3]
    copy = d.out / "renamed copy.mp4"
    shutil.copy(b_clip, copy)

    d.open(a_clip, b_clip, c_clip, copy, a_clip)
    d.wait_until(
        lambda: len(d.cells) == 5 and all(c.is_playable for c in d.cells), "all play"
    )
    a, b, c, b_copy, a_again = d.cells

    d.act(a, "Find Duplicates")
    d.wait_until(lambda: _is_marked(a), "marked")
    d.check("the duplicates alone", [_is_marked(x) for x in d.cells] == [1, 1, 0, 1, 1])
    d.check(
        "each two in a colour of their own",
        _color(a) == _color(a_again) != _color(b) == _color(b_copy),
        [_color(x) for x in d.cells],
    )

    d.act(b, "Select")
    a.show_overlay()
    d.shot("marked")
    d.act(b, "Select")
    for cell in d.cells:
        cell.put_overlay_away()
    d.check("kept without the controls", _is_marked(a) and _is_marked(b))
    d.shot("no_controls")

    b_copy.close()
    d.wait_until(lambda: not _is_marked(b), "b's twin closed, b let go")
    d.check("a still marked", _is_marked(a) and _is_marked(a_again))

    # from a.mp4 on to b.mp4, beside it
    d.act(a_again, "Play Next File")
    d.wait_until(lambda: _is_marked(b) and not _is_marked(a), "b's twin now, not a's")

    d.act(a, "Find Duplicates")
    d.check("all let go", not any(_is_marked(x) for x in d.cells))
    d.check("no overlay left up", not c.overlay.isVisible())

    a_again.close()
    d.wait_until(lambda: len(d.cells) == 3, "three different ones")

    def told(box):
        d.check("said there are none", "No duplicate" in box.text(), box.text())
        box.accept()

    d.through_modal(
        lambda: (
            d.act(a, "Find Duplicates"),
            d.wait_until(lambda: not d.ctx.commands.is_duplicates_on(), "off again"),
        ),
        "none",
        told,
    )


def _is_marked(cell):
    return cell.overlay.isVisible() and cell.overlay.duplicate_mark.isVisible()


def _color(cell):
    return cell.overlay.duplicate_mark.color.name()
