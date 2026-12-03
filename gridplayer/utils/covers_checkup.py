"""The cover search tried step by step from the Settings, for a name typed
in, as the Covers page has it on screen: on each site in turn, the search
page fetched, the cover picked out on it, the picture fetched; which step
gives way, and why. Every site is tried, for each to be seen working or
not, though a search stops at the first that has a cover. Nothing is
kept."""

from gridplayer.utils.checkup import Check, CheckResult, CheckStatus, Checkup
from gridplayer.utils.covers import (
    MAX_COVER_BYTES,
    CoverClient,
    CoverRule,
    CoverSource,
    elements_picked,
    json_link_in,
    json_of,
    json_paths,
    json_value_at,
    link_of,
    search_name,
    search_url_for,
)
from gridplayer.utils.qt import translate


class CoverCheckup(Checkup):
    def __init__(self, rule: CoverRule, name: str, client: CoverClient | None = None):
        self._rule = rule
        self._name = name.strip()
        self._client = client if client is not None else CoverClient()

        self._sites = [
            _SiteSteps(source, self._name, self._client)
            for source in rule.usable_sources
        ]

    @property
    def title(self) -> str:
        return translate("Covers Checkup", "Cover search test")

    @property
    def intro(self) -> str:
        return translate(
            "Covers Checkup",
            "The cover of a video named “{NAME}” searched for as these"
            " settings say, on each site. Nothing found is kept.",
        ).format(NAME=self._name)

    @property
    def checks(self) -> tuple[Check, ...]:
        checks = [Check(translate("Covers Checkup", "Settings"), self.check_settings)]

        is_numbered = len(self._sites) > 1

        for number, site in enumerate(self._sites, start=1):
            for title, step in site.steps():
                if is_numbered:
                    title = translate("Covers Checkup", "Site {NUMBER}: {STEP}").format(
                        NUMBER=number, STEP=title
                    )
                checks.append(Check(title, step))

        return tuple(checks)

    def check_settings(self) -> CheckResult:
        missing = []

        if not self._sites:
            missing.append(
                translate("Covers Checkup", "a site's search address and CSS selector")
            )
        if not self._name:
            missing.append(translate("Covers Checkup", "video name"))

        if missing:
            for site in self._sites:
                site.page_url = ""

            return CheckResult(
                CheckStatus.FAILED,
                translate("Covers Checkup", "Missing: {WHAT}").format(
                    WHAT=", ".join(missing)
                ),
            )

        # with what the settings take out of it, as the search has it
        searched = search_name(self._name, self._rule.removals)

        for site in self._sites:
            site.page_url = search_url_for(site.source.search_url, searched)

        return CheckResult(
            CheckStatus.PASSED,
            "\n".join(site.page_url for site in self._sites),
        )


