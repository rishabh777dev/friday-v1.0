"""
skills/system_control/uia_engine.py
High-Speed Local Windows UI Automation (UIA) Grounding & Click Engine.
Dispatches control lookups and mouse events in under 35ms without cloud vision.
"""
import time
import ctypes
from ctypes import wintypes
import logging
from typing import Optional, Dict, Any, Tuple, List
import win32gui
import win32api
import win32con
log = logging.getLogger(__name__)
logging.getLogger("comtypes").setLevel(logging.WARNING)

try:
    import uiautomation as auto
    try:
        auto.Logger.SetLogFile("")
    except Exception:
        pass
except ImportError:
    auto = None
    log.warning("uiautomation package not installed in current interpreter; falling back to vision/Win32 grounding.")

# Control types that are interactive and clickable/focusable (includes search/address bars and web docs)
if auto is not None:
    INTERACTIVE_CONTROL_TYPES = {
        auto.ControlType.ButtonControl,
        auto.ControlType.EditControl,
        auto.ControlType.ComboBoxControl,
        auto.ControlType.MenuItemControl,
        auto.ControlType.TabItemControl,
        auto.ControlType.CheckBoxControl,
        auto.ControlType.RadioButtonControl,
        auto.ControlType.HyperlinkControl,
        auto.ControlType.ListItemControl,
        auto.ControlType.TreeItemControl,
    }

    # Controls preferred when scoring ambiguous UI matches
    PRIORITY_CONTROL_TYPES = {
        auto.ControlType.EditControl,
        auto.ControlType.ComboBoxControl,
        auto.ControlType.ButtonControl,
        auto.ControlType.HyperlinkControl,
        auto.ControlType.MenuItemControl,
        auto.ControlType.TabItemControl,
    }
else:
    INTERACTIVE_CONTROL_TYPES = set()
    PRIORITY_CONTROL_TYPES = set()

# Browser processes where deep DOM traversal stalls COM; cap UIA depth/timeout & skip top chrome.
_UIA_BROWSER_EXES = frozenset({
    "chrome.exe", "msedge.exe", "opera.exe", "brave.exe",
    "firefox.exe", "vivaldi.exe", "arc.exe", "comet.exe",
})
_UIA_CHROME_KEYWORDS = (
    "tab", "address", "url", "omnibox", "bookmark", "reload",
    "refresh", "back", "forward", "new tab", "close tab",
)

# Common semantic aliases
COMMON_BUTTON_ALIASES = {
    "close": ["close", "close button", "dismiss"],
    "minimize": ["minimize", "minimize button"],
    "maximize": ["maximize", "maximize button"],
    "restore": ["restore", "restore button"],
    "send": ["send", "submit", "send button"],
    "search": ["search", "search box", "search bar", "find", "search button"],
    "address": ["address and search bar", "address bar", "url", "search or enter web address"],
    "save": ["save", "save file", "save all"],
    "cancel": ["cancel", "abort"],
    "ok": ["ok", "okay", "confirm", "accept"],
}


def _is_window_cloaked(hwnd: int) -> bool:
    cloaked = ctypes.c_int(0)
    try:
        ctypes.windll.dwmapi.DwmGetWindowAttribute(
            hwnd, 14, ctypes.byref(cloaked), ctypes.sizeof(cloaked)
        )
        return cloaked.value != 0
    except Exception:
        return False


def get_active_window_control() -> Optional[Any]:
    """Retrieves UIA WindowControl wrapper for active user window, skipping Friday HUD and cloaked windows."""
    if auto is None:
        return None
    try:
        with auto.UIAutomationInitializerInThread():
            hwnd = win32gui.GetForegroundWindow()
            title = win32gui.GetWindowText(hwnd) if hwnd else ""
            if not hwnd or "friday dynamic island" in (title or "").lower() or _is_window_cloaked(hwnd):
                found = []
                def _enum_cb(h, _):
                    if win32gui.IsWindowVisible(h) and not win32gui.IsIconic(h) and not _is_window_cloaked(h):
                        t = win32gui.GetWindowText(h) or ""
                        if t.strip() and "friday dynamic island" not in t.lower() and t != "Program Manager":
                            l, tp, r, b = win32gui.GetWindowRect(h)
                            if (r - l) > 150 and (b - tp) > 100:
                                found.append(h)
                                return False
                    return True
                try:
                    win32gui.EnumWindows(_enum_cb, None)
                except Exception:
                    pass
                if found:
                    hwnd = found[0]
            if not hwnd:
                return None
            return auto.ControlFromHandle(hwnd)
    except Exception as e:
        log.debug(f"Error getting active window control: {e}")
        return None


