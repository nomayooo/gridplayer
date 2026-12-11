"""Several sites for covers, tried in turn, the next when one has none:
the setting, moved over from the one site there was; the search; the
checkup, site by site; the table that edits them; and covers kept before,
kept still."""

import hashlib

import pytest
from PyQt6.QtCore import QSettings

from gridplayer.models.cover_sources import CoverSource, CoverSources
from gridplayer.settings import _Settings
from gridplayer.utils import covers
from gridplayer.utils.covers import CoverRule, cover_key, find_cover
from gridplayer.widgets.cover_sources_list import CoverSourcesList
from tests.test_covers import _Client, _png

BROKEN = CoverSource(search_url="https://down.example/?q=", selector="img")
EMPTY = CoverSource(search_url="https://empty.example/?q=", selector="img.none")
GOOD = CoverSource(search_url="https://covers.example/?q=", selector="div.r img")


def _rule(*sources):
    return CoverRule(pattern="birthday", sources=sources)


@pytest.fixture
def site(monkeypatch, tmp_path):
    monkeypatch.setattr(covers, "covers_dir", lambda: tmp_path / "covers")
    return _Client(
        {
            "https://empty.example/?q=emma": b"<p>no results</p>",
            "https://covers.example/?q=emma": (
                b'<div class="r"><img src="/emma.png"></div>'
            ),
            "https://covers.example/emma.png": _png(),
        }
    )


class TestTheSources:
    def test_only_those_filled_in(self):
        half = CoverSource(search_url="https://x.example/?q=")

        assert CoverSources([half, GOOD]).usable == (GOOD,)

    def test_a_rule_is_set_with_one_usable(self):
        assert _rule(GOOD).is_set
        assert not _rule(CoverSource(selector="img")).is_set
        assert not CoverRule(pattern="", sources=(GOOD,)).is_set


class TestTheSearch:
    def test_the_next_site_where_one_is_down(self, site):
        assert find_cover(_rule(BROKEN, GOOD), "emma", site) == _png()
        assert site.asked[0] == "https://down.example/?q=emma"

    def test_the_next_site_where_one_has_none(self, site):
        assert find_cover(_rule(EMPTY, GOOD), "emma", site) == _png()

    def test_not_the_next_once_one_has_it(self, site):
        find_cover(_rule(GOOD, EMPTY), "emma", site)

        assert "https://empty.example/?q=emma" not in site.asked

    def test_none_where_none_has_it(self, site):
        assert find_cover(_rule(BROKEN, EMPTY), "emma", site) is None

    def test_one_half_filled_in_passed_over(self, site):
        half = CoverSource(search_url="https://empty.example/?q=")

        find_cover(_rule(half, GOOD), "emma", site)

        assert site.asked[0] == "https://covers.example/?q=emma"

    def test_kept_whichever_site_it_came_from(self, site):
        find_cover(_rule(BROKEN, GOOD), "emma", site)
        site.asked.clear()

        # the sites changed: the cover kept is the file's still
        assert find_cover(_rule(EMPTY), "emma", site) == _png()
        assert site.asked == []


class TestCoversKeptBefore:
    """Kept under the one site's address and selector, as they were."""

    def _old_key(self, source, name):
        said = f"{source.search_url}\n{source.selector}\n{name}"
        return hashlib.sha1(said.encode()).hexdigest()

    def test_taken_as_they_are(self, site, tmp_path):
        folder = tmp_path / "covers"
        folder.mkdir()
        (folder / self._old_key(GOOD, "emma")).write_bytes(_png("blue"))

        key = cover_key(_rule(GOOD), "emma")

        assert covers.is_kept(key)
        assert find_cover(_rule(GOOD), "emma", site) == _png("blue")
        assert site.asked == []

    def test_one_kept_now_not_put_over(self, site, tmp_path):
        folder = tmp_path / "covers"
        folder.mkdir()
        (folder / self._old_key(GOOD, "zoe")).write_bytes(_png("blue"))
        key = hashlib.sha1(b"cover\nzoe").hexdigest()
        (folder / key).write_bytes(_png("green"))

        assert cover_key(_rule(GOOD), "zoe") == key
        assert (folder / key).read_bytes() == _png("green")


class TestTheCheckup:
    def _checks(self, *sources):
        from gridplayer.utils.covers_checkup import CoverCheckup

        return CoverCheckup(_rule(*sources), "emma").checks

    def test_each_site_s_steps_numbered(self):
        titles = [check.title for check in self._checks(BROKEN, GOOD)]

        assert titles == [
            "Settings",
            "Site 1: Search page",
            "Site 1: Cover on the page",
            "Site 1: Cover picture",
            "Site 2: Search page",
            "Site 2: Cover on the page",
            "Site 2: Cover picture",
        ]

    def test_not_numbered_with_one(self):
        titles = [check.title for check in self._checks(GOOD)]

        assert titles == [
            "Settings",
            "Search page",
            "Cover on the page",
            "Cover picture",
        ]

    def test_each_site_tried(self, site):
        from gridplayer.utils.covers_checkup import CoverCheckup

        checkup = CoverCheckup(_rule(EMPTY, GOOD), "emma", site)
        results = [check.run() for check in checkup.checks]

        assert [r.status.value for r in results] == [
            "passed",
            "passed",
            "failed",
            "skipped",
            "passed",
            "passed",
            "passed",
        ]


