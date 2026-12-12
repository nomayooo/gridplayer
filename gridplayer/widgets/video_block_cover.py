"""A video block's cover: a picture over the video, opened paused from
Favourites or a playlist, until it is first played (see utils.covers);
and after, small in a corner of the cell while it is paused, as the
settings say.

A video with no cover of its own shows a frame of it instead, if one was
taken and kept (see utils.frame_covers) and the settings say so: one whose
cover is looked for and not found, and one not looked for. A frame is
taken only when asked: here by Find Cover (none found) or New Random Cover
Frame, or in Manage Favourites."""

from pathlib import Path

from PyQt6.QtCore import QBuffer, QIODevice, Qt
from PyQt6.QtGui import QImage

from gridplayer.params.static import VideoInitialState
from gridplayer.settings import Settings
from gridplayer.utils import covers, frame_covers
from gridplayer.utils.qt import translate
from gridplayer.utils.screenshots import frame_image, remove_frame_file
from gridplayer.widgets.video_block_guards import VideoBlockPart


class CoverControl(VideoBlockPart):
    def __init__(self, block):
        super().__init__(block)

        # the cover waited for, by its key
        self._key: str | None = None
        self._is_listening = False

        # the frame waited for, by its key, whether it is to be the cover
        # over the video, and whether it is one asked for anew
        self._frame_key: str | None = None
        self._is_frame_cover = False
        self._is_new_frame = False
        self._is_listening_frames = False

        # the cover looked for anew by Find Cover, by its key
        self._find_key: str | None = None
        self._is_listening_find = False

        # the cover being set from a link, by its key
        self._url_key: str | None = None
        self._is_listening_url = False

        # the cover shown small while paused, read once a video, by its key
        self._thumbnail_key: str | None = None
        self._thumbnail: QImage | None = None

    @property
    def is_shown(self) -> bool:
        return self._block.overlay.has_cover

    @property
    def has_own_cover(self) -> bool:
        """A cover of its own kept, found on a site, shown in place of a
        frame."""

        uri = self._uri()

        return uri is not None and covers.is_kept(
            covers.cover_key(covers.rule_from_settings(), uri.stem)
        )

    @property
    def is_frame_wanted(self) -> bool:
        return bool(Settings().get("covers/random_frame"))

    def video_set(self):
        """The video put in the cell: its cover looked up, if it is to have
        one, and shown as it comes; said to be looked for meanwhile, unless
        it was kept, and said not to be found, if it is not. With none to
        look for, or none found, the frame kept of it instead, if any."""

        self._forget_thumbnail()
        self._forget_frame()

        params = self._block.video_params

        if params is None or not params.is_cover_wanted:
            self._let_go()
            return

        uri = self._uri()

        if uri is None:
            self._let_go()
            return

        rule = covers.rule_from_settings()
        key = covers.cover_key(rule, uri.stem)
        is_kept = covers.is_kept(key)

        # one outside the pattern shown a cover all the same if one was
        # found for it (Manage Favourites' Find Covers for Selected), but
        # not looked for: a frame of it, if it is to have one
        if not is_kept and not (rule.is_set and covers.is_matching(uri, rule.pattern)):
            self._let_go()
            self._show_kept_frame(uri)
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

        self._is_frame_cover = False
        self._let_go()

    def new_frame(self):
        """Another frame taken, from another random point, and kept in place
        of the one before: shown where that one was."""

        uri = self._uri()

        if uri is None:
            return

        self._block.overlay.show_cover_note(
            translate("Covers", "Taking a new frame..."), is_lasting=True
        )

        params = self._block.video_params
        # over the video in place of the frame shown, or of none shown
        is_cover = (self._is_frame_cover and self.is_shown) or (
            bool(params.is_cover_wanted) and not self.is_shown
        )

        self._ask_frame(uri, is_cover=is_cover, is_again=True)

    def find(self):
        """Its cover looked for anew, whatever its path, as Manage
        Favourites' Find Covers for Selected does: one found kept in place
        of any before and shown where that was. None found: a frame taken
        of it, if frames are wanted and none is kept."""

        uri = self._uri()

        if uri is None:
            return

        rule = covers.rule_from_settings()

        if not rule.usable_sources:
            self._block.overlay.show_cover_note(
                translate("Covers", "Set where covers are looked for in Settings")
            )
            return

        fetcher = covers.fetcher()

        if not self._is_listening_find:
            fetcher.found.connect(self._on_find_came)
            self._is_listening_find = True

        # what video_set asked for is asked anew here: come, it is this one's
        self._key = None

        self._block.overlay.show_cover_note(
            translate("Covers", "Looking for cover..."), is_lasting=True
        )
        self._find_key = fetcher.cover(rule, uri.stem, is_again=True)

    def _on_find_came(self, key: str, image):
        if key != self._find_key:
            return

        self._find_key = None
        params = self._block.video_params
        overlay = self._block.overlay
        is_waiting = params is not None and bool(params.is_cover_wanted)

        if image is not None:
            if is_waiting:
                # its own now, not the frame
                self._frame_key = None
                self._is_frame_cover = False
                overlay.clear_cover_note()
                overlay.set_cover(image)
            else:
                overlay.show_cover_note(translate("Covers", "Cover found"))

            self._forget_thumbnail()
            self.playback_changed()
            return

        uri = self._uri()

        if uri is None or not self.is_frame_wanted:
            overlay.show_cover_note(translate("Covers", "No cover found"))
            return

        # a frame kept of it: shown, or there to be had
        if is_waiting and not self.is_shown and self._show_kept_frame(uri):
            return

        if covers.is_kept(frame_covers.frame_key(uri)):
            overlay.show_cover_note(translate("Covers", "No cover found"))
            return

        overlay.show_cover_note(
            translate("Covers", "No cover found, taking a frame..."), is_lasting=True
        )
        self._ask_frame(uri, is_cover=is_waiting and not self.is_shown, is_again=True)

    def set_from_url_dialog(self):
        """Its cover set from a link asked for (Set Cover from URL)."""

        uri = self._uri()

        if uri is None:
            return

        from gridplayer.dialogs.cover_url import ask_cover_url

        url = ask_cover_url(self._block, uri.name)

        if url:
            self.set_from_url(url)

    def set_from_url(self, url: str):
        """Its cover set to the picture at a link, kept in place of any
        before, or a frame: shown where that was, over the video while it
        is waiting to be played, small while paused after."""

        uri = self._uri()

        if uri is None:
            return

        fetcher = covers.fetcher()

        if not self._is_listening_url:
            fetcher.found.connect(self._on_url_found)
            fetcher.not_set.connect(self._on_url_not_set)
            self._is_listening_url = True

        self._block.overlay.show_cover_note(
            translate("Covers", "Setting cover..."), is_lasting=True
        )
        self._url_key = fetcher.set_from_url(covers.rule_from_settings(), uri.stem, url)

    def set_from_frame(self, frame, view):
        """Its cover set to the frame shown now (Set Current Frame as
        Cover), as it is shown, kept in place of any before, or a frame:
        shown where that was, as one set from a link is. The frame is what
        a screenshot takes: a PNG file VLC wrote, or the picture itself."""

        # VLC says none could be taken with no file, the others with None
        is_taken = frame is not None and frame != ""

        try:
            data = _cover_data(frame, view) if is_taken else None
        except OSError:
            data = None
        finally:
            if isinstance(frame, str) and is_taken:
                remove_frame_file(frame)

        uri = self._uri()

        if uri is None:
            return

        if data is None:
            self._block.overlay.show_cover_note(
                translate("Covers", "No frame to set as the cover")
            )
            return

        fetcher = covers.fetcher()

        if not self._is_listening_url:
            fetcher.found.connect(self._on_url_found)
            fetcher.not_set.connect(self._on_url_not_set)
            self._is_listening_url = True

        self._url_key = covers.cover_key(covers.rule_from_settings(), uri.stem)
        fetcher.set_from_image(covers.rule_from_settings(), uri.stem, data)

    def _on_url_found(self, key: str, image):
        if key != self._url_key or image is None:
            return

        self._url_key = None
        params = self._block.video_params
        overlay = self._block.overlay

        if params is not None and params.is_cover_wanted:
            # its own now, not the frame
            self._frame_key = None
            self._is_frame_cover = False
            overlay.clear_cover_note()
            overlay.set_cover(image)
        else:
            overlay.show_cover_note(translate("Covers", "Cover set"))

        self._forget_thumbnail()
        self.playback_changed()

    def _on_url_not_set(self, key: str, why: str):
        if key != self._url_key:
            return

        self._url_key = None
        self._block.overlay.show_cover_note(
            translate("Covers", "Cover not set: {WHY}").format(WHY=why)
        )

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

    def _uri(self) -> Path | None:
        params = self._block.video_params

        if params is None or not isinstance(params.uri, Path):
            return None

        return params.uri

    def _thumbnail_image(self) -> QImage | None:
        """Its own cover, kept; else the frame kept of it, if frames are
        wanted. None taken for it here: one is had once it has been shown
        as the cover, or in Manage Favourites."""

        uri = self._uri()

        if uri is None:
            return None

        key = covers.cover_key(covers.rule_from_settings(), uri.stem)

        if not covers.is_kept(key) and self.is_frame_wanted:
            frame_key = frame_covers.frame_key(uri)

            if covers.is_kept(frame_key):
                key = frame_key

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
        self._forget_frame()

        if self._is_listening:
            covers.fetcher().found.disconnect(self._on_found)
            self._is_listening = False

        if self._is_listening_frames:
            frame_covers.fetcher().found.disconnect(self._on_frame)
            self._is_listening_frames = False

        if self._is_listening_find:
            covers.fetcher().found.disconnect(self._on_find_came)
            self._is_listening_find = False
        self._find_key = None

        if self._is_listening_url:
            fetcher = covers.fetcher()
            fetcher.found.disconnect(self._on_url_found)
            fetcher.not_set.disconnect(self._on_url_not_set)
            self._is_listening_url = False
        self._url_key = None

    def _on_found(self, key: str, image):
        if key != self._key:
            return

        params = self._block.video_params

        if params is None or not params.is_cover_wanted:
            return

        if image is None:
            uri = self._uri()

            if uri is not None and self._show_kept_frame(uri):
                self._key = None
                return

            self._block.overlay.show_cover_note(translate("Covers", "No cover found"))
            return

        self._block.overlay.clear_cover_note()
        self._block.overlay.set_cover(image)

    def _show_kept_frame(self, uri: Path) -> bool:
        """The frame kept of it shown as its cover, if frames are wanted:
        whether there is one."""

        if not self.is_frame_wanted:
            return False

        key = frame_covers.frame_key(uri)
        data = covers.kept_cover(key)
        image = QImage.fromData(data) if data else QImage()

        if image.isNull():
            return False

        self._frame_key = key
        self._is_frame_cover = True

        overlay = self._block.overlay
        overlay.clear_cover_note()
        overlay.set_cover(image)

        return True

    def _ask_frame(self, uri: Path, is_cover: bool, is_again: bool = False):
        fetcher = frame_covers.fetcher()

        if not self._is_listening_frames:
            fetcher.found.connect(self._on_frame)
            self._is_listening_frames = True

        self._frame_key = frame_covers.frame_key(uri)
        self._is_frame_cover = is_cover
        self._is_new_frame = is_again

        fetcher.frame(uri, is_again=is_again)

    def _on_frame(self, key: str, image):
        if key != self._frame_key:
            return

        is_new = self._is_new_frame
        self._is_new_frame = False

        params = self._block.video_params
        is_cover = (
            self._is_frame_cover and params is not None and bool(params.is_cover_wanted)
        )

        overlay = self._block.overlay

        if image is None:
            if is_cover or is_new:
                overlay.show_cover_note(translate("Covers", "No frame could be taken"))
            return

        if is_cover:
            overlay.clear_cover_note()
            overlay.set_cover(image)
        elif is_new:
            overlay.show_cover_note(translate("Covers", "New frame kept"))

        # read again, the one before it replaced
        self._forget_thumbnail()
        self.playback_changed()

    def _forget_frame(self):
        self._frame_key = None
        self._is_frame_cover = False
        self._is_new_frame = False

    def _let_go(self):
        self._key = None

        overlay = self._block.overlay
        overlay.clear_cover_note()

        if overlay.has_cover:
            overlay.set_cover(None)


def _cover_data(frame, view) -> bytes | None:
    """The frame as it is shown, no wider than a frame cover, as a JPEG."""

    image = frame_image(frame, view)

    if image.width() > frame_covers.MAX_WIDTH:
        image = image.scaledToWidth(
            frame_covers.MAX_WIDTH, Qt.TransformationMode.SmoothTransformation
        )

    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)

    if not image.save(buffer, "JPG", 90):
        return None

    return bytes(buffer.data())