def get_browser_address_bar_url(hwnd: Optional[int] = None) -> str:
    """Reads the live browser address bar URL via UIA (< 40ms) without taking a screenshot."""
    if auto is None:
        return ""
    try:
        with auto.UIAutomationInitializerInThread():
            root = auto.ControlFromHandle(hwnd) if hwnd else get_active_window_control()
            if not root:
                return ""
            t0 = time.perf_counter()
            best_url = ""

            def _scan(ctrl: Any, depth: int = 0) -> bool:
                nonlocal best_url
                if depth > 12 or (time.perf_counter() - t0) > 0.12:
                    return False
                try:
                    ctype = ctrl.ControlType
                    if ctype == auto.ControlType.EditControl:
                        name_l = (ctrl.Name or "").lower()
                        aid_l = (ctrl.AutomationId or "").lower()
                        if any(k in name_l or k in aid_l for k in ("address", "url", "omnibox", "location", "search or enter")):
                            vp = ctrl.GetValuePattern()
                            val = (vp.Value or "").strip() if vp else ""
                            if val:
                                best_url = val
                                return True
                    if ctype == auto.ControlType.DocumentControl and not best_url:
                        try:
                            vp = ctrl.GetValuePattern()
                            val = (vp.Value or "").strip() if vp else ""
                            if val.startswith("http"):
                                best_url = val
                                return True
                        except Exception:
                            pass
                    for child in ctrl.GetChildren():
                        if _scan(child, depth + 1):
                            return True
                except Exception:
                    pass
                return False

            _scan(root)
            return best_url
    except Exception:
        return ""

def find_interactive_element(
    target_query: str,
    root_control: Optional[Any] = None,
    timeout: float = 0.65
) -> Optional[Any]:
    """
    Fast thread-safe UI Automation search across the active window (including browser DOMs & inputs).
    Initializes COM in worker threads and scores interactive controls above passive text labels.
    """
    if auto is None:
        return None
    t0 = time.perf_counter()
    query_clean = target_query.strip().lower()
    if not query_clean:
        return None

    is_browser = False
    try:
        from skills.system_control.window_manager import get_active_window
        active_exe = str((get_active_window() or {}).get("exe") or "").lower()
        is_browser = active_exe in _UIA_BROWSER_EXES
    except Exception:
        pass

    effective_timeout = min(timeout, 0.22) if is_browser else timeout
    max_depth = 12 if is_browser else 22
    allow_chrome = any(k in query_clean for k in _UIA_CHROME_KEYWORDS)

    # Strip common fluff words ("the", "this", "button", "icon")
    search_terms = [query_clean]
    cleaned_query = (
        query_clean.replace("the ", "")
        .replace("this ", "")
        .replace(" button", "")
        .replace(" icon", "")
        .replace(" input", "")
        .replace(" field", "")
        .strip()
    )
    if cleaned_query and cleaned_query != query_clean:
        search_terms.append(cleaned_query)

    for aliases in COMMON_BUTTON_ALIASES.values():
        if any(term == a or (len(term) >= 3 and term in a) for a in aliases for term in search_terms):
            for a in aliases:
                if a not in search_terms:
                    search_terms.append(a)
            break

    try:
        with auto.UIAutomationInitializerInThread():
            if root_control is None:
                root_control = get_active_window_control() or auto.GetRootControl()

            best_control: Optional[Any] = None
            best_score = 0
            try:
                root_rect = root_control.BoundingRectangle
            except Exception:
                root_rect = None

            chrome_cutoff_y: Optional[int] = None
            if is_browser and not allow_chrome and root_rect and root_rect.height() > 360:
                chrome_cutoff_y = int(root_rect.top) + 135

            def walker(control: Any, depth: int = 0) -> bool:
                nonlocal best_control, best_score
                if depth > max_depth or (time.perf_counter() - t0) > effective_timeout:
                    return False

                try:
                    if getattr(control, "IsOffscreen", False):
                        return False

                    ctrl_type = control.ControlType
                    if ctrl_type in INTERACTIVE_CONTROL_TYPES or ctrl_type == auto.ControlType.TextControl:
                        name = (control.Name or "").strip().lower()
                        auto_id = (control.AutomationId or "").strip().lower()
                        help_text = (getattr(control, "HelpText", "") or "").strip().lower()

                        rect = control.BoundingRectangle
                        if rect and rect.width() > 2 and rect.height() > 2:
                            cx = rect.left + rect.width() // 2
                            cy = rect.top + rect.height() // 2
                            if chrome_cutoff_y is not None and cy < chrome_cutoff_y:
                                return False
                            if root_rect and root_rect.width() > 0:
                                on_screen = (
                                    cx >= root_rect.left + 2
                                    and cx <= root_rect.right - 2
                                    and cy >= root_rect.top + 2
                                    and cy <= root_rect.bottom - 2
                                )
                            else:
                                on_screen = (cx >= 0 and cy >= 0)

                            if on_screen and (name or auto_id or help_text):
                                type_bonus = 25 if ctrl_type in PRIORITY_CONTROL_TYPES else 0
                                score = 0
                                for term in search_terms:
                                    if not term:
                                        continue
                                    if (name and term == name) or (auto_id and term == auto_id):
                                        score = max(score, 100 + type_bonus)
                                    elif (name and name.startswith(term)) or (help_text and help_text.startswith(term)):
                                        score = max(score, 80 + type_bonus)
                                    elif len(term) >= 2 and ((name and term in name) or (auto_id and term in auto_id) or (help_text and term in help_text)):
                                        score = max(score, 55 + type_bonus)

                                if score > 0 and score > best_score:
                                    best_score = score
                                    best_control = control
                                    if best_score >= 125:
                                        return True

                    for child in control.GetChildren():
                        if walker(child, depth + 1):
                            return True
                except Exception:
                    pass
                return False

            walker(root_control)
            elapsed = (time.perf_counter() - t0) * 1000
            if best_control:
                log.info(f"⚡ [UIA] Located '{best_control.Name or best_control.AutomationId}' (score={best_score}) in {elapsed:.1f}ms")
            else:
                log.debug(f"[UIA] Control '{target_query}' not found in {elapsed:.1f}ms")
            return best_control
    except Exception as e:
        log.debug(f"[UIA] find_interactive_element failed safely: {e}")
        return None