class _SiteSteps:
    """One site's steps: its page, the cover on it, the picture."""

    def __init__(self, source: CoverSource, name: str, client: CoverClient):
        self.source = source
        self._name = name
        self._client = client

        self.page_url = ""
        self._page: bytes | None = None
        self._link: str | None = None

    def steps(self):
        return (
            (translate("Covers Checkup", "Search page"), self.check_page),
            (translate("Covers Checkup", "Cover on the page"), self.check_link),
            (translate("Covers Checkup", "Cover picture"), self.check_picture),
        )

    @property
    def _page_url(self) -> str:
        return self.page_url

    def check_page(self) -> CheckResult:
        if not self._page_url:
            return self._skipped()

        page = self._client.page(self._page_url)

        if page.is_blocked:
            return self._blocked(page)

        if page.error:
            return CheckResult(
                CheckStatus.FAILED,
                translate("Covers Checkup", "Couldn't fetch the page: {ERROR}").format(
                    ERROR=page.error
                ),
                translate(
                    "Covers Checkup",
                    "Check the address, and the network settings, which the"
                    " search goes through.",
                ),
            )

        if page.status >= 400:
            return CheckResult(
                CheckStatus.FAILED,
                translate("Covers Checkup", "The site answered {STATUS}").format(
                    STATUS=page.status
                ),
            )

        self._page = page.data
        size = max(1, len(page.data) // 1024)

        if page.is_solved:
            return CheckResult(
                CheckStatus.PASSED,
                translate(
                    "Covers Checkup",
                    "Blocked by Cloudflare's bot check, got past it with"
                    " FlareSolverr ({SIZE} KB)",
                ).format(SIZE=size),
            )

        return CheckResult(
            CheckStatus.PASSED,
            translate("Covers Checkup", "Got the page ({SIZE} KB)").format(SIZE=size),
        )

    def _blocked(self, page) -> CheckResult:
        if not self._client.has_flaresolverr:
            return CheckResult(
                CheckStatus.FAILED,
                translate("Covers Checkup", "Blocked by Cloudflare's bot check"),
                translate(
                    "Covers Checkup",
                    "Run FlareSolverr, and set its address (and program, for"
                    " GridPlayer to start it) in the Covers settings.",
                ),
            )

        if page.error:
            return CheckResult(
                CheckStatus.FAILED,
                translate(
                    "Covers Checkup", "Blocked by Cloudflare's bot check; {ERROR}"
                ).format(ERROR=page.error),
                translate(
                    "Covers Checkup",
                    "Check that FlareSolverr is running at the address set, or"
                    " that the program set is FlareSolverr's.",
                ),
            )

        return CheckResult(
            CheckStatus.FAILED,
            translate(
                "Covers Checkup",
                "Blocked by Cloudflare's bot check, FlareSolverr too",
            ),
        )

    def check_link(self) -> CheckResult:
        if self._page is None:
            return self._skipped()

        data = json_of(self._page)

        if data is not None:
            return self._check_json_link(data)

        from cssselect import SelectorError

        try:
            picked = elements_picked(self._page, self.source.selector)
        except SelectorError as e:
            return CheckResult(
                CheckStatus.FAILED,
                translate(
                    "Covers Checkup", "The CSS selector isn't valid: {ERROR}"
                ).format(ERROR=e),
            )

        if not picked:
            return CheckResult(
                CheckStatus.FAILED,
                translate(
                    "Covers Checkup", "Nothing on the page matches {SELECTOR}"
                ).format(SELECTOR=self.source.selector.strip()),
                translate(
                    "Covers Checkup",
                    "Sites often build their results with scripts, which are"
                    " not run here: look for the picture in the page's source"
                    " (View Page Source in a browser), not in the inspector.",
                ),
            )

        for element in picked:
            self._link = link_of(element, self._page_url)
            if self._link is not None:
                break

        if self._link is None:
            return CheckResult(
                CheckStatus.FAILED,
                translate(
                    "Covers Checkup",
                    "{COUNT} matched, but none has a src, data-src, srcset,"
                    " href or content",
                ).format(COUNT=len(picked)),
            )

        return CheckResult(CheckStatus.PASSED, self._link)

    def _check_json_link(self, data) -> CheckResult:
        """A site that answered in JSON: the selector read as the paths to
        the field that holds the link."""

        paths = json_paths(self.source.selector)
        self._link = json_link_in(data, self.source.selector, self._page_url)

        if self._link is not None:
            return CheckResult(CheckStatus.PASSED, self._link)

        found = [path for path in paths if json_value_at(data, path) is not None]
        fields = ", ".join(sorted(data)) if isinstance(data, dict) else ""

        if found:
            summary = translate(
                "Covers Checkup", "The site answered in JSON; {PATHS} holds no link"
            ).format(PATHS=", ".join(found))
        else:
            summary = translate(
                "Covers Checkup", "The site answered in JSON, with no {PATHS}"
            ).format(PATHS=" or ".join(paths) or "?")

        hint = translate(
            "Covers Checkup",
            "For a site that answers in JSON, put the path to the field that"
            " holds the cover's link in place of a CSS selector, its fields"
            " joined by dots, a number for a place in a list, and commas"
            " between paths to try in turn: images.jacket_image.large2,"
            " images.jacket_image.large",
        )

        if fields:
            hint += "\n" + translate(
                "Covers Checkup", "The fields at its top: {FIELDS}"
            ).format(FIELDS=fields)

        return CheckResult(CheckStatus.FAILED, summary, hint)

    def check_picture(self) -> CheckResult:
        if self._link is None:
            return self._skipped()

        from PyQt5.QtGui import QImage

        picture = self._client.get(self._link, MAX_COVER_BYTES)

        if not picture.is_ok:
            return CheckResult(
                CheckStatus.FAILED,
                translate("Covers Checkup", "Couldn't fetch it: {ERROR}").format(
                    ERROR=picture.why
                ),
            )

        image = QImage.fromData(picture.data)

        if image.isNull():
            return CheckResult(
                CheckStatus.FAILED,
                translate("Covers Checkup", "What it links to isn't a picture"),
                translate(
                    "Covers Checkup",
                    "The selector may pick a link to a page rather than to the"
                    " picture: pick the <img> itself.",
                ),
            )

        return CheckResult(
            CheckStatus.PASSED,
            translate(
                "Covers Checkup", "Found a {WIDTH} x {HEIGHT} picture ({SIZE} KB)"
            ).format(
                WIDTH=image.width(),
                HEIGHT=image.height(),
                SIZE=max(1, len(picture.data) // 1024),
            ),
            picture=picture.data,
        )

    @staticmethod
    def _skipped() -> CheckResult:
        return CheckResult(
            CheckStatus.SKIPPED,
            translate("Covers Checkup", "Not tried: a step before it failed"),
        )
