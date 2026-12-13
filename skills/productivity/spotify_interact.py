import os
import logging
import asyncio
import subprocess
from livekit.agents import RunContext
from dotenv import load_dotenv
import win32api
import win32con

load_dotenv()
log = logging.getLogger(__name__)

CLIENT_ID = os.getenv("SPOTIFY_CLIENT_ID")
CLIENT_SECRET = os.getenv("SPOTIFY_CLIENT_SECRET")
REDIRECT_URI = os.getenv("SPOTIFY_REDIRECT_URI", "http://localhost:8888/callback")
SCOPE = (
    "user-modify-playback-state "
    "user-read-playback-state "
    "playlist-modify-public "
    "playlist-modify-private "
    "user-library-read "
    "user-library-modify "
    "user-read-recently-played"
)

sp = None
spotify_api_disabled = False

# Initialize Spotipy with zero terminal prompts
if CLIENT_ID and CLIENT_SECRET:
    try:
        import spotipy
        from spotipy.oauth2 import SpotifyOAuth
        
        auth_mgr = SpotifyOAuth(
            client_id=CLIENT_ID,
            client_secret=CLIENT_SECRET,
            redirect_uri=REDIRECT_URI,
            scope=SCOPE,
            open_browser=False,
            show_dialog=False
        )
        token_info = auth_mgr.validate_token(auth_mgr.cache_handler.get_cached_token())
        if token_info:
            sp = spotipy.Spotify(auth_manager=auth_mgr)
            log.info("Spotify API initialized successfully from cached credentials")
        else:
            log.info("Spotify OAuth token not found in cache. Using Windows URI & hardware media key controller.")
            sp = None
    except Exception as e:
        log.info(f"Spotify API setup: {e}. Using Windows URI & hardware media key controller.")
        sp = None
else:
    sp = None

def _send_media_key(vk_code: int):
    """Dispatches hardware media keys safely using SendInput."""
    try:
        from skills.system_control.input_engine import _make_vk_input, _send_input_events
        _send_input_events([_make_vk_input(vk_code, keyup=False), _make_vk_input(vk_code, keyup=True)])
    except Exception as e:
        log.warning(f"Failed to dispatch media key {vk_code}: {e}")

async def _api_call(func, *args, **kwargs):
    global spotify_api_disabled
    if not sp or spotify_api_disabled:
        return None
    try:
        res = await asyncio.to_thread(func, *args, **kwargs)
        # Spotipy PUT/POST playback endpoints return None on HTTP 204 success — return True sentinel so callers know API succeeded!
        return True if res is None else res
    except Exception as e:
        err_msg = str(e).lower()
        if "403" in err_msg or "premium" in err_msg:
            spotify_api_disabled = True
            log.info("Spotify API requires manual auth/premium. Using Windows media controller.")
        else:
            log.debug(f"Spotify Web API call {getattr(func, '__name__', func)} failed: {e}")
        return None

async def _get_best_device_id():
    """Finds active or available Spotify player device."""
    if not sp:
        return None
    devices_res = await _api_call(sp.devices)
    if devices_res and devices_res.get("devices"):
        for d in devices_res["devices"]:
            if d.get("is_active"):
                return d.get("id")
        return devices_res["devices"][0].get("id")
    return None

async def spotify_play_pause(context: RunContext = None) -> str:
    """Toggle play/pause instantly."""
    if sp and not spotify_api_disabled:
        res = await _api_call(sp.current_playback)
        if res is not None:
            if res and res.get("is_playing"):
                await _api_call(sp.pause_playback)
                return "Paused Spotify playback."
            else:
                dev_id = await _get_best_device_id()
                if dev_id:
                    await _api_call(sp.start_playback, device_id=dev_id)
                else:
                    await _api_call(sp.start_playback)
                return "Resumed Spotify playback."

    _send_media_key(win32con.VK_MEDIA_PLAY_PAUSE)
    return "Toggled media playback."

async def spotify_next(context: RunContext = None) -> str:
    """Skip to next track."""
    if sp and not spotify_api_disabled:
        res = await _api_call(sp.next_track)
        if res is not None:
            return "Skipped to next track."
    _send_media_key(win32con.VK_MEDIA_NEXT_TRACK)
    return "Skipped to next track."

async def spotify_previous(context: RunContext = None) -> str:
    """Go back to previous track."""
    if sp and not spotify_api_disabled:
        res = await _api_call(sp.previous_track)
        if res is not None:
            return "Playing previous track."
    _send_media_key(win32con.VK_MEDIA_PREV_TRACK)
    return "Playing previous track."

