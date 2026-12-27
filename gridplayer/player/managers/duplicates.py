"""Find Duplicates: a border round every video open more than once, in this
window or any other GridPlayer window open, those that are the same in the
same colour.

Switched on or off in one window it is in all of them, and kept up while on:
a duplicate closed, its twin loses its border. Each window works out its own
borders, from its videos and what the others say theirs are (see
gridplayer.utils.session_server), and tells the others when its own change,
for them to look again. A window opened meanwhile asks whether it is on.

The files are read and the other windows waited for off the interface
thread.
"""

import threading

from PyQt6.QtCore import QTimer

from gridplayer.dialogs.messagebox import QCustomMessageBox
from gridplayer.models.media_list import as_path
from gridplayer.player.managers.base import ManagerBase
from gridplayer.utils.duplicates import duplicate_colors
from gridplayer.utils.off_thread import OffThread
from gridplayer.utils.qt import translate
from gridplayer.widgets.video_overlay_elements import DUPLICATE_COLORS

# what the windows ask and tell one another
_ASK_VIDEOS = "duplicates-videos"
_TELL_ON = "duplicates-on"
_TELL_OFF = "duplicates-off"
_TELL_CHANGED = "duplicates-changed"

# videos open and close many at once: looked for once they are done
_SETTLE_MS = 400

# a window too busy to say what it has open is asked again, so many times
_BUSY_RETRIES = 4
_BUSY_RETRY_MS = 1500

# how long a window closing waits for the others to be told
_TELL_ON_CLOSE_S = 1.0


def _look(uris: list[str], ask_windows):
    """The colour of each of this window's videos, None for no duplicate;
    whether there are any in any window; and whether every window said."""

    answers = ask_windows(_ASK_VIDEOS)
    others = [uri for answer in answers for said in answer for uri in said["uris"]]

    colors = duplicate_colors(
        [as_path(uri) for uri in (*uris, *others)], len(DUPLICATE_COLORS)
    )

    is_any = any(color is not None for color in colors)

    # one that hadn't the time to say answers with nothing at all
    return colors[: len(uris)], is_any, all(answers)


def _is_on_elsewhere(ask_windows) -> bool:
    return any(said["is_on"] for answer in ask_windows(_ASK_VIDEOS) for said in answer)


class DuplicatesManager(ManagerBase):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)

        self._is_on = False

        # switched on here, and what came of it still to be told
        self._is_answer_due = False

        self._is_looking = False
        # something changed while looking: looked again after
        self._is_stale = False
        self._retries_left = _BUSY_RETRIES

        # this window's own videos changed, for the others to be told
        self._is_change_to_tell = False

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._settled)

        self._off_thread = OffThread(self)
        self._off_thread.done.connect(self._done)

    @property
    def commands(self):
        return {
            "toggle_duplicates": self.cmd_toggle_duplicates,
            "is_duplicates_on": lambda: self._is_on,
        }

    def init(self):
        answer = self._ctx.commands.answer_windows
        answer(_ASK_VIDEOS, self._own_videos)
        answer(_TELL_ON, self._told_on)
        answer(_TELL_OFF, self._told_off)
        answer(_TELL_CHANGED, self._told_changed)

        self._off_thread.run(
            "is-on", _is_on_elsewhere, self._ctx.commands.windows_asker()
        )

    def cleanup(self):
        """The window closing: its videos' twins elsewhere may be alone now."""

        was_on, self._is_on = self._is_on, False
        self._timer.stop()

        if not was_on:
            return

        telling = threading.Thread(
            target=self._ctx.commands.windows_teller(),
            args=(_TELL_CHANGED,),
            daemon=True,
        )
        telling.start()
        telling.join(_TELL_ON_CLOSE_S)

    def cmd_toggle_duplicates(self):
        if self._is_on:
            self._switch_off()
            self._tell(_TELL_OFF)
            return

        self._is_on = True
        self._is_answer_due = True
        self._look_again()

    def videos_changed(self, *_):
        """Videos opened, closed, or another put in a cell's place."""

        if self._is_on:
            self._is_change_to_tell = True
            self._timer.start(_SETTLE_MS)

    # what the other windows ask and tell

    def _own_videos(self) -> list:
        return [{"is_on": self._is_on, "uris": [uri for _, uri in self._uris()]}]

    def _told_on(self) -> list:
        self._is_on = True
        self._timer.start(0)
        return []

    def _told_off(self) -> list:
        self._switch_off()
        return []

    def _told_changed(self) -> list:
        if self._is_on:
            self._timer.start(_SETTLE_MS)
        return []

    def _tell(self, what: str):
        self._off_thread.run("tell", self._ctx.commands.windows_teller(), what)

    # looking for them

    def _uris(self) -> list[tuple[str, str]]:
        """Each cell and what it has open, a path as text."""

        return [
            (block.id, str(block.video_params.uri))
            for block in self._ctx.video_blocks
            if block.video_params is not None
        ]

    def _switch_off(self):
        self._is_on = False
        self._is_answer_due = False
        self._is_change_to_tell = False
        self._timer.stop()

        for block in self._ctx.video_blocks:
            block.marks.set_duplicate_color(None)

    def _settled(self):
        if self._is_change_to_tell:
            self._is_change_to_tell = False
            self._tell(_TELL_CHANGED)

        self._look_again()

    def _look_again(self):
        if self._is_looking:
            self._is_stale = True
            return

        self._is_looking = True
        self._is_stale = False

        self._looked_at = self._uris()

        self._off_thread.run(
            "look",
            _look,
            [uri for _, uri in self._looked_at],
            self._ctx.commands.windows_asker(),
        )

    def _done(self, what: str, result, error):
        if error is not None:
            self._log.error(f"Duplicates: {what} failed: {error!r}")

        if what == "is-on":
            if result and not self._is_on:
                self._is_on = True
                self.videos_changed()
        elif what == "look":
            self._looked(result)

    def _looked(self, result):
        self._is_looking = False

        if not self._is_on:
            return

        if self._is_stale:
            self._look_again()
            return

        if result is None:
            # it couldn't be told: not left on as if there were none
            if self._is_answer_due:
                self._switch_off()
            return

        colors, is_any, is_every_window_said = result

        if not is_every_window_said and self._retries_left:
            self._retries_left -= 1
            self._timer.start(_BUSY_RETRY_MS)
            return

        self._retries_left = _BUSY_RETRIES

        for (block_id, _), color in zip(self._looked_at, colors, strict=True):
            block = self._ctx.video_blocks.by_id(block_id)
            if block is not None:
                block.marks.set_duplicate_color(color)

        if self._is_answer_due:
            self._is_answer_due = False
            self._answer(is_any, any(color is not None for color in colors))

    def _answer(self, is_any: bool, is_any_here: bool):
        """What came of switching it on: the other windows told to mark
        theirs, and the viewer told where there is nothing to see here."""

        if is_any:
            self._tell(_TELL_ON)
        else:
            self._switch_off()

        if is_any_here:
            return

        if is_any:
            text = translate(
                "Duplicates", "No duplicates in this window, but some in others."
            )
        else:
            text = translate("Duplicates", "No duplicate videos are open.")

        QCustomMessageBox.information(
            self.parent(), translate("Duplicates", "Find Duplicates"), text
        )
