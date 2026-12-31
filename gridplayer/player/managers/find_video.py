"""Find Video: a video open in this window or any other GridPlayer window,
found by its name and gone to: its window brought to the front, shown big
in Single Mode, and bordered for a moment.

The other windows are asked for theirs, and the one it is in told to show
it (see gridplayer.utils.session_server), off the interface thread.
"""

import time

from PyQt6.QtCore import QTimer, pyqtSignal

from gridplayer.dialogs.find_video import FindVideoDialog, OpenVideo, OpenWindow
from gridplayer.player.managers.base import ManagerBase
from gridplayer.player.managers.single_mode import video_name
from gridplayer.utils.off_thread import OffThread
from gridplayer.utils.qt import translate
from gridplayer.utils.single_instance import allow_foreground

# what the windows ask one another
_ASK_VIDEOS = "find-videos"
_ASK_SHOW = "find-show"

# a window too busy to say what it has open is asked again, so many times
_BUSY_TRIES = 3
_BUSY_WAIT_S = 0.5

# how long the video gone to is bordered
_FOUND_MARK_MS = 2500


def _ask_videos(ask_windows) -> list[OpenWindow]:
    answers = []
    for tries_left in reversed(range(_BUSY_TRIES)):
        answers = ask_windows(_ASK_VIDEOS)
        # one that hadn't the time to say answers with nothing at all
        if all(answers) or not tries_left:
            break
        time.sleep(_BUSY_WAIT_S)

    return [
        OpenWindow(
            said["window"],
            said["name"],
            [OpenVideo(*video) for video in said["videos"]],
        )
        for answer in answers
        for said in answer
    ]


def _ask_show(ask_windows, window_id: str, block_id: str) -> bool:
    return any(ask_windows(f"{_ASK_SHOW} {window_id} {block_id}"))


class FindVideoManager(ManagerBase):
    error = pyqtSignal(str)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)

        self._dialog: FindVideoDialog | None = None

        self._marked_id = None
        self._mark_timer = QTimer(self)
        self._mark_timer.setSingleShot(True)
        self._mark_timer.timeout.connect(self._unmark)

        self._off_thread = OffThread(self)
        self._off_thread.done.connect(self._done)

    @property
    def commands(self):
        return {"find_video": self.cmd_find_video}

    def init(self):
        answer = self._ctx.commands.answer_windows
        answer(_ASK_VIDEOS, self._own_videos)
        answer(_ASK_SHOW, self._told_show)

    def cmd_find_video(self):
        if self._dialog is not None:
            return

        self._dialog = FindVideoDialog(self._own_window(), parent=self.parent())
        self._off_thread.run("ask", _ask_videos, self._ctx.commands.windows_asker())

        is_picked = self._dialog.exec() == FindVideoDialog.DialogCode.Accepted
        picked = self._dialog.picked()
        self._dialog.deleteLater()
        self._dialog = None

        if is_picked and picked is not None:
            self._go_to(*picked)

    def _go_to(self, window_id: str, block_id: str):
        if not window_id:
            if not self._show(block_id):
                self._say_gone()
            return

        # Windows lets a window come to the front only where the one being
        # worked with, this one, says so
        allow_foreground()
        self._off_thread.run(
            "show",
            _ask_show,
            self._ctx.commands.windows_asker(),
            window_id,
            block_id,
        )

    def _done(self, what: str, result, error):
        if error is not None:
            self._log.error(f"Find Video: {what} failed: {error!r}")

        if what == "ask":
            if self._dialog is not None:
                self._dialog.set_others(result or [])
        elif not result:
            self._say_gone()

    def _say_gone(self):
        self.error.emit(translate("Find Video", "That video is no longer open."))

    # what the other windows ask

    def _own_window(self) -> OpenWindow:
        blocks = self._ctx.video_blocks.blocks_for_ids(
            self._ctx.commands.layout_order()
        )
        return OpenWindow(
            "",
            self._ctx.commands.window_name(),
            [
                OpenVideo(
                    block.id,
                    video_name(block),
                    block.video_params.uri_name,
                    str(block.video_params.uri),
                )
                for block in blocks
                if block.video_params is not None
            ],
        )

    def _own_videos(self) -> list:
        own = self._own_window()
        window_id = self._ctx.commands.window_id()
        return [{"window": window_id, "name": own.name, "videos": own.videos}]

    def _told_show(self, asked: str) -> list:
        window_id, _, block_id = asked.partition(" ")

        # each window is asked, for the one it is in to answer
        if window_id != self._ctx.commands.window_id():
            return []
        if self._ctx.video_blocks.by_id(block_id) is None:
            return []

        # answered first, the window asking waiting for it
        QTimer.singleShot(0, lambda: self._show(block_id))
        return [True]

    # showing it

    def _show(self, block_id: str) -> bool:
        block = self._ctx.video_blocks.by_id(block_id)
        if block is None:
            return False

        commands = self._ctx.commands
        commands.activate_window()
        commands.show_in_single_mode(block)
        if commands.is_grid_free():
            commands.begin_grid_change()
            commands.bring_free_tile_to_front(block.video_id)
            commands.end_grid_change()

        self._unmark()
        self._marked_id = block_id
        block.marks.set_found(True)
        self._mark_timer.start(_FOUND_MARK_MS)
        return True

    def _unmark(self):
        self._mark_timer.stop()
        block = self._ctx.video_blocks.by_id(self._marked_id)
        self._marked_id = None
        if block is not None:
            block.marks.set_found(False)
