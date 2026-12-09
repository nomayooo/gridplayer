from PyQt6.QtWidgets import QSystemTrayIcon

from gridplayer.params import env
from gridplayer.params.settings_fields import choices
from gridplayer.params.settings_fields.kinds import (
    CheckboxField,
    ComboField,
    CoverNameRemovalsField,
    CoverSourcesField,
    FloatSpinField,
    KeymapField,
    LanguageField,
    PathField,
    SettingField,
    SpinField,
    TextField,
    When,
)
from gridplayer.params.static import CacheMode, ScreenshotFormat
from gridplayer.utils.qt import translate
from gridplayer.utils.screenshots import default_screenshots_dir, screenshots_dir
from gridplayer.utils.taskbar import TaskbarHidingBlocker, taskbar_hiding_blocker

_WITH_TRAY = When("player/tray_icon")


def _no_tray() -> str | None:
    if QSystemTrayIcon.isSystemTrayAvailable():
        return None
    return translate("SettingsDialog", "Your desktop has no tray.")


def _no_taskbar_hiding() -> str | None:
    blocker = taskbar_hiding_blocker()

    if blocker is None:
        return None

    if blocker == TaskbarHidingBlocker.WAYLAND:
        return translate("SettingsDialog", "Not available on Wayland.")

    if blocker == TaskbarHidingBlocker.GNOME:
        return translate(
            "SettingsDialog",
            "Not available on GNOME. It stops the window from minimizing.",
        )

    return ""


def tray_text(tray: str, menu_bar: str) -> str:
    """What macOS calls the tray is the menu bar."""

    return menu_bar if env.IS_MACOS else tray


