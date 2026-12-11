"""Covers: a video in a folder matching the pattern set, opened paused from
Manage Favourites or a playlist, shows the cover found for its name on the
search sites set until it is first played, and small in a corner when
paused after, gone again while it plays; the
cover kept, not fetched again. The first site set has none: the second,
tried after it, has. Said to be looked for meanwhile, and said
not to be found when it is not, with the mouse elsewhere too."""

SETTINGS = {
    "covers/path_pattern": "folder",
    # one with no cover found is said to have none (frame_covers takes one)
    "covers/random_frame": False,
}


def scenario(d):
    import os
    from pathlib import Path

    from PyQt6.QtGui import QColor, QImage

    from gridplayer.models.cover_sources import CoverSource, CoverSources
    from gridplayer.models.favourites import FavouriteVideo
    from gridplayer.settings import Settings
    from gridplayer.utils import covers

    # the search site: a page for "a", pointing at a red picture
    site = Path(os.environ["GP_USER_DATA_DIR"]).parent / "site"
    (site / "search").mkdir(parents=True, exist_ok=True)
    (site / "search" / "a.html").write_text(
        '<html><body><div class="result"><img src="/pics/a.png"></div></body></html>'
    )
    (site / "pics").mkdir(exist_ok=True)
    red = QImage(64, 36, QImage.Format.Format_RGB32)
    red.fill(QColor("red"))
    red.save(str(site / "pics" / "a.png"))
    base = d.serve(site)
    Settings().set(
        "covers/sources",
        CoverSources(
            [
                CoverSource(
                    search_url=f"{base}/nothing/{{name}}.html",
                    selector="div.result img",
                ),
                CoverSource(
                    search_url=f"{base}/search/{{name}}.html",
                    selector="div.result img",
                ),
            ]
        ),
    )

    clip = d.media.clips[0]

    def centre_colour(cell):
        image = cell.grab().toImage()
        return image.pixelColor(image.width() // 2, image.height() // 2)

    def is_red(cell):
        colour = centre_colour(cell)
        return colour.red() > 200 and colour.green() < 60 and colour.blue() < 60

    # a site that takes a moment to answer
    import time

    look_for_cover = covers.look_for_cover

    def slow_look_for_cover(*args, **kwargs):
        time.sleep(1.5)
        return look_for_cover(*args, **kwargs)

    covers.look_for_cover = slow_look_for_cover

    # as Open in Manage Favourites opens it
    favourites = d.player._managers_inst["favourites"]
    favourites.open_favourites(
        [FavouriteVideo(name="A", path=clip)], [], is_paused=True
    )
    a = d.wait_for_cell("a.mp4")
    a.overlay.hide()  # the mouse elsewhere
    d.wait_until(
        lambda: a.overlay.cover_note == "Looking for cover...", "said to be looking"
    )
    d.check("said with the mouse elsewhere", a.overlay.isVisible())
    d.shot("looking for cover", a)
    d.wait_until(lambda: a.is_playable, "loaded")
    d.wait_until(lambda: a.cover.is_shown, "cover shown", timeout=15)
    d.check("no longer said", a.overlay.cover_note is None, a.overlay.cover_note)
    covers.look_for_cover = look_for_cover
    d.wait_until(lambda: is_red(a), "the cover on screen")
    d.shot("cover", a)
    d.check("paused", a.video_params.is_paused)

    # mouse away: the overlay's controls go, the cover stays
    a.overlay.hide()
    d.pump()
    d.check("stays with the controls hidden", a.cover.is_shown and is_red(a))

    d.act(a, "Play / Pause")
    d.wait_until(lambda: not a.video_params.is_paused, "playing")
    d.wait_until(lambda: not a.cover.is_shown, "cover gone once played")
    d.pump()
    d.check("the video on screen", not is_red(a), centre_colour(a).name())

    d.act(a, "Play / Pause")
    d.wait_until(lambda: a.video_params.is_paused, "paused again")
    d.pump()
    d.check("not back over the whole video when paused", not a.cover.is_shown)

    # but small in the top right corner, with the mouse elsewhere too
    d.wait_until(lambda: a.cover.is_thumbnail_shown, "small while paused")
    a.overlay.hide()
    d.pump()
    thumbnail = a.overlay.cover_thumbnail_rect()
    d.check("in the top right", thumbnail.right() > a.width() * 0.8, str(thumbnail))
    picture = a.grab().toImage()
    d.check(
        "on screen there",
        picture.pixelColor(thumbnail.center()).name() == "#ff0000",
        picture.pixelColor(thumbnail.center()).name(),
    )
    d.check("the video in the middle", not is_red(a), centre_colour(a).name())
    d.shot("small cover while paused", a)

    d.act(a, "Play / Pause")
    d.wait_until(lambda: not a.cover.is_thumbnail_shown, "gone while playing")
    d.act(a, "Play / Pause")
    d.wait_until(lambda: a.video_params.is_paused, "paused once more")

    kept = covers.covers_dir() / covers.cover_key(covers.rule_from_settings(), "a")
    d.check("the cover kept", kept.is_file())

    # a playlist: opened paused, its cover shown, from what was kept
    playlists = d.player._managers_inst["playlist"]
    path = Path(os.environ["GP_USER_DATA_DIR"]).parent / "list.gpls"
    playlists._write_playlist(playlists._make_playlist(), path)
    (site / "pics" / "a.png").unlink()
    d.ctx.commands.force_close_playlist()
    d.wait_until(lambda: not d.cells, "closed")

    d.ctx.commands.load_playlist_file(path)
    b = d.wait_for_cell("a.mp4")
    d.wait_until(lambda: b.is_playable, "loaded from the playlist")
    d.check("opened paused", b.video_params.is_paused)
    d.wait_until(lambda: b.cover.is_shown, "its cover, kept", timeout=15)
    d.wait_until(lambda: is_red(b), "on screen")
    d.check("not said to be looking for one kept", b.overlay.cover_note is None)

    # one the site has no page for
    other = d.media.clips[1]
    favourites.open_favourites(
        [FavouriteVideo(name="B", path=other)], [], is_paused=True
    )
    c = d.wait_for_cell("b.mp4")
    c.overlay.hide()
    d.wait_until(lambda: c.overlay.cover_note == "No cover found", "said not found")
    d.check("said with the mouse elsewhere", c.overlay.isVisible())
    d.shot("no cover found", c)
    d.wait_until(lambda: c.overlay.cover_note is None, "for a while", timeout=6)
    d.check("no cover", not c.cover.is_shown)
