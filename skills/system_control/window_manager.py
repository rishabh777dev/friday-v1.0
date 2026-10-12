import time
import logging
import ctypes
from ctypes import wintypes
from typing import Dict, Any, List, Optional
import win32gui
import win32con
import win32process
import win32api
import psutil

import re

log = logging.getLogger(__name__)

# Blacklist helper runtimes that should never be matched by process name alone
EMBEDDED_RUNTIME_BLACKLIST = {
    "msedgewebview2.exe",
    "cefsharp.browsersubprocess.exe",
    "crashpad_handler.exe",
    "chrome_proxy.exe",
}

# Canonical app mapping: app name -> allowed exes and title keywords
CANONICAL_APP_MAPPINGS = {
    "edge": {"exes": ["msedge.exe"], "title_kw": ["microsoft edge"]},
    "msedge": {"exes": ["msedge.exe"], "title_kw": ["microsoft edge"]},
    "microsoft edge": {"exes": ["msedge.exe"], "title_kw": ["microsoft edge"]},
    "chrome": {"exes": ["chrome.exe"], "title_kw": ["google chrome", "chrome"]},
    "google chrome": {"exes": ["chrome.exe"], "title_kw": ["google chrome"]},
    "brave": {"exes": ["brave.exe"], "title_kw": ["brave"]},
    "firefox": {"exes": ["firefox.exe"], "title_kw": ["firefox", "mozilla firefox"]},
    "whatsapp": {"exes": ["whatsapp.exe"], "title_kw": ["whatsapp"]},
    "spotify": {"exes": ["spotify.exe"], "title_kw": ["spotify"]},
    "code": {"exes": ["code.exe"], "title_kw": ["visual studio code", "vscode"]},
    "vscode": {"exes": ["code.exe"], "title_kw": ["visual studio code", "vscode"]},
    "terminal": {"exes": ["windowsterminal.exe", "wt.exe", "cmd.exe", "powershell.exe"], "title_kw": ["terminal", "powershell", "cmd"]},
    "powershell": {"exes": ["powershell.exe", "pwsh.exe"], "title_kw": ["powershell"]},
    "cmd": {"exes": ["cmd.exe"], "title_kw": ["command prompt", "cmd.exe"]},
    "calculator": {"exes": ["calculatorapp.exe", "calc.exe"], "title_kw": ["calculator"]},
    "settings": {"exes": ["systemsettings.exe"], "title_kw": ["settings"]},
    "explorer": {"exes": ["explorer.exe"], "title_kw": ["file explorer", "this pc"]},
    "notepad": {"exes": ["notepad.exe"], "title_kw": ["notepad"]},
}

user32 = ctypes.windll.user32
WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

def _ensure_input_desktop():
    """Ensures thread is attached to the user's interactive display desktop."""
    try:
        h_input = user32.OpenInputDesktop(0, False, 0x01FF)
        if h_input:
            user32.SetThreadDesktop(h_input)
            return h_input
    except Exception as e:
        log.debug(f"Input desktop note: {e}")
    return None

