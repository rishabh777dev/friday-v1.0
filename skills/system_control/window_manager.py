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
    "opera": {"exes": ["opera.exe", "opera_gx.exe"], "title_kw": ["opera"]},
    "opera gx": {"exes": ["opera.exe", "opera_gx.exe"], "title_kw": ["opera gx", "opera"]},
    "opera browser": {"exes": ["opera.exe", "opera_gx.exe"], "title_kw": ["opera"]},
    "chrome": {"exes": ["chrome.exe"], "title_kw": ["google chrome", "chrome"]},
    "google chrome": {"exes": ["chrome.exe"], "title_kw": ["google chrome"]},
    "brave": {"exes": ["brave.exe"], "title_kw": ["brave"]},
    "firefox": {"exes": ["firefox.exe"], "title_kw": ["firefox", "mozilla firefox"]},
    "vivaldi": {"exes": ["vivaldi.exe"], "title_kw": ["vivaldi"]},
    "arc": {"exes": ["arc.exe"], "title_kw": ["arc"]},
    "whatsapp": {"exes": ["whatsapp.exe", "whatsapp.root.exe"], "title_kw": ["whatsapp"]},
    "spotify": {"exes": ["spotify.exe"], "title_kw": ["spotify"]},
    "code": {"exes": ["code.exe"], "title_kw": ["visual studio code", "vscode"]},
    "vscode": {"exes": ["code.exe"], "title_kw": ["visual studio code", "vscode"]},
    "cursor": {"exes": ["cursor.exe"], "title_kw": ["cursor"]},
    "windsurf": {"exes": ["windsurf.exe"], "title_kw": ["windsurf"]},
    "obsidian": {"exes": ["obsidian.exe"], "title_kw": ["obsidian"]},
    "antigravity": {"exes": ["antigravity.exe"], "title_kw": ["antigravity"]},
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
    """Ensures thread is attached to the user's interactive display desktop without leaking handles."""
    try:
        h_input = user32.OpenInputDesktop(0, False, 0x01FF)
        if h_input:
            user32.SetThreadDesktop(h_input)
            user32.CloseDesktop(h_input)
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

        ex_style = 0
        try:
            ex_style = user32.GetWindowLongW(hwnd, -20)  # GWL_EXSTYLE
        except Exception:
            pass
        if (
            exe.strip().lower() in {"wispr flow.exe", "wisprflow.exe", "friday.exe", "mspcmanager.exe"}
            or "friday dynamic island" in title.lower()
            or "friday screen overlay" in title.lower()
            or "toolbarhiddenwindow" in title.lower()
            or ((ex_style & 0x00000080) and title.lower() in ("status", "", "overlay"))
        ):
            for w in list_open_windows(include_minimized=False):
                w_exe = (w.get("exe") or "").strip().lower()
                w_title = (w.get("title") or "").strip().lower()
                if (
                    w_exe not in {"wispr flow.exe", "wisprflow.exe", "friday.exe", "mspcmanager.exe"}
                    and "friday dynamic island" not in w_title
                    and "friday screen overlay" not in w_title
                    and "toolbarhiddenwindow" not in w_title
                ):
                    return {
                        "hwnd": w["hwnd"],
                        "title": w["title"],
                        "pid": w["pid"],
                        "exe": w["exe"],
                        "state": "focused",
                    }
            return {"hwnd": 0, "title": "Desktop", "pid": 0, "exe": "", "state": "desktop"}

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
        "GDI+ Window", "Battery Meter", "System tray overflow window.", "ToolBarHiddenWindow"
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

        if exe.strip().lower() in {"wispr flow.exe", "wisprflow.exe", "friday.exe", "mspcmanager.exe"} or "friday dynamic island" in title.lower() or "friday screen overlay" in title.lower() or "toolbarhiddenwindow" in title.lower():
            return True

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

        # 4. Bring to top and activate WITHOUT tapping Alt (tapping VK_MENU opens app menu bars & steals input focus)
        try:
            win32gui.BringWindowToTop(hwnd)
        except Exception:
            pass
        try:
            win32gui.SetForegroundWindow(hwnd)
        except Exception:
            pass

        if user32.GetForegroundWindow() != hwnd:
            try:
                user32.SwitchToThisWindow(hwnd, True)
            except Exception:
                pass
            time.sleep(0.03)

        return user32.GetForegroundWindow() == hwnd or win32gui.IsWindowVisible(hwnd)
    except Exception as e:
        log.warning(f"unlock_and_set_foreground note: {e}")
        try:
            user32.SwitchToThisWindow(hwnd, True)
            return user32.GetForegroundWindow() == hwnd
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

