"""Set Cover from URL: the link a video's cover is set from asked for, a
link copied before already in it."""

from PyQt6.QtWidgets import QApplication, QInputDialog, QLineEdit

from gridplayer.utils.qt import translate


def ask_cover_url(parent, name: str) -> str | None:
    """The link given, None if none is."""

    copied = QApplication.clipboard().text().strip()
    is_link = ("://" in copied or copied.startswith("/")) and "\n" not in copied

    url, is_ok = QInputDialog.getText(
        parent,
        translate("Covers", "Set Cover from URL"),
        translate("Covers", "Link to the cover of {NAME}:").format(NAME=name),
        QLineEdit.EchoMode.Normal,
        copied if is_link else "",
    )

    url = url.strip()

    return url if is_ok and url else None