def get_active_window() -> Dict[str, Any]:
    """Returns information about the currently focused top-level window."""
    _ensure_input_desktop()
    try:
        hwnd = user32.GetForegroundWindow()
        if not hwnd or not user32.IsWindow(hwnd):
            return {"hwnd": 0, "title": "Desktop / None", "pid": 0, "exe": "", "state": "unknown"}
        
        length = user32.GetWindowTextLengthW(hwnd)
        title = ""
        if length > 0:
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            title = buf.value.replace("\u200b", "").replace("\ufeff", "").strip()

        pid = ctypes.c_ulong(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        exe = ""
        try:
            if pid.value:
                exe = psutil.Process(pid.value).name()
        except Exception:
            pass
            
        return {
            "hwnd": hwnd,
            "title": title or exe or "Untitled Window",
            "pid": pid.value,
            "exe": exe,
            "state": "focused"
        }
    except Exception as e:
        log.error(f"Error getting active window: {e}")
        return {"hwnd": 0, "title": "Unknown", "pid": 0, "exe": "", "state": "error"}

def list_open_windows(include_minimized: bool = True) -> List[Dict[str, Any]]:
    """
    Sub-millisecond enumeration of all visible and accessible top-level windows.
    Filters out background tooltips and empty ghost surfaces.
    """
    h_desktop = _ensure_input_desktop()
    active_hwnd = user32.GetForegroundWindow()
    windows: List[Dict[str, Any]] = []

    ignore_titles = {
        "Program Manager", "Default IME", "MSCTFIME UI", "Windows Input Experience",
        "GDI+ Window", "Battery Meter", "System tray overflow window."
    }

    def enum_handler(hwnd, _):
        if not user32.IsWindow(hwnd) or not user32.IsWindowVisible(hwnd):
            return True
            
        length = user32.GetWindowTextLengthW(hwnd)
        if length == 0:
            return True
            
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value.replace("\u200b", "").replace("\ufeff", "").strip()
        
        if not title or any(ig in title for ig in ignore_titles):
            return True

        # Check cloaked windows (Windows 10/11 virtual desktops/UWP apps)
        cloaked = ctypes.c_int(0)
        try:
            ctypes.windll.dwmapi.DwmGetWindowAttribute(
                hwnd, 14, ctypes.byref(cloaked), ctypes.sizeof(cloaked)
            )
            if cloaked.value != 0:
                return True
        except Exception:
            pass

        is_minimized = user32.IsIconic(hwnd) != 0
        if is_minimized and not include_minimized:
            return True

        pid = ctypes.c_ulong(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        exe = ""
        try:
            if pid.value:
                exe = psutil.Process(pid.value).name()
        except Exception:
            pass

        state = "focused" if hwnd == active_hwnd else ("minimized" if is_minimized else "visible")

        windows.append({
            "hwnd": hwnd,
            "title": title,
            "pid": pid.value,
            "exe": exe,
            "state": state
        })
        return True

    cb = WNDENUMPROC(enum_handler)
    try:
        if h_desktop:
            user32.EnumDesktopWindows(h_desktop, cb, 0)
        else:
            user32.EnumWindows(cb, 0)
    except Exception as e:
        log.error(f"Error enumerating windows: {e}")

    return windows

def unlock_and_set_foreground(hwnd: int) -> bool:
    """
    Bulletproof Win32 focus unlock sequence.
    Attaches caller thread input to the foreground window thread and target window thread,
    unlocks foreground lock via LSFW_UNLOCK, restores minimized windows, sends simulated
    Alt key tap, and brings the window to top without triggering Win32 Error 5 ('Access is denied.').
    """
    if not hwnd or not user32.IsWindow(hwnd):
        return False

    kernel32 = ctypes.windll.kernel32
    our_tid = kernel32.GetCurrentThreadId()
    fore_hwnd = user32.GetForegroundWindow()
    fore_tid = user32.GetWindowThreadProcessId(fore_hwnd, None) if (fore_hwnd and user32.IsWindow(fore_hwnd)) else 0
    target_tid = user32.GetWindowThreadProcessId(hwnd, None)

    attached_fore = False
    attached_target = False

    try:
        # 1. Attach input threads if different
        if fore_tid and fore_tid != our_tid:
            attached_fore = bool(user32.AttachThreadInput(our_tid, fore_tid, True))
        if target_tid and target_tid != our_tid:
            attached_target = bool(user32.AttachThreadInput(our_tid, target_tid, True))

        # 2. Unlock foreground lock
        try:
            user32.LockSetForegroundWindow(2)  # LSFW_UNLOCK = 2
            user32.AllowSetForegroundWindow(-1)  # ASFW_ANY = -1
        except Exception:
            pass

        # 3. If window is minimized / iconic, restore it
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, win32con.SW_RESTORE)
        else:
            user32.ShowWindow(hwnd, win32con.SW_SHOW)

        # 4. Tap Alt key to reset Windows focus-stealing timer
        win32api.keybd_event(win32con.VK_MENU, 0, 0, 0)
        win32api.keybd_event(win32con.VK_MENU, 0, win32con.KEYEVENTF_KEYUP, 0)

        # 5. Bring to top, activate, and switch
        win32gui.BringWindowToTop(hwnd)
        win32gui.SetForegroundWindow(hwnd)
        user32.SwitchToThisWindow(hwnd, True)
        return True
    except Exception as e:
        log.warning(f"unlock_and_set_foreground note: {e}")
        try:
            user32.SwitchToThisWindow(hwnd, True)
            return True
        except Exception:
            return False
    finally:
        # Guarantee input queue detachment
        if attached_fore and fore_tid:
            try:
                user32.AttachThreadInput(our_tid, fore_tid, False)
            except Exception:
                pass
        if attached_target and target_tid:
            try:
                user32.AttachThreadInput(our_tid, target_tid, False)
            except Exception:
                pass

def focus_window(query: str) -> str:
    """
    Finds a window matching query and brings it to front in <2ms using bulletproof Win32 unlock.
    Uses canonical mappings and runtime blacklists to prevent cross-process collisions
    (e.g., prevents 'edge' from matching WhatsApp's msedgewebview2.exe).
    """
    q = query.strip().lower()
    if not q:
        return "Please specify which window to focus."

    windows = list_open_windows(include_minimized=True)
    target = None

    # Tier 1: Canonical App Mapping
    if q in CANONICAL_APP_MAPPINGS:
        mapping = CANONICAL_APP_MAPPINGS[q]
        for w in windows:
            exe_lower = w["exe"].lower()
            title_lower = w["title"].lower()
            if exe_lower in mapping["exes"] or any(kw in title_lower for kw in mapping["title_kw"]):
                target = w
                break

    # Tier 2: Exact Match on Title or Exe (excluding blacklisted runtimes)
    if not target:
        for w in windows:
            title_lower = w["title"].lower()
            exe_lower = w["exe"].lower()
            if q == title_lower:
                target = w
                break
            if exe_lower not in EMBEDDED_RUNTIME_BLACKLIST and q == exe_lower:
                target = w
                break

    # Tier 3: Word boundary match on Title
    if not target:
        pattern = re.compile(r"\b" + re.escape(q) + r"\b", re.IGNORECASE)
        for w in windows:
            if pattern.search(w["title"]):
                target = w
                break

    # Tier 4: Substring match on Title (if query >= 3 chars) or non-blacklisted Exe (if query >= 4 chars)
    if not target and len(q) >= 3:
        for w in windows:
            if q in w["title"].lower():
                target = w
                break
            if len(q) >= 4 and w["exe"].lower() not in EMBEDDED_RUNTIME_BLACKLIST and q in w["exe"].lower():
                target = w
                break

    if not target:
        return f"No open window found matching '{query}'."

    hwnd = target["hwnd"]
    success = unlock_and_set_foreground(hwnd)
    if success:
        return f"Focused '{target['title']}' ({target['exe']})."
    else:
        return f"Failed to focus '{target['title']}'."

def minimize_window(query: str = "") -> str:
    """Minimizes the target window or active window if no query provided."""
    if not query.strip():
        hwnd = win32gui.GetForegroundWindow()
        if hwnd:
            win32gui.ShowWindow(hwnd, win32con.SW_MINIMIZE)
            return "Active window minimized."
        return "No active window to minimize."

    windows = list_open_windows(include_minimized=False)
    q = query.strip().lower()
    for w in windows:
        if q in w["title"].lower() or q in w["exe"].lower():
            win32gui.ShowWindow(w["hwnd"], win32con.SW_MINIMIZE)
            return f"Minimized '{w['title']}'."
    return f"No visible window found matching '{query}'."

def maximize_window(query: str = "") -> str:
    """Maximizes the target window or active window if no query provided."""
    if not query.strip():
        hwnd = win32gui.GetForegroundWindow()
        if hwnd:
            win32gui.ShowWindow(hwnd, win32con.SW_MAXIMIZE)
            return "Active window maximized."
        return "No active window to maximize."

    windows = list_open_windows(include_minimized=True)
    q = query.strip().lower()
    for w in windows:
        if q in w["title"].lower() or q in w["exe"].lower():
            hwnd = w["hwnd"]
            if win32gui.IsIconic(hwnd):
                win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
            win32gui.ShowWindow(hwnd, win32con.SW_MAXIMIZE)
            user32.SwitchToThisWindow(hwnd, True)
            return f"Maximized '{w['title']}'."
    return f"No window found matching '{query}'."

def close_window(query: str) -> str:
    """Closes window matching query."""
    q = query.strip().lower()
    if not q:
        return "Please specify which window to close."

    windows = list_open_windows(include_minimized=True)
    closed = []
    for w in windows:
        if (q in w["title"].lower() or q in w["exe"].lower()) and "friday" not in w["title"].lower():
            win32gui.PostMessage(w["hwnd"], win32con.WM_CLOSE, 0, 0)
            closed.append(w["title"])

    if closed:
        return f"Closed {len(closed)} window(s): {', '.join(closed[:2])}."
    return f"No active window found matching '{query}'."

def execute_gesture(gesture: str) -> str:
    """
    Executes standard Windows multi-tasking shortcuts and trackpad gestures.
    Supported: alt_tab, task_view, show_desktop, snap_left, snap_right
    """
    g = gesture.strip().lower()
    try:
        if g in ("alt_tab", "switch_app", "alt-tab"):
            win32api.keybd_event(win32con.VK_MENU, 0, 0, 0)
            win32api.keybd_event(win32con.VK_TAB, 0, 0, 0)
            time.sleep(0.04)
            win32api.keybd_event(win32con.VK_TAB, 0, win32con.KEYEVENTF_KEYUP, 0)
            win32api.keybd_event(win32con.VK_MENU, 0, win32con.KEYEVENTF_KEYUP, 0)
            return "Executed Alt+Tab switch."

        elif g in ("task_view", "overview", "three_finger_up", "show_all"):
            win32api.keybd_event(win32con.VK_LWIN, 0, 0, 0)
            win32api.keybd_event(win32con.VK_TAB, 0, 0, 0)
            time.sleep(0.04)
            win32api.keybd_event(win32con.VK_TAB, 0, win32con.KEYEVENTF_KEYUP, 0)
            win32api.keybd_event(win32con.VK_LWIN, 0, win32con.KEYEVENTF_KEYUP, 0)
            return "Opened Task View (all open windows)."

        elif g in ("show_desktop", "desktop", "minimize_all", "three_finger_down"):
            win32api.keybd_event(win32con.VK_LWIN, 0, 0, 0)
            win32api.keybd_event(ord('D'), 0, 0, 0)
            time.sleep(0.04)
            win32api.keybd_event(ord('D'), 0, win32con.KEYEVENTF_KEYUP, 0)
            win32api.keybd_event(win32con.VK_LWIN, 0, win32con.KEYEVENTF_KEYUP, 0)
            return "Toggled Desktop view."

        elif g in ("snap_left", "tile_left"):
            win32api.keybd_event(win32con.VK_LWIN, 0, 0, 0)
            win32api.keybd_event(win32con.VK_LEFT, 0, 0, 0)
            time.sleep(0.04)
            win32api.keybd_event(win32con.VK_LEFT, 0, win32con.KEYEVENTF_KEYUP, 0)
            win32api.keybd_event(win32con.VK_LWIN, 0, win32con.KEYEVENTF_KEYUP, 0)
            return "Snapped active window to left."

        elif g in ("snap_right", "tile_right"):
            win32api.keybd_event(win32con.VK_LWIN, 0, 0, 0)
            win32api.keybd_event(win32con.VK_RIGHT, 0, 0, 0)
            time.sleep(0.04)
            win32api.keybd_event(win32con.VK_RIGHT, 0, win32con.KEYEVENTF_KEYUP, 0)
            win32api.keybd_event(win32con.VK_LWIN, 0, win32con.KEYEVENTF_KEYUP, 0)
            return "Snapped active window to right."

        else:
            return f"Unknown gesture '{gesture}'. Available: alt_tab, task_view, show_desktop, snap_left, snap_right."
    except Exception as e:
        log.error(f"Gesture execution error for {gesture}: {e}")
        return f"Gesture failed: {e}"

def get_window_summary_text() -> str:
    """Returns a concise 1-line summary of open desktop apps for dynamic system context."""
    active = get_active_window()
    windows = list_open_windows(include_minimized=True)
    
    apps_list = []
    for w in windows[:8]:
        name = w['title']
        if len(name) > 25:
            name = name[:22] + "..."
        status = f"({w['state']})" if w['state'] != 'visible' else ""
        apps_list.append(f"{name} {status}".strip())
        
    active_str = f"{active['title']} [{active['exe']}]" if active['hwnd'] else "None"
    return f"Active Window: {active_str} | Open Windows ({len(windows)}): {', '.join(apps_list)}"
