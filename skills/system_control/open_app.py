import os
import sys
import time
import asyncio
import logging
import win32api
import win32con
import win32clipboard
import win32gui
import win32process
import psutil
from livekit.agents import function_tool, RunContext

log = logging.getLogger(__name__)

def human_windows_launch(query: str) -> str:
    """
    Simulates a human opening any application on Windows:
    1. Taps Windows Key (Win)
    2. Types query into Start Menu search
    3. Presses Enter to launch top result
    Uses robust OS timing delays to prevent dropped keystrokes.
    """
    clean_q = query.strip()
    if not clean_q:
        return "Please specify which application to open."

    # 1. Tap Windows Key
    win32api.keybd_event(win32con.VK_LWIN, 0, 0, 0)
    time.sleep(0.02)
    win32api.keybd_event(win32con.VK_LWIN, 0, win32con.KEYEVENTF_KEYUP, 0)

    # 2. Paced pause for Windows Start Menu to render and focus search box
    time.sleep(0.18)

    # 3. Inject query using reliable SendInput / clipboard restore via input_engine
    from .input_engine import type_text_direct, dispatch_system_hotkey
    type_text_direct(clean_q)

    # 4. Paced pause for Windows Search indexing to select the top application match
    time.sleep(0.32)

    # 5. Press Enter to launch
    dispatch_system_hotkey("enter")

    return f"Opened and focused '{clean_q}' via Windows Start"

# Explicit categories for intent separation
SINGLE_INSTANCE_APPS = {
    "spotify", "whatsapp", "calculator", "settings", "slack", "discord",
    "telegram", "signal"
}
BROWSER_APPS = {
    "chrome", "google chrome", "msedge", "edge", "microsoft edge",
    "brave", "firefox", "opera", "opera gx", "opera browser", "vivaldi", "arc"
}

def hybrid_launch(query: str) -> str:
    """
    Intelligent launch router:
    - For single-instance apps (Spotify, WhatsApp, Calculator): switches to existing window if running.
    - For browsers (Chrome, Edge, Brave): launches a clean browser window instead of hijacking to background tabs.
    - Uses ShellExecute / Start Menu shortcut indexing first, with robust Start Menu typing as fallback.
    """
    from .window_manager import focus_window, list_open_windows
    from .app_launcher import launch_application_dynamically
    
    q = query.strip().lower()

    # 1. For single-instance apps: if already running, switch to it instantly (<2ms)
    if any(app in q for app in SINGLE_INSTANCE_APPS) and not any(w in q for w in ("new", "another", "fresh")):
        open_wins = list_open_windows(include_minimized=True)
        for w in open_wins:
            if q in w["title"].lower() or q in w["exe"].lower():
                res = focus_window(query)
                if "Focused" in res:
                    return f"Switched to already running '{w['title']}'."

    # 2. Dynamic launch via ShellExecute / Start Menu Index (handles browsers & new instances cleanly)
    # Disable handle inheritance so launched apps don't print logs into Friday's terminal
    import ctypes
    try:
        HANDLE_FLAG_INHERIT = 1
        kernel32 = ctypes.windll.kernel32
        kernel32.SetHandleInformation(kernel32.GetStdHandle(-11), HANDLE_FLAG_INHERIT, 0)
        kernel32.SetHandleInformation(kernel32.GetStdHandle(-12), HANDLE_FLAG_INHERIT, 0)
    except Exception:
        pass
        
    success, msg = launch_application_dynamically(query)
    if success:
        return msg
        
    # 3. Fallback: Paced Windows Start Menu Search
    return human_windows_launch(query)

@function_tool()
async def open_app(context: RunContext, app_title: str) -> str:
    """
    Simulates a human: Taps Windows key, types the application/software name, and presses Enter.
    Works for ANY application, tool, PWA, or software on Windows without hardcoding.
    """
    name = (app_title or "").strip()
    if not name:
        return "Please specify which application to open."

    return await asyncio.to_thread(hybrid_launch, name)

@function_tool()
async def close_app(context: RunContext, app_title: str) -> str:
    """Close an application or window by title keyword or owning process name."""
    if not app_title:
        return "Please specify which window to close."
    
    from .window_manager import close_window
    res = await asyncio.to_thread(close_window, app_title)
    return res
