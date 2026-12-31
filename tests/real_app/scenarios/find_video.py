"""Find Video: a video of this window found by its name, brought up big in
Single Mode and bordered for a moment; and one of another window, which is
told to show it.

The other window is a server of its own in this process, as another
GridPlayer's would be.
"""


def scenario(d):
    from gridplayer.utils.app_dir import get_app_data_dir
    from gridplayer.utils.session_server import SessionServer

    shown = []
    other = SessionServer(provider=list, registry_dir=get_app_data_dir() / "windows")
    other.answer(
        "find-videos",
        lambda: [
            {
                "window": other.id,
                "name": "Holiday",
                "videos": [["block", "Beach", "beach.mp4", "/videos/beach.mp4"]],
            }
        ],
    )
    other.answer("find-show", lambda asked: shown.append(asked) or [True])
    d.check("the other window serves", other.start())

    d.open(*d.media.clips)
    d.wait_until(lambda: len(d.cells) == 3, "three cells")
    d.wait_until(lambda: all(c.is_playable for c in d.cells), "they play")
    first, second, _third = d.cells
    d.act(first, "Single Mode ON / OFF")
    d.pump(0.3)
    d.check("the second out of sight", not second.isVisible())

    def pick(text, rows, name):
        def fill(dialog):
            tree = dialog._list
            d.wait_until(lambda: not dialog._is_waiting, "every window said")
            d.check("all listed", tree.topLevelItemCount() == 4)
            d.shot(f"{name}_all", dialog)
            dialog._words.setText(text)
            d.check("found", tree.topLevelItemCount() == rows)
            d.shot(f"{name}_found", dialog)
            dialog.accept()

        d.through_modal(lambda: d.act(None, "Find Video"), name, fill)

    pick("b.mp", 1, "here")
    d.wait_until(lambda: second.isVisible(), "the second in sight")
    d.check("alone", not first.isVisible())
    d.check("bordered", second.overlay.found_mark.isVisible())
    d.shot("shown")
    d.wait_until(lambda: not second.overlay.found_mark.isVisible(), "for a moment")

    pick("beach", 1, "there")
    d.wait_until(lambda: shown, "the other window told")
    d.check("which one", shown == [f"{other.id} block"], shown)
    other.stop()
