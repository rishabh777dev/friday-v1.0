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

def _human_close_window(app_title: str) -> str:
    if not app_title:
        return "Please specify which window to close."
    
    title_kw = app_title.lower().strip().replace("\u200b", "")
    
    alias_map = {
        "edge": ["msedge.exe", "msedge"],
        "microsoft edge": ["msedge.exe", "msedge"],
        "chrome": ["chrome.exe", "chrome"],
        "google chrome": ["chrome.exe", "chrome"],
        "browser": ["msedge.exe", "chrome.exe", "firefox.exe", "brave.exe", "opera.exe"],
        "spotify": ["spotify.exe", "spotify"],
        "code": ["code.exe", "code"],
        "vs code": ["code.exe", "code"],
        "vscode": ["code.exe", "code"],
        "notepad": ["notepad.exe", "notepad"],
        "calculator": ["calculatorapp.exe", "calc.exe", "calculator.exe"],
        "terminal": ["windowsterminal.exe", "wt.exe", "powershell.exe", "cmd.exe"],
    }
    
    matched_procs = alias_map.get(title_kw, [f"{title_kw}.exe", title_kw])
    closed_any = False
    
    import win32process
    import psutil

    def enum_cb(hwnd, _):
        nonlocal closed_any
        if win32gui.IsWindowVisible(hwnd):
            raw_title = win32gui.GetWindowText(hwnd)
            title = raw_title.lower().replace("\u200b", "").strip()
            if not title or "friday" in title:
                return True
            
            title_match = title_kw in title or any(p in title for p in matched_procs)
            proc_match = False
            
            try:
                _, pid = win32process.GetWindowThreadProcessId(hwnd)
                if pid:
                    proc_name = psutil.Process(pid).name().lower()
                    if any(p in proc_name for p in matched_procs) or title_kw in proc_name:
                        proc_match = True
            except Exception:
                pass
                
            if title_match or proc_match:
                win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
                closed_any = True
        return True

    try:
        win32gui.EnumWindows(enum_cb, None)
    except Exception as e:
        log.debug(f"EnumWindows close error: {e}")

    if closed_any:
        return f"Closed '{app_title}' window."
        
    return f"No active window found matching '{app_title}'"

@function_tool()
async def close_app(context: RunContext, app_title: str) -> str:
    """Close an application or window by title keyword or process name."""
    return await asyncio.to_thread(_human_close_window, app_title)

