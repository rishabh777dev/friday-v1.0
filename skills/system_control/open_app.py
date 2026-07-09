# friday/skills/system_control/open_app.py
import os
import sys
import asyncio
import subprocess
import logging
from typing import Optional

# LiveKit tool decorator
from livekit.agents import function_tool, RunContext

# Optional Windows/window helpers
try:
    import pygetwindow as gw  # Window focusing
except Exception:
    gw = None

try:
    import win32gui, win32con  # Closing windows
except Exception:
    win32gui = None
    win32con = None

# Optional keyboard fallback (Win key search)
try:
    import pyautogui
except Exception:
    pyautogui = None

logging.basicConfig(level=logging.INFO)
log = logging.getLogger(__name__)

IS_WINDOWS = os.name == "nt"

# Friendly names → commands/targets
# add/update paths for your machine as needed
APP_MAPPINGS = {
    "notepad": "notepad",
    "calculator": "calc",
    "cmd": "cmd",
    "chrome": r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    # "brave": r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe",
    # "edge": r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    # common protocols / shortcuts
    "spotify": "spotify:",                 # opens the installed Spotify app
    "youtube": "youtube:",      # opens default browser
    "whatsapp": "whatsapp:",               # if WhatsApp desktop installed via Store
    "settings": "ms-settings:",
    "edge": "personal-2 edge:",
    "brave": "brave:",
    # Windows Settings
}

async def _focus_window(title_keyword: str, retries: int = 8, delay: float = 0.5) -> bool:
    """Try to focus a window whose title contains `title_keyword`."""
    if not gw:
        return False
    title_keyword = title_keyword.lower().strip()
    for _ in range(retries):
        await asyncio.sleep(delay)
        try:
            for w in gw.getAllWindows():
                if title_keyword and title_keyword in w.title.lower():
                    if w.isMinimized:
                        w.restore()
                    w.activate()
                    return True
        except Exception:
            pass
    return False

async def _open_with_shell(target: str) -> None:
    """Use the native OS to open something (exe/protocol/url)."""
    if IS_WINDOWS:
        # Using cmd's built-in `start` is most reliable for exe/url/protocol
        cmd = f'cmd.exe /c start "" "{target}"'
        await asyncio.create_subprocess_shell(cmd)
    elif sys.platform == "darwin":
        await asyncio.create_subprocess_exec("open", target)
    else:
        await asyncio.create_subprocess_exec("xdg-open", target)

async def _open_via_search(query: str) -> None:
    """Fallback: press Win, type, Enter (needs pyautogui & a focused desktop)."""
    if not (IS_WINDOWS and pyautogui):
        return
    # small pauses to be safe
    pyautogui.press("win")
    await asyncio.sleep(0.25)
    pyautogui.typewrite(query)
    await asyncio.sleep(0.25)
    pyautogui.press("enter")

@function_tool()
async def open_app(context: RunContext, app_title: str) -> str:
    """
    Launch a desktop app or URL. Example: "open notepad", "open calculator", "open spotify".
    """
    name = (app_title or "").strip().lower()
    if not name:
        return "Please specify which app to open."

    target = APP_MAPPINGS.get(name, None)

    try:
        launched = False

        # 1) Try direct mapping
        if target:
            log.info(f"[open_app] trying mapped target: {target}")
            try:
                await _open_with_shell(target)
                launched = True
            except Exception as e:
                log.warning(f"[open_app] mapping failed: {e}")

        # 2) Try interpreting input as URL/protocol
        if not launched and (
            "://" in name or name.endswith((".com", ".org", ".net", ".io"))
        ):
            log.info(f"[open_app] treating as URL: {name}")
            await _open_with_shell(name)
            launched = True

        # 3) Fallback: Windows search (requires pyautogui)
        if not launched and IS_WINDOWS and pyautogui:
            log.info(f"[open_app] falling back to Win search: {name}")
            # minimize console to ensure Start menu gets focus
            pyautogui.hotkey("win", "down")  # minimize
            await asyncio.sleep(0.2)
            pyautogui.press("win")
            await asyncio.sleep(0.3)
            pyautogui.typewrite(name)
            await asyncio.sleep(0.5)
            pyautogui.press("enter")
            launched = True

        if not launched:
            return f"Could not launch '{name}'. Please check mapping or installation."

        # Focus the window after a delay
        focused = await _focus_window(name, retries=12, delay=0.5)
        if focused:
            return f"Opened and focused: {app_title}"
        else:
            return f"Opened {app_title}, but focus not confirmed."

    except Exception as e:
        log.exception("open_app failed")
        return f"Failed to open '{app_title}': {e}"


@function_tool()
async def close_app(context: RunContext, window_title: str) -> str:
    """
    Close a window whose title contains the given text. Example: "close notepad"
    """
    title = (window_title or "").strip().lower()
    if not title:
        return "Please specify which app/window to close."

    if not (IS_WINDOWS and win32gui and win32con):
        return "Close not supported on this OS or dependencies missing."

    def _enum_handler(hwnd, _):
        try:
            if win32gui.IsWindowVisible(hwnd):
                if title in win32gui.GetWindowText(hwnd).lower():
                    win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
        except Exception:
            pass

    try:
        win32gui.EnumWindows(_enum_handler, None)
        return f"Close requested for windows with: {window_title}"
    except Exception as e:
        log.exception("close_app failed")
        return f"Failed to close '{window_title}': {e}"
