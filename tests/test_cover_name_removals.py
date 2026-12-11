"""Text taken out of a file's name before its cover is searched for, as the
settings list it: .1080p, for hello.1080p.mkv to be searched for as hello;
the cover still kept under the name as it is, for those kept to stay the
files' own; the setting, and the list that edits it."""

import threading
from types import SimpleNamespace

import pytest
from PyQt6.QtCore import QSettings
from PyQt6.QtWidgets import QApplication

from gridplayer.models.cover_sources import CoverNameRemovals, CoverSource
from gridplayer.settings import _Settings
from gridplayer.utils import covers
from gridplayer.utils.covers import (
    CoverFetcher,
    CoverRule,
    cover_key,
    find_cover,
    rule_from_settings,
    search_name,
)
from gridplayer.widgets.cover_name_removals_list import CoverNameRemovalsList
from tests.test_covers import _Client, _png

SOURCE = CoverSource(search_url="https://covers.example/?q=", selector="img")


def _rule(*removals):
    return CoverRule(pattern="videos", sources=(SOURCE,), removals=removals)


class TestTheName:
    def test_the_text_taken_out(self):
        assert search_name("hello.1080p", [".1080p"]) == "hello"

    def test_whatever_the_case(self):
        assert search_name("hello.1080P", [".1080p"]) == "hello"
        assert search_name("Hello [X265]", ["[x265]"]) == "Hello"

    def test_wherever_it_is(self):
        assert search_name("a.1080p.b.1080p", [".1080p"]) == "a.b"

    def test_several(self):
        assert (
            search_name("Emma 5th.1080p [x265] WEB-DL", [".1080p", "[x265]", "WEB-DL"])
            == "Emma 5th"
        )

    def test_as_written_not_a_pattern(self):
        assert search_name("a.b axb", [".", "x"]) == "ab ab"
        assert search_name("emma (2024)", ["(2024)"]) == "emma"

    def test_the_longest_first(self):
        # .1080p whole, though 1080p would leave its dot
        assert search_name("a 1080p.1080p.b", ["1080p", ".1080p"]) == "a .b"

    def test_doubled_spaces_made_one(self):
        assert search_name("Emma  1080p   5th", ["1080p"]) == "Emma 5th"

    def test_what_is_left_at_the_ends_taken_off(self):
        assert search_name("1080p - hello -", ["1080p"]) == "hello"
        assert search_name("hello_-_x265", ["x265"]) == "hello"

    def test_the_name_as_it_is_where_nothing_would_be_left(self):
        assert search_name("1080p", ["1080p"]) == "1080p"
        assert search_name(".1080p.", [".1080p"]) == ".1080p."

    def test_the_name_as_it_is_with_none_in_it(self):
        assert search_name(" hello. ", []) == " hello. "
        assert search_name(" hello. ", ["1080p"]) == " hello. "

    def test_empty_ones_passed_over(self):
        assert search_name("hello", ["", "  "]) == "hello"


@pytest.fixture
def site(monkeypatch, tmp_path):
    monkeypatch.setattr(covers, "covers_dir", lambda: tmp_path / "covers")
    return _Client(
        {
            "https://covers.example/?q=hello": b'<img src="/hello.png">',
            "https://covers.example/hello.png": _png(),
        }
    )


class TestTheSearch:
    def test_searched_for_without_it(self, site):
        assert find_cover(_rule(".1080p"), "hello.1080p", site) == _png()
        assert site.asked[0] == "https://covers.example/?q=hello"

    def test_kept_under_the_name_as_it_is(self, site, tmp_path):
        find_cover(_rule(".1080p"), "hello.1080p", site)

        assert cover_key(_rule(".1080p"), "hello.1080p") == cover_key(
            _rule(), "hello.1080p"
        )
        assert covers.is_kept(cover_key(_rule(), "hello.1080p"))
        assert not covers.is_kept(cover_key(_rule(), "hello"))

    def test_one_kept_still_had_when_the_list_changes(self, site):
        find_cover(_rule(".1080p"), "hello.1080p", site)
        site.asked.clear()

        assert find_cover(_rule(), "hello.1080p", site) == _png()
        assert find_cover(_rule(".1080p", "hello"), "hello.1080p", site) == _png()
        assert site.asked == []

    def test_through_the_fetcher(self, site, monkeypatch):
        """As the cell and Manage Favourites' Find Cover ask for it: by the
        file's name as it is."""

        monkeypatch.setattr(covers.CoverClient, "from_settings", lambda: site)
        fetcher = CoverFetcher()
        found = []
        fetcher.found.connect(lambda key, image: found.append(key))

        try:
            key = fetcher.cover(_rule(".1080p"), "hello.1080p")

            for _ in range(500):
                QApplication.processEvents()
                if found:
                    break
                threading.Event().wait(0.01)
        finally:
            fetcher.stop()

        assert found == [key]
        assert key == cover_key(_rule(), "hello.1080p")
        assert site.asked[0] == "https://covers.example/?q=hello"


class TestTheSetting:
    def _store(self, tmp_path):
        store = _Settings.__new__(_Settings)
        store.settings = QSettings(
            str(tmp_path / "settings.ini"), QSettings.Format.IniFormat
        )
        return store

    def test_none_out_of_the_box(self, tmp_path):
        assert list(self._store(tmp_path).get("covers/name_removals")) == []

    def test_kept_as_saved(self, tmp_path):
        store = self._store(tmp_path)
        store.set("covers/name_removals", CoverNameRemovals([".1080p", "[x265]"]))

        assert list(store.get("covers/name_removals")) == [".1080p", "[x265]"]

    def test_in_the_rule(self, monkeypatch):
        values = {
            "covers/path_pattern": "videos",
            "covers/sources": [SOURCE],
            "covers/name_removals": CoverNameRemovals([".1080p"]),
        }
        monkeypatch.setattr(
            "gridplayer.settings.Settings", lambda: SimpleNamespace(get=values.get)
        )

        assert rule_from_settings().removals == (".1080p",)


class TestTheList:
    @pytest.fixture
    def entries(self):
        widget = CoverNameRemovalsList()
        widget.set_rows(CoverNameRemovals([".1080p", "[x265]"]))
        return widget

    def test_shown_as_set(self, entries):
        assert list(entries.rows_data()) == [".1080p", "[x265]"]

    def test_one_added_to_fill_in(self, entries):
        changed = []
        entries.changed.connect(lambda: changed.append(True))

        entries.add_button.click()
        entries.table.item(2, 0).setText(" WEB-DL ")

        assert list(entries.rows_data()) == [".1080p", "[x265]", "WEB-DL"]
        assert changed

    def test_an_empty_one_gone_to_not_added_again(self, entries):
        entries.add_button.click()
        entries.add_button.click()

        assert entries.table.rowCount() == 3
        # and not saved
        assert len(entries.rows_data()) == 2

    def test_edited(self, entries):
        assert not entries.edit_button.isEnabled()

        entries.table.selectRow(1)
        assert entries.edit_button.isEnabled()
        entries.edit_button.click()

        assert entries.table.state() == entries.table.State.EditingState
        assert entries.table.currentRow() == 1

    def test_removed(self, entries):
        entries.table.selectRow(0)

        entries.remove_button.click()

        assert list(entries.rows_data()) == ["[x265]"]