GENERAL_FIELDS: tuple[SettingField, ...] = (
    ComboField(
        settings_key="player/color_scheme",
        label=translate("SettingsDialog", "Color scheme"),
        choices=choices.color_schemes,
        buttons=True,
    ),
    CheckboxField(
        settings_key="player/one_instance",
        label=translate("SettingsDialog", "Allow only one instance"),
    ),
    CheckboxField(
        settings_key="player/stay_on_top",
        label=translate("SettingsDialog", "Stay on top"),
        # the window managers there keep it on top whatever is asked
        shown_if=lambda: not env.IS_LINUX,
    ),
    CheckboxField(
        settings_key="player/start_maximized",
        label=translate("SettingsDialog", "Start with maximized window"),
    ),
    CheckboxField(
        settings_key="player/start_fullscreen",
        label=translate("SettingsDialog", "Start in fullscreen mode"),
    ),
    CheckboxField(
        settings_key="player/inhibit_screensaver",
        label=translate("SettingsDialog", "Disable screensaver while playing"),
    ),
    CheckboxField(
        settings_key="player/seek_preview",
        label=translate("SettingsDialog", "Show a preview when hovering the seek bar"),
        tooltip=translate(
            "SettingsDialog",
            "A picture of the video at the time under the mouse, above it."
            " For videos played from files on disk.",
        ),
    ),
    CheckboxField(
        settings_key="player/show_bookmark_list",
        label=translate("Bookmark List", "Show Bookmark List"),
        tooltip=translate(
            "Bookmark List",
            "List a video's bookmarks over it, to pick one to go to",
        ),
    ),
    ComboField(
        settings_key="player/bookmark_list_position",
        label=translate("SettingsDialog", "Bookmark list position"),
        choices=choices.bookmark_list_positions,
        enabled_when=When("player/show_bookmark_list"),
    ),
    FloatSpinField(
        settings_key="player/bookmark_lead_s",
        label=translate("SettingsDialog", "Bookmark a playing video earlier by"),
        minimum=0.0,
        maximum=5.0,
        decimals=1,
        step=0.1,
        suffix=translate("SettingsDialog", "(s)"),
        tooltip=translate(
            "SettingsDialog",
            "A bookmark added while the video plays goes this much before the"
            " moment the key is pressed, for the time it takes to press it."
            " Paused, it goes where the video is.",
        ),
    ),
    CheckboxField(
        settings_key="player/media_keys_background",
        label=translate("SettingsDialog", "Control playback with media keys globally"),
    ),
    CheckboxField(
        settings_key="player/video_title_in_window",
        label=translate("SettingsDialog", "Show the video's name in the window title"),
        tooltip=translate("SettingsDialog", "When only one video is shown."),
    ),
    CheckboxField(
        settings_key="player/tray_icon",
        label=tray_text(
            translate("SettingsDialog", "Show icon in the tray"),
            #: macOS only, where the tray icon sits in the menu bar at the top of the
            #: screen
            translate("SettingsDialog", "Show icon in the menu bar"),
        ),
        unavailable=_no_tray,
        # under the checkbox, for every option it would take
        note_unavailable=True,
    ),
    CheckboxField(
        settings_key="player/minimize_to_tray",
        label=tray_text(
            translate("SettingsDialog", "Minimize to the tray"),
            #: macOS only, where the tray icon sits in the menu bar at the top of the
            #: screen
            translate("SettingsDialog", "Minimize to the menu bar"),
        ),
        enabled_when=_WITH_TRAY,
        # with no taskbar button, minimizing can only go to the tray
        forced_when=When("player/hide_taskbar"),
    ),
    CheckboxField(
        settings_key="player/close_to_tray",
        label=tray_text(
            translate("SettingsDialog", "Close to the tray"),
            #: macOS only, where the tray icon sits in the menu bar at the top of the
            #: screen
            translate("SettingsDialog", "Close to the menu bar"),
        ),
        enabled_when=_WITH_TRAY,
    ),
    CheckboxField(
        settings_key="player/hide_taskbar",
        label=tray_text(
            translate("SettingsDialog", "Hide from the taskbar"),
            #: macOS only: no icon in the Dock while the player is in the menu bar
            translate("SettingsDialog", "Hide from the Dock"),
        ),
        enabled_when=_WITH_TRAY,
        unavailable=_no_taskbar_hiding,
    ),
    CheckboxField(
        settings_key="player/tray_stop_video",
        label=tray_text(
            translate("SettingsDialog", "Stop video decoding while in the tray"),
            #: macOS only, where the tray icon sits in the menu bar at the top of the
            #: screen
            translate("SettingsDialog", "Stop video decoding while in the menu bar"),
        ),
        enabled_when=_WITH_TRAY,
        tooltip=translate(
            "SettingsDialog",
            "Audio keeps playing. The picture may be black for a moment when you"
            " show the window.",
        ),
    ),
    CheckboxField(
        settings_key="player/recent_list_enabled",
        label=translate("SettingsDialog", "Enable recent list"),
    ),
    SpinField(
        settings_key="player/recent_list_max_size",
        label=translate("SettingsDialog", "Maximum size"),
        minimum=1,
        maximum=100,
        suffix=translate("SettingsDialog", "(items)"),
        enabled_when=When("player/recent_list_enabled"),
    ),
    CheckboxField(
        settings_key="player/reopen_last_playlist",
        label=translate("SettingsDialog", "Reopen last playlist on startup"),
    ),
    CheckboxField(
        settings_key="player/open_playlists_paused",
        label=translate("SettingsDialog", "Open playlists paused"),
        tooltip=translate(
            "SettingsDialog",
            "Each video of a playlist opens paused, as videos opened from Manage"
            " Favourites do, showing its cover if it has one. Off, each opens as"
            " it was saved.",
        ),
    ),
    TextField(
        settings_key="covers/path_pattern",
        label=translate("SettingsDialog", "For videos whose path contains"),
        placeholder=translate("SettingsDialog", "birthday, or */Birthdays/*"),
        tooltip=translate(
            "SettingsDialog",
            "Videos opened paused from Favourites or a playlist whose path"
            " contains this, in any letter case, on any drive, show a cover"
            " until they are played. With * or ? in it, it is a pattern the"
            " whole path has to match.",
        ),
    ),
    CheckboxField(
        settings_key="covers/random_frame",
        label=translate("SettingsDialog", "Use a random frame when there is no cover"),
        tooltip=translate(
            "SettingsDialog",
            "A video with no cover of its own is shown with a frame taken from"
            " a random point between 10% and 90% of the way in, kept so that it"
            " is the same each time. Frames are taken, as covers are looked for,"
            " by Find Covers in Manage Favourites, or for one video by New"
            " Random Cover Frame. A cover found later is shown instead. Needs"
            " ffmpeg, fetched on Windows the first time it is needed.",
        ),
    ),
    CoverSourcesField(settings_key="covers/sources"),
    CoverNameRemovalsField(settings_key="covers/name_removals"),
    CheckboxField(
        settings_key="covers/paused_thumbnail",
        label=translate("SettingsDialog", "Show the cover small while paused"),
        tooltip=translate(
            "SettingsDialog",
            "A video that has a cover shows it small in a corner of its cell"
            " while it is paused, once it has been played.",
        ),
    ),
    ComboField(
        settings_key="covers/thumbnail_corner",
        label=translate("SettingsDialog", "Corner"),
        choices=choices.cell_corners,
        enabled_when=When("covers/paused_thumbnail"),
    ),
    SpinField(
        settings_key="covers/thumbnail_size",
        label=translate("SettingsDialog", "Size"),
        minimum=5,
        maximum=100,
        suffix=translate("SettingsDialog", "% of the cell"),
        enabled_when=When("covers/paused_thumbnail"),
    ),
    SpinField(
        settings_key="player/video_init_timeout",
        label=translate("SettingsDialog", "Video initialization timeout"),
        minimum=1,
        maximum=1000,
        suffix=translate("SettingsDialog", "(sec)"),
    ),
    TextField(
        settings_key="covers/flaresolverr_url",
        label=translate("SettingsDialog", "FlareSolverr address"),
        placeholder="http://localhost:8191/v1",
        tooltip=translate(
            "SettingsDialog",
            'For a site that shows Cloudflare\'s "checking your browser" page'
            " instead of its own: the search is fetched again through"
            " FlareSolverr, which runs it in a real browser. Leave empty not to"
            " use it.",
        ),
    ),
    PathField(
        settings_key="covers/flaresolverr_path",
        label=translate("SettingsDialog", "FlareSolverr program"),
        placeholder=translate("SettingsDialog", "Started by hand"),
        browse_title=translate("SettingsDialog", "FlareSolverr program"),
        is_file=True,
        tooltip=translate(
            "SettingsDialog",
            "Where flaresolverr.exe is: started when a search needs it and it is"
            " not running, if its address is this computer's, and stopped when"
            " the last GridPlayer window closes.",
        ),
        enabled_when=When("covers/flaresolverr_url"),
    ),
    CheckboxField(
        settings_key="misc/mouse_hide",
        label=translate("SettingsDialog", "Hide mouse after timeout"),
    ),
    SpinField(
        settings_key="misc/mouse_hide_timeout",
        label=translate("SettingsDialog", "Timeout"),
        minimum=1,
        maximum=60,
        suffix=translate("SettingsDialog", "(sec)"),
        enabled_when=When("misc/mouse_hide"),
    ),
    SpinField(
        settings_key="player/drag_start_distance",
        label=translate("SettingsDialog", "Drag a video after moving"),
        minimum=2,
        maximum=200,
        suffix=translate("SettingsDialog", "(px)"),
        tooltip=translate(
            "SettingsDialog",
            "How far the mouse has to move with its button held on a video"
            " before the video is dragged rather than clicked.",
        ),
    ),
    SpinField(
        settings_key="favourites/preview_size",
        label=translate("SettingsDialog", "Preview size"),
        minimum=160,
        maximum=1280,
        suffix=translate("SettingsDialog", "(px)"),
        tooltip=translate(
            "SettingsDialog",
            "How big a video is shown moving when the mouse rests on it in"
            " Manage Favourites, its longest side; its cover is shown beside"
            " it, as tall.",
        ),
    ),
    SpinField(
        settings_key="player/loop_mark_width",
        label=translate("SettingsDialog", "A-B loop marker width"),
        minimum=1,
        maximum=12,
        suffix=translate("SettingsDialog", "(px)"),
        tooltip=translate(
            "SettingsDialog",
            "How wide the start and end of the A-B loop playing are drawn on"
            " the seek bar; the other loops are drawn a pixel thinner.",
        ),
    ),
    SpinField(
        settings_key="player/list_max_mb",
        label=translate("SettingsDialog", "M3U size limit"),
        minimum=1,
        maximum=8192,
        suffix=translate("SettingsDialog", "(MB)"),
        tooltip=translate(
            "SettingsDialog",
            "Larger M3U, PLS and XSPF playlists won't be loaded. IPTV lists can be"
            " hundreds of MB and take about 2.5 times their size in memory."
            " GridPlayer's own playlists have no limit.",
        ),
    ),
    ComboField(
        settings_key="cache/mode",
        label=translate("SettingsDialog", "Keep"),
        choices=choices.cache_modes,
        buttons=True,
        tooltip=translate(
            "SettingsDialog",
            "Where downloaded thumbnails and lists are kept.\n"
            "On disk: kept after GridPlayer closes, up to the limit.\n"
            "In memory: cleared when GridPlayer closes.",
        ),
    ),
    SpinField(
        settings_key="cache/max_mb",
        label=translate("SettingsDialog", "Limit"),
        minimum=1,
        maximum=8192,
        suffix=translate("SettingsDialog", "(MB)"),
        enabled_when=When("cache/mode", (CacheMode.DISK,)),
        tooltip=translate(
            "SettingsDialog",
            "Maximum cache size on disk. The oldest files are deleted first.",
        ),
    ),
    PathField(
        settings_key="screenshots/dir",
        label=translate("SettingsDialog", "Folder"),
        placeholder=translate("SettingsDialog", "In the data folder"),
        #: title of the window for picking where screenshots are saved
        browse_title=translate("SettingsDialog", "Screenshots folder"),
        start_dir=screenshots_dir,
        # the placeholder is short enough to fit, this is where it is
        tooltip=lambda: str(default_screenshots_dir()),
    ),
    TextField(
        settings_key="screenshots/filename_template",
        label=translate("SettingsDialog", "File name"),
        # a file name has to come from somewhere
        blank_is_default=True,
    ),
    ComboField(
        settings_key="screenshots/format",
        label=translate("SettingsDialog", "Format"),
        choices=choices.screenshot_formats,
        buttons=True,
    ),
    SpinField(
        settings_key="screenshots/jpg_quality",
        label=translate("SettingsDialog", "Quality"),
        minimum=1,
        maximum=100,
        enabled_when=When("screenshots/format", (ScreenshotFormat.JPG,)),
    ),
    LanguageField(settings_key="player/language"),
    KeymapField(settings_key="player/keymap"),
)
