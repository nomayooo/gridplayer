"""Manage Favourites' covers: a column saying which videos have one, and
covers looked for, for the videos picked or for all those without one
(utils.covers). A video with none has a frame of it taken, as its cover,
if the settings say so (utils.frame_covers)."""

from pathlib import Path

from PyQt5.QtCore import QObject, QSize, Qt, pyqtSignal
from PyQt5.QtGui import QIcon, QImage, QImageReader, QPixmap

from gridplayer.utils import covers, frame_covers
from gridplayer.utils.qt import count_txt, translate

# what a video's cover is kept under, None for one that has none (its file
# does not match the pattern set)
ITEM_COVER_KEY = Qt.UserRole + 3

# how large a cover is drawn in the tooltip of its cell, in pixels
TOOLTIP_COVER_HEIGHT = 240


def _cover_icon(key: str) -> QIcon:
    """The cover kept, small: read at that size, not whole."""

    reader = QImageReader(str(covers.covers_dir() / key))
    reader.setDecideFormatFromContent(True)

    size = reader.size()
    if size.isValid() and size.height() > 0:
        height = 32
        reader.setScaledSize(
            QSize(max(1, size.width() * height // size.height()), height)
        )

    image = reader.read()

    if image.isNull():
        return QIcon()

    return QIcon(QPixmap.fromImage(image))


class FavouriteCovers(QObject):
    """A tree of Manage Favourites' covers: which have one, said in a
    column of its own, and those to look for looked for, two at a time
    (covers.CoverFetcher), as many as are left said as they come."""

    # the count of those looked for, or of those left, has changed
    progressed = pyqtSignal()
    # frames have come, by their keys
    framed = pyqtSignal(set)

    def __init__(self, tree, column: int, favourite_role: int, parent=None):
        super().__init__(parent)

        self._tree = tree
        self._column = column
        self._favourite_role = favourite_role

        self.rule = covers.rule_from_settings()
        self.is_framing = frame_covers.is_on()

        # those this window looks for, and how each went
        self._looked_for: list[str] = []
        self._looking: set[str] = set()
        self._not_found: set[str] = set()
        self._found_now: set[str] = set()
        # those asked of the fetcher by this window, to take back if it is
        # stopped, rather than others' (the cells') it waits for too
        self._own: set[str] = set()

        self._fetcher = None

        # the frames being taken for this window
        self._framing: set[str] = set()
        self._frame_fetcher = None

    @property
    def is_set(self) -> bool:
        """Videos to have covers, and sites to look for them on."""

        return self.rule.is_set

    @property
    def has_sources(self) -> bool:
        """Sites to look on: all the videos picked can be looked for, the
        pattern or not."""

        return bool(self.rule.usable_sources)

    # the column

    def key_of(self, tree_item, is_any: bool = False) -> str | None:
        """What its cover is kept under; None for a folder, or with no
        site to look on. Any: whatever its path; else None for a video
        whose file does not match the pattern set."""

        video = tree_item.data(0, self._favourite_role)

        if video is None or not self.has_sources:
            return None

        path = Path(video.path)

        if not is_any and not (
            self.is_set and covers.is_matching(path, self.rule.pattern)
        ):
            return None

        return covers.cover_key(self.rule, path.stem)

    def frame_key_of(self, tree_item) -> str | None:
        """What a frame of it is kept under; None for a folder, or with
        frames not wanted."""

        video = tree_item.data(0, self._favourite_role)

        if video is None or not self.is_framing:
            return None

        return frame_covers.frame_key(Path(video.path))

    def shown_key(self, tree_item) -> str | None:
        """What the picture shown for it is kept under: its own cover, else
        a frame of it; None for one with neither."""

        key = self.key_of(tree_item, is_any=True)

        if key is not None and covers.is_kept(key):
            return key

        frame = self.frame_key_of(tree_item)

        if frame is not None and covers.is_kept(frame):
            return frame

        return None

    def show(self, tree_item) -> None:
        """Its cell said as it is now: one outside the pattern said only
        once it has a cover or a frame, or has been looked for."""

        key = self.key_of(tree_item, is_any=True)
        tree_item.setData(0, ITEM_COVER_KEY, key)

        column = self._column

        is_kept = key is not None and covers.is_kept(key)
        frame = None if is_kept else self.frame_key_of(tree_item)
        is_framed = frame is not None and covers.is_kept(frame)
        is_said = is_framed or (
            key is not None
            and (
                is_kept
                or key in self._looking
                or key in self._not_found
                or self.key_of(tree_item) is not None
            )
        )

        if not is_said:
            tree_item.setText(column, "")
            tree_item.setIcon(column, QIcon())
            tree_item.setToolTip(column, "")
            return

        if key in self._looking:
            text = translate("Favourites", "Looking...")
        elif key in self._not_found and is_kept:
            text = translate("Favourites", "None found, kept the one before")
        elif key in self._not_found and is_framed:
            text = translate("Favourites", "None found, random frame")
        elif key in self._not_found:
            text = translate("Favourites", "None found")
        elif is_kept:
            text = translate("Favourites", "Found")
        elif is_framed:
            text = translate("Favourites", "Random frame")
        else:
            text = translate("Favourites", "No cover")

        shown = key if is_kept else frame if is_framed else None

        tree_item.setText(column, text)
        tree_item.setIcon(column, _cover_icon(shown) if shown else QIcon())

        if shown:
            # a rich tooltip, the picture read off its file
            path = (covers.covers_dir() / shown).as_posix()
            tree_item.setToolTip(
                column,
                f'<img src="{path}" height="{TOOLTIP_COVER_HEIGHT}">',
            )
        else:
            tree_item.setToolTip(column, "")

    def is_kept_key(self, key: str) -> bool:
        return covers.is_kept(key)

    def read_cover(
        self, key: str, box: QSize, is_filling: bool = False
    ) -> QImage | None:
        """The cover kept under a key, read no bigger than needed to fit in
        the box, as it is shaped, or to fill it (is_filling); None for one
        that cannot be read."""

        reader = QImageReader(str(covers.covers_dir() / key))
        reader.setDecideFormatFromContent(True)

        size = reader.size()
        if size.isValid() and size.width() > 0 and size.height() > 0:
            fit = size.scaled(
                box, Qt.KeepAspectRatioByExpanding if is_filling else Qt.KeepAspectRatio
            )
            if fit.width() < size.width():
                reader.setScaledSize(fit)

        image = reader.read()

        return None if image.isNull() else image

    def kept_picture(self, tree_item) -> QPixmap | None:
        """Its cover kept, or the frame kept of it, whole; None for one
        with neither."""

        key = self.shown_key(tree_item)

        if key is None:
            return None

        picture = QPixmap()
        if not picture.loadFromData(covers.kept_cover(key) or b""):
            return None

        return picture

    def show_all(self) -> None:
        for tree_item in self._videos():
            self.show(tree_item)

    def _videos(self) -> list:
        found = []

        def walk(parent_item):
            for index in range(parent_item.childCount()):
                child = parent_item.child(index)
                if child.data(0, self._favourite_role) is None:
                    walk(child)
                else:
                    found.append(child)

        walk(self._tree.invisibleRootItem())

        return found

    # frames

    def make_frames(self, tree_items=None, is_again: bool = False) -> None:
        """A frame taken of each of these, and of those within the folders
        among them (of all, with none given), that has no cover of its own:
        of those with no frame kept either, unless again, when each is
        taken anew, from another point."""

        if not self.is_framing:
            return

        videos = self._videos() if tree_items is None else self._within(tree_items)
        fetcher = self._connected_frame_fetcher()
        asked = set()

        for tree_item in videos:
            frame = self.frame_key_of(tree_item)
            key = self.key_of(tree_item, is_any=True)

            if frame is None or frame in asked:
                continue
            if key is not None and covers.is_kept(key):
                continue
            if not is_again and covers.is_kept(frame):
                continue

            asked.add(frame)
            self._framing.add(frame)
            path = Path(tree_item.data(0, self._favourite_role).path)
            fetcher.frame(path, is_again=is_again)

    def can_make_frames(self, tree_items) -> bool:
        """Any among these, or in the folders among them, that a frame can
        be taken of: frames wanted, and no cover of its own."""

        if not self.is_framing:
            return False

        for tree_item in self._within(tree_items):
            key = self.key_of(tree_item, is_any=True)
            if key is None or not covers.is_kept(key):
                return True

        return False

    def _within(self, tree_items) -> list:
        found = []

        def add(tree_item):
            if tree_item.data(0, self._favourite_role) is None:
                for index in range(tree_item.childCount()):
                    add(tree_item.child(index))
            elif tree_item not in found:
                found.append(tree_item)

        for tree_item in tree_items:
            add(tree_item)

        return found

    def _connected_frame_fetcher(self):
        if self._frame_fetcher is None:
            self._frame_fetcher = frame_covers.fetcher()
            self._frame_fetcher.found.connect(self._on_frame)

        return self._frame_fetcher

    def _on_frame(self, key: str, _image) -> None:
        if key not in self._framing:
            return

        self._framing.discard(key)

        for tree_item in self._videos():
            if self.frame_key_of(tree_item) == key:
                self.show(tree_item)

        self.framed.emit({key})

    # those to look for

    def keys_of(self, tree_items, is_any: bool = False) -> list[str]:
        """Those that can have a cover, of these and of those within the
        folders among them, each once. Any: whatever their paths."""

        keys = []

        def add(tree_item):
            if tree_item.data(0, self._favourite_role) is None:
                for index in range(tree_item.childCount()):
                    add(tree_item.child(index))
                return

            key = self.key_of(tree_item, is_any)
            if key is not None and key not in keys:
                keys.append(key)

        for tree_item in tree_items:
            add(tree_item)

        return keys

    def missing_keys(self) -> list[str]:
        """Those without a cover kept."""

        keys = self.keys_of(self._videos())

        return [key for key in keys if not covers.is_kept(key)]

    def names_of(self, keys: list[str]) -> dict[str, str]:
        """The names searched for, by key."""

        names = {}

        for tree_item in self._videos():
            key = self.key_of(tree_item, is_any=True)
            if key in keys and key not in names:
                names[key] = Path(tree_item.data(0, self._favourite_role).path).stem

        return names

    @property
    def found_now(self) -> set[str]:
        """Those found in this round."""

        return set(self._found_now)

    @property
    def is_looking(self) -> bool:
        return bool(self._looking)

    def is_looking_for(self, tree_item) -> bool:
        """Its cover being looked for now."""

        return bool(self._looking) and (
            self.key_of(tree_item, is_any=True) in self._looking
        )

    @property
    def count_looked_for(self) -> int:
        return len(self._looked_for)

    @property
    def count_left(self) -> int:
        return len(self._looking)

    @property
    def count_found(self) -> int:
        return len(self._found_now)

    def progress_txt(self) -> str:
        """As many as are left, or how it went, once they are done; nothing
        before any were looked for."""

        if not self._looked_for:
            return ""

        done = self.count_looked_for - self.count_left

        if self.is_looking:
            return translate(
                "Favourites", "Looking for covers: {DONE} of {ALL}"
            ).format(DONE=count_txt(done), ALL=count_txt(self.count_looked_for))

        return translate("Favourites", "Covers found: {FOUND} of {ALL}").format(
            FOUND=count_txt(self.count_found), ALL=count_txt(done)
        )

    def look_for(self, keys: list[str]) -> None:
        """Looked for anew, even those kept (the one kept still had, should
        none be found); those already being looked for left to come."""

        keys = [key for key in keys if key not in self._looking]

        if not keys:
            return

        if not self._looking:
            # a new round
            self._looked_for = []
            self._found_now = set()

        names = self.names_of(keys)
        fetcher = self._connected_fetcher()

        for key in keys:
            name = names.get(key)
            if name is None:
                continue

            self._looked_for.append(key)
            self._looking.add(key)
            self._not_found.discard(key)

            if not fetcher.is_asked(key):
                self._own.add(key)

            fetcher.cover(self.rule, name, is_again=True)

        self._show_keys(set(keys))
        self.progressed.emit()

    def stop(self) -> None:
        """Those still waiting not looked for: taken back from the fetcher,
        those this window asked for."""

        if self._fetcher is None:
            return

        taken_back = set()

        for key in list(self._looking):
            if key in self._own and self._fetcher.cancel(key):
                self._looking.discard(key)
                self._looked_for.remove(key)
                self._own.discard(key)
                taken_back.add(key)

        self._show_keys(taken_back)
        self.progressed.emit()

    def close(self) -> None:
        """The window gone: those still waiting not looked for, and nothing
        more heard."""

        self.stop()

        if self._fetcher is not None:
            self._fetcher.searched.disconnect(self._on_searched)
            self._fetcher = None

        if self._frame_fetcher is not None:
            self._frame_fetcher.found.disconnect(self._on_frame)
            self._frame_fetcher = None
            self._framing = set()

    def _connected_fetcher(self):
        if self._fetcher is None:
            self._fetcher = covers.fetcher()
            self._fetcher.searched.connect(self._on_searched)

        return self._fetcher

    def _on_searched(self, key: str, is_found: bool):
        if key not in self._looking:
            return

        self._looking.discard(key)
        self._own.discard(key)

        if is_found:
            self._found_now.add(key)
        else:
            self._not_found.add(key)

        self._show_keys({key})
        self.progressed.emit()

    def _show_keys(self, keys: set[str]) -> None:
        for tree_item in self._videos():
            if (
                tree_item.data(0, ITEM_COVER_KEY) in keys
                or self.key_of(tree_item, is_any=True) in keys
            ):
                self.show(tree_item)