def click_control_center(control: Any) -> Tuple[bool, int, int]:
    """
    Snaps cursor and clicks at the physical center of a UIA control (COM-safe on worker threads).
    """
    if auto is None or control is None:
        return False, 0, 0
    try:
        with auto.UIAutomationInitializerInThread():
            rect = control.BoundingRectangle
            if not rect or rect.width() <= 0 or rect.height() <= 0:
                return False, 0, 0

            center_x = rect.left + rect.width() // 2
            center_y = rect.top + rect.height() // 2

            win32api.SetCursorPos((center_x, center_y))
            win32api.mouse_event(win32con.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
            win32api.mouse_event(win32con.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
            return True, center_x, center_y
    except Exception as e:
        log.error(f"Failed to click control center: {e}")
        return False, 0, 0


def find_element_bounds(description: str) -> Optional[Dict[str, Any]]:
    """
    Fast local UIA lookup returning physical center (x, y) and bounding dimensions (w, h).
    """
    if auto is None:
        return None
    try:
        with auto.UIAutomationInitializerInThread():
            control = find_interactive_element(description)
            if not control:
                return None
            rect = control.BoundingRectangle
            if not rect or rect.width() <= 0 or rect.height() <= 0:
                return None
            cx = rect.left + rect.width() // 2
            cy = rect.top + rect.height() // 2
            return {
                "found": True,
                "x": int(cx),
                "y": int(cy),
                "w": int(rect.width()),
                "h": int(rect.height()),
                "name": control.Name or control.AutomationId or description,
                "coord_space": "physical",
            }
    except Exception as e:
        log.debug(f"UIA bounds error: {e}")
        return None


def locate_and_click_control(description: str) -> Tuple[bool, str]:
    """
    Main entry point: Tries ultra-fast local UIA grounding first.
    Returns (success, message).
    """
    if auto is None:
        return False, f"Could not find UI control matching '{description}' locally."
    with auto.UIAutomationInitializerInThread():
        control = find_interactive_element(description)
        if control:
            ok, cx, cy = click_control_center(control)
            if ok:
                name = control.Name or description
                return True, f"Clicked '{name}' at ({cx}, {cy}) in milliseconds, Sir."

    return False, f"Could not find UI control matching '{description}' locally."
