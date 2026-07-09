import asyncio
import os
import time
import logging
from typing import Optional, Dict, Any
import dotenv

dotenv.load_dotenv()


try:
    from livekit.agents import function_tool, RunContext
except ImportError:
    def function_tool(func):
        return func
    class RunContext:
        pass

# Optional dependencies
try:
    import spotipy
    from spotipy.oauth2 import SpotifyOAuth
    SPOTIPY_AVAILABLE = True
except ImportError:
    SPOTIPY_AVAILABLE = False

try:
    import pyautogui
    PYAUTOGUI_AVAILABLE = True
except ImportError:
    PYAUTOGUI_AVAILABLE = False

try:
    import pygetwindow as gw
    PYGETWINDOW_AVAILABLE = True
except ImportError:
    PYGETWINDOW_AVAILABLE = False

# Import existing open_app function
import sys
sys.path.append(os.path.join(os.path.dirname(__file__), '..', 'system_control'))
from skills.system_control.open_app import open_app

logging.basicConfig(level=logging.INFO)
log = logging.getLogger(__name__)

class SpotifyController:
    def __init__(self):
        self.spotify_api = None
        self._init_spotify_api()
        
    def _init_spotify_api(self):
        """Initialize Spotify API if credentials are available"""
        if not SPOTIPY_AVAILABLE:
            log.info("Spotipy not available, will use keyboard shortcuts only")
            return
            
        # Spotify API credentials (user should set these as environment variables)
        client_id = os.getenv('SPOTIFY_CLIENT_ID')
        client_secret = os.getenv('SPOTIFY_CLIENT_SECRET')
        redirect_uri = os.getenv('SPOTIFY_REDIRECT_URI', 'http://127.0.0.1:8080/callback')
        
        if not client_id or not client_secret:
            log.warning("Spotify API credentials not found. Set SPOTIFY_CLIENT_ID and SPOTIFY_CLIENT_SECRET environment variables.")
            return
            
        try:
            scope = "user-read-playback-state,user-modify-playback-state,playlist-read-private,playlist-modify-public,playlist-modify-private"
            auth_manager = SpotifyOAuth(
                client_id=client_id,
                client_secret=client_secret,
                redirect_uri=redirect_uri,
                scope=scope,
                cache_path=".spotify_cache"
            )
            self.spotify_api = spotipy.Spotify(auth_manager=auth_manager)
            log.info("Spotify API initialized successfully")
        except Exception as e:
            log.error(f"Failed to initialize Spotify API: {e}")
            self.spotify_api = None
    
    async def _ensure_spotify_open(self) -> bool:
        """Ensure Spotify is open and focused"""
        if not PYGETWINDOW_AVAILABLE:
            return False
            
        # Check if Spotify is already open
        for window in gw.getAllWindows():
            if 'spotify' in window.title.lower():
                if window.isMinimized:
                    window.restore()
                window.activate()
                return True
        
        # Try to open Spotify
        try:
            result = await open_app(None, "spotify")
            if "opened" in result.lower():
                await asyncio.sleep(2)  # Wait for app to load
                return True
        except Exception as e:
            log.error(f"Failed to open Spotify: {e}")
        
        return False
    
    def _send_media_key(self, key: str) -> str:
        """Send media key using pyautogui"""
        if not PYAUTOGUI_AVAILABLE:
            return "❌ Media key automation not available (pyautogui not installed)"
            
        try:
            pyautogui.press(key)
            return f"✅ Sent {key} key"
        except Exception as e:
            return f"❌ Failed to send {key} key: {e}"
    
    async def _try_api_then_fallback(self, api_func, fallback_func, fallback_msg: str) -> str:
        """Try API method first, then fallback to keyboard shortcuts"""
        # Try API first
        if self.spotify_api:
            try:
                result = api_func()
                return f"✅ {result} (using Spotify API)"
            except Exception as e:
                log.warning(f"Spotify API failed: {e}")
        
        # Try keyboard fallback
        if PYAUTOGUI_AVAILABLE:
            await self._ensure_spotify_open()
            result = fallback_func()
            return f"✅ {result} ({fallback_msg})"
        else:
            return "❌ Both Spotify API and keyboard shortcuts unavailable"

# Global controller instance
spotify_controller = SpotifyController()

@function_tool()
async def spotify_play_pause(context: RunContext) -> str:
    """
    Toggle Spotify playback (play/pause).
    """
    async def api_play_pause():
        if spotify_controller.spotify_api:
            current = spotify_controller.spotify_api.current_playback()
            if current and current['is_playing']:
                spotify_controller.spotify_api.pause_playback()
                return "Paused playback"
            else:
                spotify_controller.spotify_api.start_playback()
                return "Started playback"
        return "No active device found"
    
    def keyboard_play_pause():
        return spotify_controller._send_media_key('space')
    
    return await spotify_controller._try_api_then_fallback(
        api_play_pause, keyboard_play_pause, "using keyboard shortcut"
    )

@function_tool()
async def spotify_next(context: RunContext) -> str:
    """
    Skip to next track in Spotify.
    """
    async def api_next():
        if spotify_controller.spotify_api:
            spotify_controller.spotify_api.next_track()
            return "Skipped to next track"
        return "No active device found"
    
    def keyboard_next():
        return spotify_controller._send_media_key('nexttrack')
    
    return await spotify_controller._try_api_then_fallback(
        api_next, keyboard_next, "using keyboard shortcut"
    )

