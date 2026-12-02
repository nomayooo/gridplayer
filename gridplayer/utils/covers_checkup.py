"""The cover search tried step by step from the Settings, for a name typed
in, as the Covers section has it on screen: the search page fetched, the
cover picked out on it, the picture fetched; which step gives way, and
why. Nothing is kept."""

from gridplayer.utils.checkup import Check, CheckResult, CheckStatus, Checkup
from gridplayer.utils.covers import (
    MAX_COVER_BYTES,
    CoverClient,
    CoverRule,
    elements_picked,
    link_of,
    search_url_for,
)
from gridplayer.utils.qt import translate


class CoverCheckup(Checkup):
    def __init__(self, rule: CoverRule, name: str, client: CoverClient | None = None):
        self._rule = rule
        self._name = name.strip()
        self._client = client if client is not None else CoverClient()

        self._page_url = ""
        self._page: bytes | None = None
        self._link: str | None = None

    @property
    def title(self) -> str:
        return translate("Covers Checkup", "Cover search test")

    @property
    def intro(self) -> str:
        return translate(
            "Covers Checkup",
            "The cover of a video named “{NAME}” searched for as these"
            " settings say. Nothing found is kept.",
        ).format(NAME=self._name)

    @property
    def checks(self) -> tuple[Check, ...]:
        return (
            Check(translate("Covers Checkup", "Settings"), self.check_settings),
            Check(translate("Covers Checkup", "Search page"), self.check_page),
            Check(translate("Covers Checkup", "Cover on the page"), self.check_link),
            Check(translate("Covers Checkup", "Cover picture"), self.check_picture),
        )

    def check_settings(self) -> CheckResult:
        missing = [
            label
            for label, value in (
                (translate("Covers Checkup", "search address"), self._rule.search_url),
                (translate("Covers Checkup", "CSS selector"), self._rule.selector),
                (translate("Covers Checkup", "video name"), self._name),
            )
            if not value.strip()
        ]

        if missing:
            return CheckResult(
                CheckStatus.FAILED,
                translate("Covers Checkup", "Missing: {WHAT}").format(
                    WHAT=", ".join(missing)
                ),
            )

        self._page_url = search_url_for(self._rule.search_url, self._name)

        return CheckResult(CheckStatus.PASSED, self._page_url)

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

        from cssselect import SelectorError

        try:
            picked = elements_picked(self._page, self._rule.selector)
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
                ).format(SELECTOR=self._rule.selector.strip()),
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
        )

    @staticmethod
    def _skipped() -> CheckResult:
        return CheckResult(
            CheckStatus.SKIPPED,
            translate("Covers Checkup", "Not tried: a step before it failed"),
        )
