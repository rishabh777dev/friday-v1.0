import os
import sys
import time
import asyncio
import logging
import win32api
import win32con
import win32clipboard
import win32gui
from livekit.agents import function_tool, RunContext

log = logging.getLogger(__name__)

def human_windows_launch(query: str) -> str:
    """
    Simulates a human opening any application on Windows:
    1. Taps Windows Key (Win)
    2. Types query into Start Menu search
    3. Presses Enter to launch top result
    """
    clean_q = query.strip()
    if not clean_q:
        return "Please specify which application to open."

    # 1. Tap Windows Key
    win32api.keybd_event(win32con.VK_LWIN, 0, 0, 0)
    time.sleep(0.02)
    win32api.keybd_event(win32con.VK_LWIN, 0, win32con.KEYEVENTF_KEYUP, 0)

    # 2. Short pause for Start Menu search bar to appear
    time.sleep(0.12)

    # 3. Paste query directly into Windows Start search (instant < 2ms)
    pasted = False
    old_clipboard = None
    try:
        win32clipboard.OpenClipboard()
        try:
            if win32clipboard.IsClipboardFormatAvailable(win32clipboard.CF_UNICODETEXT):
                old_clipboard = win32clipboard.GetClipboardData(win32clipboard.CF_UNICODETEXT)
        except Exception:
            pass
        win32clipboard.EmptyClipboard()
        win32clipboard.SetClipboardText(clean_q, win32clipboard.CF_UNICODETEXT)
        win32clipboard.CloseClipboard()

        # Send Ctrl+V
        win32api.keybd_event(win32con.VK_CONTROL, 0, 0, 0)
        win32api.keybd_event(ord('V'), 0, 0, 0)
        time.sleep(0.02)
        win32api.keybd_event(ord('V'), 0, win32con.KEYEVENTF_KEYUP, 0)
        win32api.keybd_event(win32con.VK_CONTROL, 0, win32con.KEYEVENTF_KEYUP, 0)
        pasted = True
    except Exception as e:
        log.debug(f"Clipboard paste fallback: {e}")

    if not pasted:
        # Fallback to direct key typing
        try:
            import pyautogui
            pyautogui.write(clean_q, interval=0.01)
        except Exception:
            pass

    # 4. Short pause for Windows to select the top match
    time.sleep(0.25)

    # 5. Press Enter to launch
    win32api.keybd_event(win32con.VK_RETURN, 0, 0, 0)
    time.sleep(0.02)
    win32api.keybd_event(win32con.VK_RETURN, 0, win32con.KEYEVENTF_KEYUP, 0)
    
    if pasted and old_clipboard is not None:
        try:
            time.sleep(0.1)
            win32clipboard.OpenClipboard()
            win32clipboard.EmptyClipboard()
            win32clipboard.SetClipboardText(old_clipboard, win32clipboard.CF_UNICODETEXT)
            win32clipboard.CloseClipboard()
        except Exception as e:
            log.debug(f"Clipboard restore fallback: {e}")

    return f"Opened and focused '{clean_q}' via Windows Start"

def hybrid_launch(query: str) -> str:
    from .app_launcher import launch_application_dynamically
    
    # Use subprocess.CREATE_NO_WINDOW flag concepts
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
    """Close an application or window by title keyword."""
    if not app_title:
        return "Please specify which window to close."
    
    title_kw = app_title.lower().strip()
    closed_any = False

    def _close_enum():
        nonlocal closed_any
        def enum_cb(hwnd, _):
            nonlocal closed_any
            if win32gui.IsWindowVisible(hwnd):
                title = win32gui.GetWindowText(hwnd).lower()
                if title_kw in title and "friday" not in title:
                    win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
                    closed_any = True
            return True
        win32gui.EnumWindows(enum_cb, None)

    await asyncio.to_thread(_close_enum)
    if closed_any:
        return f"Closed window matching '{app_title}'"
    return f"No active window found matching '{app_title}'"
