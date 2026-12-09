"""Set Cover from URL: a video opened paused from Manage Favourites, with no
cover, has its cover set from a link to a picture served over HTTP, shown
over it at once and kept; and from a page with a picture of its own to
share, in place of the one before."""

SETTINGS = {
    "covers/path_pattern": "",
    "covers/random_frame": False,
}


def scenario(d):
    import os
    from pathlib import Path

    from PyQt6.QtGui import QColor, QImage

    from gridplayer.models.favourites import FavouriteVideo
    from gridplayer.utils import covers

    site = Path(os.environ["GP_USER_DATA_DIR"]).parent / "site"
    site.mkdir(parents=True, exist_ok=True)
    for name, colour in (("red", "red"), ("blue", "blue")):
        picture = QImage(64, 36, QImage.Format.Format_RGB32)
        picture.fill(QColor(colour))
        picture.save(str(site / f"{name}.png"))
    (site / "film.html").write_text(
        '<html><head><meta property="og:image" content="/blue.png"></head></html>'
    )
    base = d.serve(site)

    def centre(cell):
        image = cell.grab().toImage()
        return image.pixelColor(image.width() // 2, image.height() // 2)

    clip = d.media.clips[0]
    favourites = d.player._managers_inst["favourites"]
    favourites.open_favourites(
        [FavouriteVideo(name="A", path=clip)], [], is_paused=True
    )
    a = d.wait_for_cell("a.mp4")
    d.wait_until(lambda: a.is_playable, "loaded")
    d.check("no cover", not a.cover.is_shown)

    a.cover.set_from_url(f"{base}/red.png")
    d.wait_until(lambda: a.cover.is_shown, "the cover shown", timeout=15)
    d.wait_until(lambda: centre(a).red() > 200 and centre(a).blue() < 60, "red")
    d.shot("cover from a picture's link", a)

    key = covers.cover_key(covers.rule_from_settings(), "a")
    d.check("kept", covers.is_kept(key))

    a.cover.set_from_url(f"{base}/film.html")
    d.wait_until(
        lambda: centre(a).blue() > 200 and centre(a).red() < 60,
        "the page's picture in its place",
        timeout=15,
    )
    d.check("not said to have failed", a.overlay.cover_note is None)

    a.cover.set_from_url(f"{base}/gone.png")
    d.wait_until(
        lambda: (a.overlay.cover_note or "").startswith("Cover not set"),
        "said not set",
        timeout=15,
    )
    d.check("the one before kept", centre(a).blue() > 200, centre(a).name())
