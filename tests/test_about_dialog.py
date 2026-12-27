import pytest
from PyQt6.QtCore import QEvent
from PyQt6.QtWidgets import QApplication

from gridplayer.dialogs.about import AboutDialog
from gridplayer.version import (
    __app_bugtracker_url__,
    __app_license_url__,
    __app_url__,
    __display_name__,
    __version__,
)


@pytest.fixture
def dialog():
    dialog = AboutDialog(None)

    yield dialog

    dialog.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def test_it_shows_the_app(dialog):
    assert dialog.windowTitle() == "About"
    assert dialog.name.text() == __display_name__
    assert __version__ in dialog.version.text()
    assert not dialog.logo.pixmap().isNull()


def test_it_links_to_the_project(dialog):
    for url in (__app_url__, __app_bugtracker_url__, __app_license_url__):
        assert url in dialog.info.text()


def test_it_lists_what_it_was_built_with(dialog):
    attributions = dialog.attributions_box.toPlainText()

    for title in ("Python", "Qt", "VLC", "streamlink", "yt-dlp", "SponsorBlock"):
        assert title in attributions


def test_a_release_says_nothing_of_where_it_was_built(dialog):
    dialog._show_build_from("", "", "")

    assert dialog.build_from.isHidden()


def test_a_dev_build_links_its_pull_request(dialog):
    dialog._show_build_from("nomayooo/gridplayer", "claude/some-fix", "90")

    text = dialog.build_from.text()
    assert not dialog.build_from.isHidden()
    assert '<a href="https://github.com/nomayooo/gridplayer/pull/90">#90</a>' in text
    assert "claude/some-fix" in text


def test_a_dev_build_with_no_pull_request_names_its_branch(dialog):
    dialog._show_build_from("nomayooo/gridplayer", "master", "")

    text = dialog.build_from.text()
    assert "master" in text
    assert "pull" not in text
