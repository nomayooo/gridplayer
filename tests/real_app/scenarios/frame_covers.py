"""Frame covers: a video with no cover of its own, opened paused from Manage
Favourites, has no frame taken by itself; New Random Cover Frame takes one,
from a random point of it, by ffmpeg, between 10% and 90% of the way in,
shown until it is first played; asked again, another in its place; small
in a corner when paused after; and the one kept shown at once, not taken
again, when it is opened once more."""

SETTINGS = {
    # none looked for on a site: every video is one with no cover
    "covers/path_pattern": "",
    "covers/random_frame": True,
}


def scenario(d):
    from gridplayer.models.favourites import FavouriteVideo
    from gridplayer.utils import covers, frame_covers

    feature = d.media.root / "feature" / "feature.mkv"
    key = frame_covers.frame_key(feature)
    kept = covers.covers_dir() / key

    favourites = d.player._managers_inst["favourites"]
    favourites.open_favourites(
        [FavouriteVideo(name="Feature", path=feature)], [], is_paused=True
    )
    a = d.wait_for_cell("feature.mkv")
    d.wait_until(lambda: a.is_playable, "loaded")
    d.check("none taken by itself", not a.cover.is_shown and not kept.is_file())

    d.act(a, "New Random Frame")
    d.wait_until(lambda: a.cover.is_shown, "a frame shown as its cover", timeout=30)
    d.check("no longer said", a.overlay.cover_note is None, a.overlay.cover_note)
    d.check("kept", kept.is_file(), str(kept))
    d.shot("frame cover", a)

    first = kept.read_bytes()
    picture = covers.kept_cover(key)
    d.check("a picture", picture is not None and len(picture) > 1000)

    d.check("paused", a.video_params.is_paused)

    # another, from another point, in its place
    d.act(a, "New Random Frame")
    d.wait_until(lambda: kept.read_bytes() != first, "another kept", timeout=30)
    d.wait_until(lambda: a.overlay.cover_note is None, "taken")
    d.check("still shown", a.cover.is_shown)
    d.shot("another frame cover", a)

    d.act(a, "Play / Pause")
    d.wait_until(lambda: not a.cover.is_shown, "gone once played")

    d.act(a, "Play / Pause")
    d.wait_until(lambda: a.video_params.is_paused, "paused again")
    d.wait_until(lambda: a.cover.is_thumbnail_shown, "small while paused")
    d.shot("small frame while paused", a)

    # opened again: the one kept, at once, not taken again
    second = kept.read_bytes()
    d.ctx.commands.force_close_playlist()
    d.wait_until(lambda: not d.cells, "closed")

    favourites.open_favourites(
        [FavouriteVideo(name="Feature", path=feature)], [], is_paused=True
    )
    b = d.wait_for_cell("feature.mkv")
    d.wait_until(lambda: b.cover.is_shown, "the kept one shown")
    d.check("not said to be taking one", b.overlay.cover_note is None)
    d.check("the same one", kept.read_bytes() == second)
