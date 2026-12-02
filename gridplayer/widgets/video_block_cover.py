"""A video block's cover: a picture over the video, opened paused from
Favourites or a playlist, until it is first played (see utils.covers);
and after, small in a corner of the cell while it is paused, as the
settings say."""

from pathlib import Path

from PyQt5.QtGui import QImage

from gridplayer.params.static import VideoInitialState
from gridplayer.settings import Settings
from gridplayer.utils import covers
from gridplayer.utils.qt import translate
from gridplayer.widgets.video_block_guards import VideoBlockPart


class CoverControl(VideoBlockPart):
    def __init__(self, block):
        super().__init__(block)

        # the cover waited for, by its key
        self._key: str | None = None
        self._is_listening = False

        # the cover shown small while paused, read once a video, by its key
        self._thumbnail_key: str | None = None
        self._thumbnail: QImage | None = None

    @property
    def is_shown(self) -> bool:
        return self._block.overlay.has_cover

    def video_set(self):
        """The video put in the cell: its cover looked up, if it is to have
        one, and shown as it comes; said to be looked for meanwhile, unless
        it was kept, and said not to be found, if it is not."""

        self._forget_thumbnail()

        params = self._block.video_params

        if params is None or not params.is_cover_wanted:
            self._let_go()
            return

        uri = params.uri

        if not isinstance(uri, Path):
            self._let_go()
            return

        rule = covers.rule_from_settings()
        key = covers.cover_key(rule, uri.stem)
        is_kept = covers.is_kept(key)

        # one outside the pattern shown a cover all the same if one was
        # found for it (Manage Favourites' Find Covers for Selected), but
        # not looked for
        if not is_kept and not (rule.is_set and covers.is_matching(uri, rule.pattern)):
            self._let_go()
            return

        fetcher = covers.fetcher()

        if not self._is_listening:
            fetcher.found.connect(self._on_found)
            self._is_listening = True

        self._key = key

        if not is_kept:
            self._block.overlay.show_cover_note(
                translate("Covers", "Looking for cover..."), is_lasting=True
            )

        fetcher.cover(rule, uri.stem)

    def played(self):
        """Played: the cover gone, for good."""

        params = self._block.video_params

        if params is not None:
            params.is_cover_wanted = None

        self._let_go()

    @property
    def is_thumbnail_shown(self) -> bool:
        return self._block.overlay.has_cover_thumbnail

    def playback_changed(self):
        """Paused, with no whole cover over it: its cover small in a
        corner, if it has one kept and the settings say so; playing, none."""

        params = self._block.video_params
        settings = Settings()

        is_shown = (
            params is not None
            and params.playback_state == VideoInitialState.PAUSED
            and not params.is_cover_wanted
            and not self.is_shown
            and settings.get("covers/paused_thumbnail")
        )

        image = self._thumbnail_image() if is_shown else None

        if image is None:
            if self.is_thumbnail_shown:
                self._block.overlay.set_cover_thumbnail(None)
            return

        self._block.overlay.set_cover_thumbnail(
            image,
            settings.get("covers/thumbnail_corner"),
            settings.get("covers/thumbnail_size"),
        )

    def apply_settings(self):
        """Shown small, moved, resized or taken away as the settings now
        say; a cover found since read again."""

        self._forget_thumbnail()
        self.playback_changed()

    def _thumbnail_image(self) -> QImage | None:
        uri = self._block.video_params.uri

        if not isinstance(uri, Path):
            return None

        key = covers.cover_key(covers.rule_from_settings(), uri.stem)

        if key != self._thumbnail_key:
            data = covers.kept_cover(key)
            image = QImage.fromData(data) if data else QImage()
            self._thumbnail_key = key
            self._thumbnail = None if image.isNull() else image

        return self._thumbnail

    def _forget_thumbnail(self):
        self._thumbnail_key = None
        self._thumbnail = None

        if self.is_thumbnail_shown:
            self._block.overlay.set_cover_thumbnail(None)

    def cleanup(self):
        self._let_go()
        self._forget_thumbnail()

        if self._is_listening:
            covers.fetcher().found.disconnect(self._on_found)
            self._is_listening = False

    def _on_found(self, key: str, image):
        if key != self._key:
            return

        params = self._block.video_params

        if params is None or not params.is_cover_wanted:
            return

        if image is None:
            self._block.overlay.show_cover_note(translate("Covers", "No cover found"))
            return

        self._block.overlay.clear_cover_note()
        self._block.overlay.set_cover(image)

    def _let_go(self):
        self._key = None

        overlay = self._block.overlay
        overlay.clear_cover_note()

        if overlay.has_cover:
            overlay.set_cover(None)
