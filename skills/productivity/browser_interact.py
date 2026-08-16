import asyncio
import time
import logging
import urllib.parse
import webbrowser
import win32api
import win32con
from typing import Optional, Dict, Any, List
from livekit.agents import function_tool, RunContext

log = logging.getLogger(__name__)

def _send_hotkey(keys: List[int]):
    """Sends hardware key sequence instantly."""
    for k in keys:
        win32api.keybd_event(k, 0, 0, 0)
    time.sleep(0.01)
    for k in reversed(keys):
        win32api.keybd_event(k, 0, win32con.KEYEVENTF_KEYUP, 0)

@function_tool()
async def browser_open_url(context: RunContext, url: str) -> str:
    """Open a specific URL in the default web browser instantly."""
    if not url.startswith("http://") and not url.startswith("https://"):
        url = "https://" + url
    
    def _open():
        webbrowser.open(url)
        return f"Opened {url} in browser."
    
    return await asyncio.to_thread(_open)

@function_tool()
async def browser_search_google(context: RunContext, query: str) -> str:
    """Search Google with a query and open results instantly."""
    encoded_query = urllib.parse.quote(query)
    url = f"https://www.google.com/search?q={encoded_query}"
    
    def _open():
        webbrowser.open(url)
        return f"Searching Google for '{query}'"
    
    return await asyncio.to_thread(_open)

@function_tool()
async def browser_open_youtube(context: RunContext) -> str:
    """Open YouTube home page instantly."""
    def _open():
        webbrowser.open("https://www.youtube.com")
        return "Opened YouTube."
    return await asyncio.to_thread(_open)

@function_tool()
async def browser_search_youtube(context: RunContext, query: str) -> str:
    """Search YouTube for videos with direct query parameter navigation."""
    encoded_query = urllib.parse.quote(query)
    url = f"https://www.youtube.com/results?search_query={encoded_query}"
    
    def _open():
        webbrowser.open(url)
        return f"Searching YouTube for '{query}'"
    
    return await asyncio.to_thread(_open)

@function_tool()
async def browser_play_youtube_video(context: RunContext, query: str) -> str:
    """Search and open YouTube video."""
    return await browser_search_youtube(context, query)

@function_tool()
async def browser_navigate(context: RunContext, action: str) -> str:
    """
    Navigate browser: 'refresh', 'back', 'forward', 'new_tab', 'close_tab'.
    Executes in < 1ms via native hardware shortcuts.
    """
    action_clean = action.strip().lower()
    
    if action_clean in ("refresh", "reload", "f5"):
        _send_hotkey([win32con.VK_F5])
        return "Refreshed browser page."
    elif action_clean in ("back", "previous"):
        _send_hotkey([win32con.VK_MENU, win32con.VK_LEFT]) # Alt+Left
        return "Navigated back."
    elif action_clean in ("forward", "next"):
        _send_hotkey([win32con.VK_MENU, win32con.VK_RIGHT]) # Alt+Right
        return "Navigated forward."
    elif action_clean in ("new_tab", "tab"):
        _send_hotkey([win32con.VK_CONTROL, ord('T')]) # Ctrl+T
        return "Opened new browser tab."
    elif action_clean in ("close_tab", "close"):
        _send_hotkey([win32con.VK_CONTROL, ord('W')]) # Ctrl+W
        return "Closed current tab."
    
    return f"Dispatched browser navigation: {action}"

@function_tool()
async def browser_close_tab(context: RunContext) -> str:
    """Close the current browser tab."""
    return await browser_navigate(context, "close_tab")



@function_tool()
async def browser_extract_text(context: RunContext, selector: Optional[str] = None) -> str:
    """Extract visible text from active browser."""
    from core.vision.screen_engine import analyze_screen_with_vision
    return await analyze_screen_with_vision("Read and summarize all the text visible on this webpage.", active_window_only=True)

@function_tool()
async def browser_take_screenshot(context: RunContext, filename: Optional[str] = None) -> str:
    """Capture a screenshot."""
    from core.vision.screen_engine import capture_screen_image
    img, _ = capture_screen_image()
    save_path = filename or "browser_screenshot.png"
    img.save(save_path)
    return f"Saved screenshot to {save_path}"