class TestTheSetting:
    def _store(self, tmp_path, **values):
        path = tmp_path / "settings.ini"
        raw = QSettings(str(path), QSettings.Format.IniFormat)
        for key, value in values.items():
            raw.setValue(key.replace("__", "/"), value)
        raw.sync()

        store = _Settings.__new__(_Settings)
        store.settings = QSettings(str(path), QSettings.Format.IniFormat)
        store._migrate_legacy_keys()
        return store

    def test_none_out_of_the_box(self, tmp_path):
        assert list(self._store(tmp_path).get("covers/sources")) == []

    def test_the_one_site_before_moved_over(self, tmp_path):
        store = self._store(
            tmp_path,
            covers__search_url="https://covers.example/?q=",
            covers__image_selector="div.r img",
        )

        assert list(store.get("covers/sources")) == [GOOD]
        assert not store.settings.contains("covers/search_url")
        assert not store.settings.contains("covers/image_selector")

    def test_kept_as_saved(self, tmp_path):
        store = self._store(tmp_path)
        store.set("covers/sources", CoverSources([BROKEN, GOOD]))

        assert list(store.get("covers/sources")) == [BROKEN, GOOD]


class TestTheTable:
    @pytest.fixture
    def table(self):
        widget = CoverSourcesList()
        widget.set_rows(CoverSources([BROKEN, GOOD]))
        return widget

    def test_shown_as_set(self, table):
        assert list(table.rows_data()) == [BROKEN, GOOD]

    def test_a_row_added_to_fill_in(self, table):
        changed = []
        table.changed.connect(lambda: changed.append(True))

        table.add_button.click()
        table.table.item(2, 0).setText("https://third.example/?q=")
        table.table.item(2, 1).setText("img")

        assert list(table.rows_data())[2] == CoverSource(
            search_url="https://third.example/?q=", selector="img"
        )
        assert changed

    def test_an_empty_row_gone_to_not_added_again(self, table):
        table.add_button.click()
        table.add_button.click()

        assert table.table.rowCount() == 3
        # and not saved
        assert len(table.rows_data()) == 2

    def test_moved_up_to_be_tried_first(self, table):
        table.table.selectRow(1)

        table.up_button.click()

        assert list(table.rows_data()) == [GOOD, BROKEN]

    def test_removed(self, table):
        table.table.selectRow(0)

        table.remove_button.click()

        assert list(table.rows_data()) == [GOOD]


R18 = CoverSource(
    search_url="https://r18.dev/videos/vod/movies/detail/-/dvd_id={name}/json",
    selector="images.jacket_image.large2, images.jacket_image.large",
)

# as r18.dev answers, cut down
R18_ANSWER = (
    b'{"content_id":"1dandy00800","dvd_id":null,"images":{"jacket_image":'
    b'{"large":" ","large2":"https://pics.example/1dandy00800pl.jpg"}},'
    b'"actresses":[],"gallery":[{"large":"/g/1.jpg"}]}'
)


class TestJson:
    """A site that answers in JSON, its cover's link read by field."""

    @pytest.fixture
    def api(self, monkeypatch, tmp_path):
        monkeypatch.setattr(covers, "covers_dir", lambda: tmp_path / "covers")
        return _Client(
            {
                "https://r18.dev/videos/vod/movies/detail/-/dvd_id=DANDY-800/json": (
                    R18_ANSWER
                ),
                "https://pics.example/1dandy00800pl.jpg": _png(),
            }
        )

    def _link(self, selector, page=R18_ANSWER):
        return covers.cover_link_in(page, selector, "https://r18.dev/x/json")

    def test_a_field_by_its_path(self):
        assert (
            self._link("images.jacket_image.large2")
            == "https://pics.example/1dandy00800pl.jpg"
        )

    def test_a_blank_one_passed_over_for_the_next(self):
        assert (
            self._link("images.jacket_image.large, images.jacket_image.large2")
            == "https://pics.example/1dandy00800pl.jpg"
        )

    def test_a_place_in_a_list_made_whole(self):
        assert self._link("gallery.0.large") == "https://r18.dev/g/1.jpg"

    def test_none_where_the_path_leads_nowhere(self):
        assert self._link("images.cover") is None
        assert self._link("gallery.5.large") is None
        assert self._link("content_id.x") is None

    def test_an_html_page_still_by_css(self):
        page = b'<div class="r"><img src="/c.png"></div>'

        assert self._link("div.r img", page) == "https://r18.dev/c.png"

    def test_found_and_fetched(self, api):
        rule = CoverRule(pattern="x", sources=(R18,))

        assert find_cover(rule, "DANDY-800", api) == _png()

    def test_the_checkup_through(self, api):
        from gridplayer.utils.covers_checkup import CoverCheckup

        checkup = CoverCheckup(CoverRule("x", (R18,)), "DANDY-800", api)
        results = [check.run() for check in checkup.checks]

        assert [r.status.value for r in results] == ["passed"] * 4
        assert results[2].summary == "https://pics.example/1dandy00800pl.jpg"

    def test_the_checkup_says_which_fields_there_are(self, api):
        from gridplayer.utils.covers_checkup import CoverCheckup

        wrong = CoverSource(search_url=R18.search_url, selector="jacket_full_url")
        checkup = CoverCheckup(CoverRule("x", (wrong,)), "DANDY-800", api)
        link = [check.run() for check in checkup.checks][2]

        assert link.status.value == "failed"
        assert "JSON" in link.summary
        assert "jacket_full_url" in link.summary
        assert "content_id" in link.hint