@function_tool()
async def spotify_previous(context: RunContext) -> str:
    """
    Go to previous track in Spotify.
    """
    async def api_previous():
        if spotify_controller.spotify_api:
            spotify_controller.spotify_api.previous_track()
            return "Went to previous track"
        return "No active device found"
    
    def keyboard_previous():
        return spotify_controller._send_media_key('prevtrack')
    
    return await spotify_controller._try_api_then_fallback(
        api_previous, keyboard_previous, "using keyboard shortcut"
    )

@function_tool()
async def spotify_volume(context: RunContext, level: int) -> str:
    """
    Set Spotify volume level (0-100).
    """
    if not 0 <= level <= 100:
        return "❌ Volume level must be between 0 and 100"
    
    async def api_volume():
        if spotify_controller.spotify_api:
            spotify_controller.spotify_api.volume(level)
            return f"Set volume to {level}%"
        return "No active device found"
    
    def keyboard_volume():
        if not PYAUTOGUI_AVAILABLE:
            return "❌ Volume control not available"
        
        # Calculate number of volume up/down presses needed
        # This is approximate since we don't know current volume
        if level > 50:
            # Press volume up multiple times
            for _ in range(min(level // 10, 10)):
                pyautogui.press('volumeup')
                time.sleep(0.1)
        elif level < 50:
            # Press volume down multiple times
            for _ in range(min((100 - level) // 10, 10)):
                pyautogui.press('volumedown')
                time.sleep(0.1)
        
        return f"Adjusted volume to approximately {level}%"
    
    return await spotify_controller._try_api_then_fallback(
        api_volume, keyboard_volume, "using system volume keys"
    )

@function_tool()
async def spotify_search_play(context: RunContext, query: str) -> str:
    """
    Search for a song/artist on Spotify and play it.
    """
    if not query.strip():
        return "❌ Please provide a search query"
    
    # Try API first
    if spotify_controller.spotify_api:
        try:
            results = spotify_controller.spotify_api.search(q=query, type='track', limit=1)
            if results['tracks']['items']:
                track = results['tracks']['items'][0]
                track_uri = track['uri']
                spotify_controller.spotify_api.start_playback(uris=[track_uri])
                
                artist = track['artists'][0]['name']
                song = track['name']
                return f"✅ Now playing: {song} by {artist} (using Spotify API)"
            else:
                return f"❌ No results found for '{query}'"
        except Exception as e:
            log.warning(f"Spotify API search failed: {e}")
    
    # Fallback: Open Spotify and use search
    if PYAUTOGUI_AVAILABLE:
        try:
            await spotify_controller._ensure_spotify_open()
            await asyncio.sleep(1)
            
            # Use Ctrl+L to focus search (Spotify shortcut)
            pyautogui.hotkey('ctrl', 'l')
            await asyncio.sleep(0.5)
            
            # Type the search query
            pyautogui.write(query)
            await asyncio.sleep(0.5)
            
            # Press Enter to search
            pyautogui.press('enter')
            await asyncio.sleep(1)
            
            # Press Enter again to play first result
            pyautogui.press('enter')
            
            return f"✅ Searched and playing '{query}' (using keyboard shortcuts)"
        except Exception as e:
            return f"❌ Failed to search and play: {e}"
    
    return "❌ Both Spotify API and keyboard shortcuts unavailable"

@function_tool()
async def spotify_get_current(context: RunContext) -> str:
    """
    Get information about currently playing track.
    """
    if spotify_controller.spotify_api:
        try:
            current = spotify_controller.spotify_api.current_playback()
            if current and current['item']:
                track = current['item']
                artist = track['artists'][0]['name']
                song = track['name']
                album = track['album']['name']
                is_playing = current['is_playing']
                status = "playing" if is_playing else "paused"
                
                return f"🎵 Currently {status}: {song} by {artist} from {album}"
            else:
                return "🎵 No track currently playing"
        except Exception as e:
            log.warning(f"Failed to get current track: {e}")
    
    # Fallback: Try to get info from window title (basic)
    if PYGETWINDOW_AVAILABLE:
        try:
            for window in gw.getAllWindows():
                if 'spotify' in window.title.lower() and ' - ' in window.title:
                    return f"🎵 Current track: {window.title}"
        except Exception:
            pass
    
    return "❌ Unable to get current track information"

@function_tool()
async def spotify_create_playlist(context: RunContext, name: str, description: str = "") -> str:
    """
    Create a new Spotify playlist.
    """
    if not SPOTIPY_AVAILABLE or not spotify_controller.spotify_api:
        return "❌ Spotify API not available for playlist creation"
    
    try:
        user = spotify_controller.spotify_api.current_user()
        playlist = spotify_controller.spotify_api.user_playlist_create(
            user['id'], name, public=True, description=description
        )
        return f"✅ Created playlist '{name}' with {len(playlist['tracks']['items'])} tracks"
    except Exception as e:
        return f"❌ Failed to create playlist: {e}"
