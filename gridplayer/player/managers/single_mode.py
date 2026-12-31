from PyQt6.QtCore import pyqtSignal

from gridplayer.params.static import NO_FILL_LIMIT, StripMode, StripSide
from gridplayer.player.managers.base import ManagerBase
from gridplayer.playlist_settings import PlaylistSettings
from gridplayer.settings import Settings
from gridplayer.utils.layout.strip import StripVideos


def video_shown_alone(ctx):
    """The one video in sight on its own, None with several: the only one
    open, or in Single Mode the one shown big, not those in the strip. The
    window and the system's media controls are named after it."""

    video_blocks = list(ctx.video_blocks)

    if ctx.is_single_mode:
        # closed, it is still the big one until Single Mode hears of it
        big = ctx.commands.single_mode_video()
        return big if any(vb is big for vb in video_blocks) else None

    return video_blocks[0] if len(video_blocks) == 1 else None


def video_name(vb) -> str:
    """What a video is called: its title, or its file's or link's name."""

    return vb.title or vb.video_params.uri_name


class SingleModeManager(ManagerBase):
    """One video shown big, the others out of sight; or, with the strip on,
    small in a strip beside it, still playing (see strip_layout). Show Big
    on one in the strip, a click by default, shows it big instead: in
    the Strip, it trades places with the big one; in the Fixed Strip, every
    video keeps its place, the big one's held (see HeldPlace); the Vertical
    Strip is as the Strip, in one column to scroll. It plays from
    then on, paused before or not, and the one big till then is paused.

    Dragged from the strip next to a big one, a video is shown big beside
    it, both playing (see enlarge). Closed, a big one is put back in the
    strip, paused, rather than closed (see put_back); with the last put
    back, none is big. The strip can be hidden (see toggle_collapsed).

    The one shown big, in Fill, fills the window only where that cuts no
    more of it than the playlist allows, and is shown whole otherwise (see
    apply_crop)."""

    mode_changed = pyqtSignal()

    def __init__(self, **kwargs):
        super().__init__(**kwargs)

        self._ctx.is_single_mode = False
        self._ctx.is_pause_background_videos = Settings().get(
            "playlist/pause_background_videos"
        )

        # the videos shown big, in their order, and the one of them shown so
        # last, for the next one picked to take the place of; and the others
        # in the strip's order: one shown big trades places with the one it
        # takes the place of, the rest of the strip staying as it is
        self._big = []
        self._main = None
        self._strip = []
        # where those dragged out of the strip were in it, to go back to
        self._places = {}
        self._is_collapsed = False
        # the width set as last seen, for one moved by hand to be let go of
        # once another is set
        self._strip_width = self.strip_width()

        self._pre_sm_states = {}

        # the videos given Single Mode's fill limit, those shown big
        self._cropped = []

    @property
    def commands(self):
        return {
            "next_single_video": self.next_single_video,
            "previous_single_video": self.previous_single_video,
            "toggle_single_video": self.toggle_single_video,
            "is_single_mode": lambda: self._ctx.is_single_mode,
            "single_mode_video": self.single_mode_video,
            "strip_videos": self.strip_videos,
            "is_active_in_strip": self.is_active_in_strip,
            "show_big": self.show_big,
            "enlarge": self.enlarge,
            "show_in_single_mode": self.show_in_single_mode,
            "put_back_in_strip": self.put_back,
            "is_strip_there": self.is_strip_there,
            "is_strip_collapsed": lambda: self._is_collapsed,
            "toggle_strip_collapsed": self.toggle_collapsed,
            "is_more_than_one_video": lambda: len(self._ctx.video_blocks) > 1,
            "is_single_mode_available": self.is_single_mode_available,
            "is_pause_background_videos": lambda: self._ctx.is_pause_background_videos,
            "set_pause_background_videos": self.set_pause_background_videos,
            "toggle_pause_background_videos": self.toggle_pause_background_videos,
            "is_single_mode_strip_set_to": lambda mode: self.strip_mode() == mode,
            "set_single_mode_strip": self.choose_strip,
            "is_single_mode_strip_side_set_to": lambda side: self.strip_side() == side,
            "is_single_mode_strip_side_available": self.is_strip_side_available,
            "set_single_mode_strip_side": self.choose_strip_side,
            "is_single_mode_crop_set_to": lambda crop: self.crop() == crop,
            "set_single_mode_crop": self.choose_crop,
        }

    def set_video_count(self, video_count):
        """Exit single mode when number of videos change"""

        if self._ctx.is_single_mode:
            self.single_mode_off()

    def is_single_mode_available(self):
        return (
            len(self._ctx.video_blocks) >= 1
            and self._ctx.commands.grid_cell_count() > 1
        )

    def single_mode_video(self):
        """The video shown big, in Single Mode; of several, the last."""

        return self._main if self._ctx.is_single_mode else None

    def strip_videos(self) -> StripVideos | None:
        """The strip as the grid lays it out (see StripVideos), None with
        no strip shown."""

        mode = self.strip_mode()
        if (
            not self._ctx.is_single_mode
            or mode == StripMode.OFF
            or len(self._ctx.video_blocks) < 2
            # closed, Single Mode about to be left
            or not set(self._big) <= set(self._ctx.video_blocks)
        ):
            return None

        if mode == StripMode.FIXED:
            strip = self._ordered_blocks()
        else:
            # in the strip's order, any not in it yet after
            others = self._others()
            kept = [vb for vb in self._strip if vb in set(others)]
            strip = kept + [vb for vb in others if vb not in set(kept)]

        return StripVideos(
            list(self._big),
            strip,
            self.strip_side(),
            mode == StripMode.VERTICAL,
            PlaylistSettings().get("playlist/single_mode_strip_columns"),
            self.strip_width() / 100 or None,
            self._is_collapsed,
        )

    def is_active_in_strip(self) -> bool:
        """Whether the active video is one of the strip's, not the one shown
        big."""

        active = self._ctx.active_block
        return (
            self._ctx.is_single_mode
            and self.is_strip()
            and active is not None
            and active not in self._big
        )

    def is_strip_there(self) -> bool:
        """Whether there is a strip, hidden or not."""

        return self.strip_videos() is not None

    def toggle_collapsed(self):
        """The strip hidden, its videos paused as any out of sight are, or
        shown again."""

        if not self.is_strip_there():
            return

        self._is_collapsed = not self._is_collapsed
        self.set_strip(self.strip_mode())
        self._ctx.commands.update_active_under_mouse()

    def enlarge(self, vb, place: int):
        """One of the strip's shown big too, at this place among the big
        ones, and playing; they play on."""

        if not self.is_strip_there() or vb in self._big:
            return

        if vb in self._strip:
            self._places[vb.id] = self._strip.index(vb)
            self._strip.remove(vb)
        self._big.insert(place, vb)
        self._main = vb
        self._pre_sm_states.pop(vb.id, None)
        self.apply_crop()
        self.mode_changed.emit()

        vb.set_pause_settled(False)
        self._ctx.commands.update_active_under_mouse()

    def put_back(self, vb) -> bool:
        """One shown big back in the strip, paused. False where it isn't, or
        there is no strip: it is for closing then."""

        if vb not in self._big or not self.is_strip_there():
            return False

        self._big.remove(vb)
        if self._main is vb:
            self._main = self._big[-1] if self._big else None
        self._strip.insert(self._place_of(vb), vb)
        if not self._big:
            # nothing else to see
            self._is_collapsed = False
        self.apply_crop()

        vb.set_pause_settled(True)
        self.set_strip(self.strip_mode())
        self._ctx.commands.update_active_under_mouse()
        return True

    def _place_of(self, vb) -> int:
        # where it was in the strip, or before the first after it in the grid
        place = self._places.pop(vb.id, None)
        if place is not None:
            return min(place, len(self._strip))
        blocks = self._ordered_blocks()
        after = set(blocks[blocks.index(vb) + 1 :]) if vb in blocks else set()
        return next(
            (index for index, other in enumerate(self._strip) if other in after),
            len(self._strip),
        )

    def show_big(self):
        if self.is_active_in_strip():
            self._show_big(self._ctx.active_block)

    def strip_mode(self) -> StripMode:
        return PlaylistSettings().get("playlist/single_mode_strip")

    def is_strip(self) -> bool:
        return self.strip_mode() != StripMode.OFF

    def choose_strip(self, mode: StripMode):
        PlaylistSettings().set("playlist/single_mode_strip", mode)
        self.set_strip(mode)

    def strip_width(self) -> int:
        """In percent of the window, 0 for as wide as its videos take."""

        return PlaylistSettings().get("playlist/single_mode_strip_width")

    def apply_strip(self, *_):
        """The strip as its settings have it now: another width set, in place
        of one it was moved to by hand."""

        width = self.strip_width()
        if width != self._strip_width:
            self._strip_width = width
            self._ctx.commands.forget_strip_share()

        self.set_strip(self.strip_mode())

    def set_strip(self, mode: StripMode):
        """The others shown in the strip, playing, or out of sight."""

        if not self._ctx.is_single_mode:
            return

        if mode == StripMode.OFF:
            self._keep_one_big()

        for vb in self._others():
            if mode != StripMode.OFF and not self._is_collapsed:
                self._restore_playing(vb)
            else:
                self._pause_playing(vb)
                vb.hide()

        # the grid shows those in the strip as it lays them out
        self.mode_changed.emit()

    def _keep_one_big(self):
        # with no strip, one video is in sight
        if self._main is None:
            self._main = next(iter(self._ordered_blocks()), None)
            if self._main is None:
                return
            self._main.show()
        for vb in self._big:
            if vb is not self._main:
                self._strip.append(vb)
        if self._main in self._strip:
            self._strip.remove(self._main)
        self._big = [self._main]
        self._places.clear()
        self.apply_crop()

    def strip_side(self) -> StripSide:
        return PlaylistSettings().get("playlist/single_mode_strip_side")

    def is_strip_side_available(self, side: StripSide) -> bool:
        """Whether the strip can go there: a vertical one goes along neither
        the top nor the bottom."""

        mode = self.strip_mode()
        if mode == StripMode.VERTICAL:
            return side not in {StripSide.TOP, StripSide.BOTTOM}
        return mode != StripMode.OFF

    def choose_strip_side(self, side: StripSide):
        PlaylistSettings().set("playlist/single_mode_strip_side", side)
        self.relayout()

    def relayout(self, *_):
        # the grid lays the strip out again, on its side as it is now
        if self._ctx.is_single_mode:
            self.mode_changed.emit()

    def crop(self) -> int:
        """How much of the video shown big may be cut to fill the window,
        in percent (see ViewParams.fill_limit)."""

        return PlaylistSettings().get("playlist/single_mode_crop")

    def choose_crop(self, crop: int):
        PlaylistSettings().set("playlist/single_mode_crop", crop)
        self.apply_crop()

    def apply_crop(self, *_):
        """The videos shown big filling the window as far as the playlist
        allows them to be cut, those shown big till now as they were."""

        blocks = list(self._ctx.video_blocks)
        big = self._big if self._ctx.is_single_mode else []
        big = [vb for vb in big if vb in blocks]

        for vb in self._cropped:
            if vb not in big and vb in blocks:
                vb.view.set_fill_limit(NO_FILL_LIMIT)

        for vb in big:
            vb.view.set_fill_limit(self.crop())
        self._cropped = big

    def set_pause_background_videos(self, is_pause):
        was_pause = self._ctx.is_pause_background_videos
        self._ctx.is_pause_background_videos = is_pause
        if not self._ctx.is_single_mode or was_pause == is_pause:
            return

        if is_pause:
            self._pause_hidden_videos()
        else:
            self._restore_hidden_videos()

    def toggle_pause_background_videos(self):
        value = not self._ctx.is_pause_background_videos
        PlaylistSettings().set("playlist/pause_background_videos", value)
        self.set_pause_background_videos(value)

    def _others(self):
        return [vb for vb in self._ctx.video_blocks if vb not in self._big]

    def _hidden(self):
        # those out of sight: none, with the strip in it
        if self.is_strip() and not self._is_collapsed:
            return []
        return self._others()

    def _pause_hidden_videos(self):
        for vb in self._hidden():
            self._pause_playing(vb)

    def _restore_hidden_videos(self):
        for vb in self._hidden():
            self._restore_playing(vb)

    def toggle_single_video(self):
        if self._ctx.is_single_mode:
            self.single_mode_off()
            return

        if not self.is_single_mode_available():
            return

        self.single_mode_on()

    def next_single_video(self):
        self._switch_single_video(is_before=False)

    def previous_single_video(self):
        self._switch_single_video(is_before=True)

    def single_mode_on(self):
        if self._ctx.active_block is None:
            return

        self._main = self._ctx.active_block
        self._big = [self._main]
        self._places.clear()
        self._strip = [vb for vb in self._ordered_blocks() if vb is not self._main]
        self._ctx.is_single_mode = True

        for vb in self._hidden():
            self._pause_playing(vb)
            vb.hide()

        self.mode_changed.emit()
        self.apply_crop()

    def single_mode_off(self):
        self._ctx.is_single_mode = False

        for vb in self._others():
            self._restore_playing(vb)

        # The grid shows the hidden videos as it lays them out again, all at
        # once. Shown here one by one, each would lay the grid out on the spot.
        self.mode_changed.emit()
        self.apply_crop()

    def _switch_single_video(self, is_before):
        if not self._ctx.is_single_mode:
            return

        next_sv = self._find_next_single_video(self._main, is_before)
        if next_sv is None or next_sv is self._main:
            return

        self._show_instead(next_sv)

    def show_in_single_mode(self, vb):
        """In Single Mode, this video big, if it isn't: to be seen at all
        with no strip."""

        if self._ctx.is_single_mode and vb not in self._big:
            self._show_instead(vb)

    def _show_instead(self, next_sv):

        if self.is_strip():
            self._show_big(next_sv)
            return

        current_sv = self._main
        self._set_main(next_sv)

        self._pause_playing(current_sv)
        current_sv.hide()

        self._restore_playing(next_sv)
        next_sv.show()

    def _show_big(self, vb):
        # one of the strip's, in the big one's place
        if vb is None or vb in self._big:
            return

        before = self._main
        self._set_main(vb)
        self._pre_sm_states.pop(vb.id, None)
        self.mode_changed.emit()

        # these two alone, where playing and pausing is synced too; one
        # picked right after another, still starting, is paused all the same
        if before is not None:
            before.set_pause_settled(True)
        vb.set_pause_settled(False)

        # another video under the pointer now, the one shown big till now;
        # with a button held, once it is let go of
        self._ctx.commands.update_active_under_mouse()

    def _set_main(self, vb):
        # the one shown big till now in the place it leaves in the strip
        before = self._main
        if vb in self._strip:
            place = self._strip.index(vb)
            self._strip[place : place + 1] = [] if before is None else [before]
        if before is None:
            self._big = [vb]
        else:
            self._big[self._big.index(before)] = vb
        self._main = vb
        self.apply_crop()

    def _ordered_blocks(self):
        return self._ctx.video_blocks.blocks_for_ids(self._ctx.commands.layout_order())

    def _find_next_single_video(self, current_sv, is_before):
        # those big already beside it are passed over
        blocks = [
            vb
            for vb in self._ordered_blocks()
            if vb is current_sv or vb not in self._big
        ]
        if current_sv is None:
            return blocks[-1 if is_before else 0] if blocks else None
        if current_sv not in blocks:
            return current_sv
        idx = blocks.index(current_sv)
        if is_before:
            return blocks[idx - 1]
        return blocks[(idx + 1) % len(blocks)]

    def _pause_playing(self, vb):
        if not self._ctx.is_pause_background_videos:
            return
        if vb.video_params.is_paused:
            return
        self._pre_sm_states[vb.id] = False
        vb.set_pause(True)

    def _restore_playing(self, vb):
        pre_sm_state = self._pre_sm_states.pop(vb.id, None)
        if pre_sm_state is not None:
            vb.set_pause(pre_sm_state)