async def spotify_volume(context: RunContext = None, volume_percent: int = 50) -> str:
    """Set Spotify volume (0-100)."""
    vol = max(0, min(100, int(volume_percent)))
    if sp and not spotify_api_disabled:
        res = await _api_call(sp.volume, vol)
        if res is not None:
            return f"Volume set to {vol}%"
    return f"Media volume request dispatched for {vol}%"

def _activate_spotify_window() -> bool:
    """Focuses real Spotify desktop window (spotify.exe), avoiding browser tabs or cloaked windows."""
    try:
        from skills.system_control.window_manager import _match_windows_by_query, unlock_and_set_foreground
        matches = [
            w for w in _match_windows_by_query("spotify", include_minimized=True)
            if w.get("exe", "").lower() == "spotify.exe"
        ]
        if matches:
            return unlock_and_set_foreground(matches[0]["hwnd"])
    except Exception:
        pass
    return False

def _human_spotify_play(query: str) -> str:
    import time
    import urllib.parse
    from skills.system_control.input_engine import dispatch_system_hotkey, _send_input_events, _make_vk_input

    if not _activate_spotify_window():
        subprocess.Popen("start spotify:", shell=True)
        for _ in range(18):
            time.sleep(0.2)
            if _activate_spotify_window():
                break

    # Direct Spotify URI search is faster and cleaner than simulating raw Ctrl+K if Spotify is responsive,
    # while falling back gracefully to Search + focus + play.
    subprocess.Popen(f'start "" "spotify:search:{urllib.parse.quote(query)}"', shell=True)
    time.sleep(0.75)
    _activate_spotify_window()
    time.sleep(0.25)

    # Focus top result & play via Enter / Down + Shift+Enter
    dispatch_system_hotkey("ctrl+k")
    time.sleep(0.18)
    from skills.system_control.input_engine import type_text_direct
    type_text_direct(query)
    time.sleep(0.45)
    dispatch_system_hotkey("enter")
    time.sleep(0.35)
    _send_input_events([_make_vk_input(win32con.VK_DOWN, False), _make_vk_input(win32con.VK_DOWN, True)])
    time.sleep(0.1)
    dispatch_system_hotkey("shift+enter")
    return f"Playing '{query}' on Spotify."

async def spotify_search_play(context: RunContext = None, query: str = "") -> str:
    """Search and play a specific song, artist, album, or playlist on Spotify."""
    clean_q = query.strip()
    if not clean_q:
        return "Please specify what song or playlist to play."

    if sp and not spotify_api_disabled:
        res = await _api_call(sp.search, q=clean_q, limit=1, type="track,playlist,album")
        if isinstance(res, dict):
            tracks = res.get("tracks", {}).get("items", [])
            playlists = res.get("playlists", {}).get("items", [])
            dev_id = await _get_best_device_id()

            if tracks:
                track = tracks[0]
                t_uri = track.get("uri")
                t_name = track.get("name")
                artists = ", ".join([a["name"] for a in track.get("artists", [])])
                ok = await (_api_call(sp.start_playback, device_id=dev_id, uris=[t_uri]) if dev_id else _api_call(sp.start_playback, uris=[t_uri]))
                if ok:
                    return f"Playing '{t_name}' by {artists} on Spotify."

            if playlists:
                pl = playlists[0]
                pl_uri = pl.get("uri")
                pl_name = pl.get("name")
                ok = await (_api_call(sp.start_playback, device_id=dev_id, context_uri=pl_uri) if dev_id else _api_call(sp.start_playback, context_uri=pl_uri))
                if ok:
                    return f"Playing playlist '{pl_name}' on Spotify."

    # Windows native Spotify Desktop Search & Auto-Play Sequence
    try:
        return await asyncio.to_thread(_human_spotify_play, clean_q)
    except Exception:
        import urllib.parse
        import webbrowser
        webbrowser.open(f"https://open.spotify.com/search/{urllib.parse.quote(clean_q)}")
        return f"Opened search for '{clean_q}' on Spotify web."

