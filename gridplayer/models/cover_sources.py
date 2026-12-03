"""Where covers are looked for: sites, each a search address and the CSS
selector that picks the cover on the page it gives, tried in turn, the
next one when one gives none (see utils.covers)."""

from pydantic import BaseModel, RootModel


class CoverSource(BaseModel):
    search_url: str = ""
    selector: str = ""

    @property
    def is_set(self) -> bool:
        return bool(self.search_url.strip() and self.selector.strip())


class CoverSources(RootModel[list[CoverSource]]):
    root: list[CoverSource]

    def __iter__(self):
        return iter(self.root)

    def __len__(self):
        return len(self.root)

    def __getitem__(self, index):
        return self.root[index]

    @property
    def usable(self) -> tuple[CoverSource, ...]:
        """Those filled in, in their order."""

        return tuple(source for source in self.root if source.is_set)


class CoverNameRemovals(RootModel[list[str]]):
    """Text taken out of a video's file name before it is searched for, as
    a .1080p or a [x265] would only get in the way of the search."""

    root: list[str]

    def __iter__(self):
        return iter(self.root)

    def __len__(self):
        return len(self.root)

    def __getitem__(self, index):
        return self.root[index]
