"""A video block's cover: a picture over the video, opened paused from
Favourites or a playlist, until it is first played (see utils.covers)."""

from pathlib import Path

from gridplayer.utils import covers
from gridplayer.utils.qt import translate
from gridplayer.widgets.video_block_guards import VideoBlockPart


class CoverControl(VideoBlockPart):
    def __init__(self, block):
        super().__init__(block)

        # the cover waited for, by its key
        self._key: str | None = None
        self._is_listening = False

    @property
    def is_shown(self) -> bool:
        return self._block.overlay.has_cover

    def video_set(self):
        """The video put in the cell: its cover looked up, if it is to have
        one, and shown as it comes; said to be looked for meanwhile, unless
        it was kept, and said not to be found, if it is not."""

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

    def cleanup(self):
        self._let_go()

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