async def spotify_queue(context: RunContext = None, query: str = "") -> str:
    """Add a specific track to the Spotify playback queue."""
    if not query:
        return "Please specify what song to add to queue."
    if sp and not spotify_api_disabled:
        res = await _api_call(sp.search, q=query, limit=1, type="track")
        if isinstance(res, dict) and res.get("tracks", {}).get("items"):
            track = res["tracks"]["items"][0]
            t_uri = track.get("uri")
            t_name = track.get("name")
            dev_id = await _get_best_device_id()
            ok = await (_api_call(sp.add_to_queue, t_uri, device_id=dev_id) if dev_id else _api_call(sp.add_to_queue, t_uri))
            if ok:
                return f"Added '{t_name}' to your Spotify queue."
    return "Could not queue track via Spotify API (no active Spotify Connect device or OAuth token)."

async def spotify_shuffle(context: RunContext = None, state: bool = True) -> str:
    """Toggle or set shuffle mode (on/off)."""
    if sp and not spotify_api_disabled:
        dev_id = await _get_best_device_id()
        ok = await (_api_call(sp.shuffle, state, device_id=dev_id) if dev_id else _api_call(sp.shuffle, state))
        if ok:
            return f"Spotify shuffle is now {'on' if state else 'off'}."
    return "Could not change Spotify shuffle (Spotify API not connected)."

async def spotify_repeat(context: RunContext = None, mode: str = "context") -> str:
    """Set repeat mode ('track', 'context', or 'off')."""
    clean_m = mode.lower().strip()
    if clean_m in ("song", "current", "track", "one"):
        repeat_state = "track"
    elif clean_m in ("playlist", "album", "all", "context", "on"):
        repeat_state = "context"
    else:
        repeat_state = "off"

    if sp and not spotify_api_disabled:
        dev_id = await _get_best_device_id()
        ok = await (_api_call(sp.repeat, repeat_state, device_id=dev_id) if dev_id else _api_call(sp.repeat, repeat_state))
        if ok:
            return f"Repeat mode set to '{repeat_state}'."
    return "Could not change Spotify repeat mode (Spotify API not connected)."

async def spotify_like_song(context: RunContext = None) -> str:
    """Save/like the currently playing track to Your Library."""
    if sp and not spotify_api_disabled:
        res = await _api_call(sp.current_playback)
        if isinstance(res, dict) and res.get("item"):
            t_id = res["item"].get("id")
            t_name = res["item"].get("name")
            if t_id and await _api_call(sp.current_user_saved_tracks_add, tracks=[t_id]):
                return f"Saved '{t_name}' to your Liked Songs on Spotify!"
    return "Could not save track (Spotify API not connected)."

async def spotify_unlike_song(context: RunContext = None) -> str:
    """Remove the currently playing track from Liked Songs."""
    if sp and not spotify_api_disabled:
        res = await _api_call(sp.current_playback)
        if isinstance(res, dict) and res.get("item"):
            t_id = res["item"].get("id")
            t_name = res["item"].get("name")
            if t_id and await _api_call(sp.current_user_saved_tracks_delete, tracks=[t_id]):
                return f"Removed '{t_name}' from your Liked Songs."
    return "Could not remove track from Liked Songs (Spotify API not connected)."

async def spotify_seek(context: RunContext = None, seconds: int = 30) -> str:
    """Seek/jump forward or backward in the track."""
    if sp and not spotify_api_disabled:
        res = await _api_call(sp.current_playback)
        if isinstance(res, dict) and "progress_ms" in res:
            curr_ms = res["progress_ms"]
            new_pos = max(0, curr_ms + int(seconds * 1000))
            if await _api_call(sp.seek_track, new_pos):
                return f"Seeked {seconds:+d} seconds."
    return "Could not seek track (Spotify API not connected)."

async def spotify_get_current(context: RunContext = None) -> str:
    """Get currently playing track info."""
    if sp and not spotify_api_disabled:
        res = await _api_call(sp.current_playback)
        if isinstance(res, dict) and res.get("item"):
            track = res["item"]["name"]
            artists = ", ".join([a["name"] for a in res["item"]["artists"]])
            album = res["item"].get("album", {}).get("name", "")
            return f"Currently playing '{track}' by {artists} (Album: {album})."
    return "Spotify API track info unavailable (playback controlled via local desktop/media keys)."

async def spotify_create_playlist(context: RunContext = None, name: str = "FRIDAY Favorites") -> str:
    """Create a new playlist."""
    if sp and not spotify_api_disabled:
        res = await _api_call(sp.current_user)
        if isinstance(res, dict) and "id" in res:
            pl = await _api_call(sp.user_playlist_create, res["id"], name, public=True)
            if isinstance(pl, dict) and "external_urls" in pl:
                return f"Created playlist '{name}': {pl['external_urls'].get('spotify')}"
    return "Could not create playlist (Spotify API not connected)."
