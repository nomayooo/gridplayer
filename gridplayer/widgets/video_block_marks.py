"""What a cell is marked with: while the Video Parameters window is open,
its number, as on the window's map, and a ring when the window is for its
video, corners alone while its box is pointed at; and a mark of its picture
changed, shown with the controls, or beside the number while the window is
open (see OverlayCellMarks). And a border while it is one of the duplicates
Find Duplicates marks (see OverlayDuplicateMark), or for a moment once Find
Video has gone to it (see OverlayFoundMark).

Marks are on the overlay, as nothing painted in the player's window shows
over a hardware video. While the window is open, a cell keeps its overlay up
when it would go, with its controls out of sight
(VideoBlock.put_overlay_away).
"""

from gridplayer.widgets.video_block_guards import VideoBlockPart


class CellMarks(VideoBlockPart):
    def __init__(self, block):
        super().__init__(block)

        self._number: int | None = None
        self._is_picked = False
        self._is_pointed = False
        self._duplicate_color: int | None = None
        self._is_found = False

    @property
    def number(self) -> int | None:
        return self._number

    @property
    def is_picked(self) -> bool:
        return self._is_picked

    def set_window_marks(self, number: int | None, is_picked: bool, is_pointed: bool):
        """As the Video Parameters window has it: None and False for none."""

        marks = (number, is_picked, is_pointed)
        if marks == (self._number, self._is_picked, self._is_pointed):
            return

        self._number, self._is_picked, self._is_pointed = marks
        self.sync()

    def clear_window_marks(self):
        self.set_window_marks(None, False, False)

    @property
    def duplicate_color(self) -> int | None:
        return self._duplicate_color

    def set_duplicate_color(self, color: int | None):
        """Which of DUPLICATE_COLORS the cell is bordered in, with the others
        playing the same video; None for no border."""

        if color == self._duplicate_color:
            return

        self._duplicate_color = color
        self._block.overlay.set_duplicate_color(color)
        self._block.keep_overlay_marks()

    def set_found(self, is_found: bool):
        """Bordered as the video Find Video went to, or no longer."""

        if is_found == self._is_found:
            return

        self._is_found = is_found
        self._block.overlay.set_is_found(is_found)
        self._block.keep_overlay_marks()

    @property
    def is_picture_changed(self) -> bool:
        params = self._block.video_params
        return params is not None and params.picture.is_changed

    @property
    def is_kept(self) -> bool:
        """Whether there is anything to show with the controls out of sight:
        only the window's marks, and the border of a duplicate or of the
        video found. A picture changed
        alone is marked only with the controls."""

        return (
            self._number is not None
            or self._is_picked
            or self._is_pointed
            or self._duplicate_color is not None
            or self._is_found
        )

    def sync(self):
        """The marks on the overlay as they are now."""

        self._block.overlay.set_cell_marks(
            self._number, self._is_picked, self._is_pointed, self.is_picture_changed
        )
        self._block.keep_overlay_marks()