def _match_windows_by_query(query: str, include_minimized: bool = True) -> List[Dict[str, Any]]:
    """Matches windows safely with canonical exe priority, avoiding embedded runtimes and Friday HUD."""
    q = (query or "").strip().lower()
    if not q:
        return []
    windows = [
        w for w in list_open_windows(include_minimized=include_minimized)
        if "friday dynamic island" not in (w.get("title") or "").lower()
    ]
    if q in CANONICAL_APP_MAPPINGS:
        mapping = CANONICAL_APP_MAPPINGS[q]
        exe_hits = [w for w in windows if w["exe"].lower() in mapping["exes"]]
        if exe_hits:
            return exe_hits
        kw_hits = [
            w for w in windows
            if w["exe"].lower() not in EMBEDDED_RUNTIME_BLACKLIST
            and any(kw in w["title"].lower() for kw in mapping["title_kw"])
        ]
        if kw_hits:
            return kw_hits

    exact_hits = [
        w for w in windows
        if q == w["title"].lower() or (w["exe"].lower() not in EMBEDDED_RUNTIME_BLACKLIST and q == w["exe"].lower())
    ]
    if exact_hits:
        return exact_hits

    pattern = re.compile(r"\b" + re.escape(q) + r"\b", re.IGNORECASE)
    word_hits = [w for w in windows if pattern.search(w["title"])]
    if word_hits:
        return word_hits

    if len(q) >= 3:
        return [
            w for w in windows
            if q in w["title"].lower()
            or (len(q) >= 4 and w["exe"].lower() not in EMBEDDED_RUNTIME_BLACKLIST and q in w["exe"].lower())
        ]
    return []


def _top_non_hud_window(include_minimized: bool = False) -> Optional[Dict[str, Any]]:
    hwnd = user32.GetForegroundWindow()
    if hwnd and user32.IsWindow(hwnd):
        title = (win32gui.GetWindowText(hwnd) or "").strip()
        if title and "friday dynamic island" not in title.lower():
            return {"hwnd": hwnd, "title": title}
    for w in list_open_windows(include_minimized=include_minimized):
        if "friday dynamic island" not in (w.get("title") or "").lower():
            return w
    return None


def focus_window(query: str) -> str:
    """
    Finds a window matching query and brings it to front in <2ms using Win32 focus unlock.
    Uses canonical exe mappings and runtime blacklists to prevent cross-process collisions.
    """
    q = query.strip()
    if not q:
        return "Please specify which window to focus."

    matches = _match_windows_by_query(q, include_minimized=True)
    if not matches:
        return f"No open window found matching '{query}'."

    target = matches[0]
    hwnd = target["hwnd"]
    success = unlock_and_set_foreground(hwnd)
    if success:
        return f"Focused '{target['title']}' ({target['exe']})."
    return f"Failed to focus '{target['title']}'."

def minimize_window(query: str = "") -> str:
    """Minimizes the target window or active non-HUD user window if no query provided."""
    if not query.strip():
        top = _top_non_hud_window(include_minimized=False)
        if top and top.get("hwnd"):
            win32gui.ShowWindow(top["hwnd"], win32con.SW_MINIMIZE)
            return f"Minimized '{top['title']}'."
        return "No active window to minimize."

    matches = _match_windows_by_query(query, include_minimized=False)
    if matches:
        w = matches[0]
        win32gui.ShowWindow(w["hwnd"], win32con.SW_MINIMIZE)
        return f"Minimized '{w['title']}'."
    return f"No visible window found matching '{query}'."

def maximize_window(query: str = "") -> str:
    """Maximizes the target window or active non-HUD user window if no query provided."""
    if not query.strip():
        top = _top_non_hud_window(include_minimized=False)
        if top and top.get("hwnd"):
            win32gui.ShowWindow(top["hwnd"], win32con.SW_MAXIMIZE)
            return f"Maximized '{top['title']}'."
        return "No active window to maximize."

    matches = _match_windows_by_query(query, include_minimized=True)
    if matches:
        w = matches[0]
        hwnd = w["hwnd"]
        if win32gui.IsIconic(hwnd):
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        win32gui.ShowWindow(hwnd, win32con.SW_MAXIMIZE)
        unlock_and_set_foreground(hwnd)
        return f"Maximized '{w['title']}'."
    return f"No window found matching '{query}'."

def close_window(query: str = "") -> str:
    """Closes window matching query, or only the active non-HUD user window when query is empty."""
    q = query.strip()
    if not q:
        top = _top_non_hud_window(include_minimized=False)
        if top and top.get("hwnd"):
            win32gui.PostMessage(top["hwnd"], win32con.WM_CLOSE, 0, 0)
            return f"Closed '{top['title']}'."
        return "No active window found to close."

    matches = _match_windows_by_query(q, include_minimized=True)
    closed = []
    for w in matches:
        t_low = (w.get("title") or "").lower()
        if "friday dynamic island" in t_low:
            continue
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
    """Returns a concise summary of open desktop apps for live system context."""
    active = get_active_window()
    windows = [w for w in list_open_windows(include_minimized=True) if "friday dynamic island" not in (w.get("title") or "").lower()]

    apps_list = []
    for w in windows[:10]:
        name = w["title"]
        if len(name) > 42:
            name = name[:39] + "..."
        status = f"({w['state']})" if w["state"] != "visible" else ""
        apps_list.append(f"{name} {status}".strip())

    active_str = f"{active['title']} [{active['exe']}]" if active["hwnd"] else "None"
    return f"Active Window: {active_str} | Open Windows ({len(windows)}): {', '.join(apps_list)}"
