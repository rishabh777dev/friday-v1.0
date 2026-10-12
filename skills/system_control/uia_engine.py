"""
skills/system_control/uia_engine.py
High-Speed Local Windows UI Automation (UIA) Grounding & Click Engine.
Dispatches control lookups and mouse events in under 35ms without cloud vision.
"""
import time
import logging
from typing import Optional, Dict, Any, Tuple, List
import win32gui
import win32api
import win32con
import uiautomation as auto

log = logging.getLogger(__name__)

# Control types that are interactive and clickable
INTERACTIVE_CONTROL_TYPES = {
    auto.ControlType.ButtonControl,
    auto.ControlType.MenuItemControl,
    auto.ControlType.TabItemControl,
    auto.ControlType.CheckBoxControl,
    auto.ControlType.RadioButtonControl,
    auto.ControlType.HyperlinkControl,
    auto.ControlType.ListItemControl,
    auto.ControlType.TreeItemControl,
}

# Common semantic aliases
COMMON_BUTTON_ALIASES = {
    "close": ["close", "close button", "dismiss"],
    "minimize": ["minimize", "minimize button"],
    "maximize": ["maximize", "maximize button"],
    "restore": ["restore", "restore button"],
    "send": ["send", "submit", "send button"],
    "search": ["search", "find", "search button"],
    "save": ["save", "save file", "save all"],
    "cancel": ["cancel", "abort"],
    "ok": ["ok", "okay", "confirm", "accept"],
}

def get_active_window_control() -> Optional[auto.WindowControl]:
    """Retrieves the UIA WindowControl wrapper for the active foreground window."""
    try:
        hwnd = win32gui.GetForegroundWindow()
        if not hwnd:
            return None
        return auto.ControlFromHandle(hwnd)
    except Exception as e:
        log.debug(f"Error getting active window control: {e}")
        return None

def find_interactive_element(
    target_query: str,
    root_control: Optional[auto.Control] = None,
    timeout: float = 0.5
) -> Optional[auto.Control]:
    """
    Sub-30ms in-memory search across the active window's UI Automation tree.
    Matches Name, AutomationId, or HelpText against target_query.
    """
    t0 = time.perf_counter()
    if root_control is None:
        root_control = get_active_window_control() or auto.GetRootControl()

    query_clean = target_query.strip().lower()
    
    # Strip common fluff words ("the", "this", "button", "icon")
    search_terms = [query_clean]
    cleaned_query = query_clean.replace("the ", "").replace("this ", "").replace(" button", "").replace(" icon", "").strip()
    if cleaned_query and cleaned_query != query_clean:
        search_terms.append(cleaned_query)

    # Check common aliases
    for alias_key, aliases in COMMON_BUTTON_ALIASES.items():
        if any(term in aliases for term in search_terms):
            search_terms.extend(aliases)
            break

    found_control: Optional[auto.Control] = None

    def walker(control: auto.Control, depth: int = 0) -> bool:
        nonlocal found_control
        if depth > 10 or (time.perf_counter() - t0) > timeout:
            return False

        try:
            ctrl_type = control.ControlType
            name = (control.Name or "").strip().lower()
            auto_id = (control.AutomationId or "").strip().lower()

            if ctrl_type in INTERACTIVE_CONTROL_TYPES or ctrl_type == auto.ControlType.TextControl:
                rect = control.BoundingRectangle
                # Must be a visible bounding box
                if rect and rect.width() > 0 and rect.height() > 0:
                    for term in search_terms:
                        if term == name or term in name or term == auto_id or term in auto_id:
                            found_control = control
                            return True

            for child in control.GetChildren():
                if walker(child, depth + 1):
                    return True
        except Exception:
            pass
        return False

    walker(root_control)
    elapsed = (time.perf_counter() - t0) * 1000
    if found_control:
        log.info(f"⚡ [UIA] Located control '{found_control.Name}' in {elapsed:.1f}ms")
    else:
        log.debug(f"[UIA] Control '{target_query}' not found in {elapsed:.1f}ms")

    return found_control

def click_control_center(control: auto.Control) -> Tuple[bool, int, int]:
    """
    Snaps cursor and clicks at the physical center of a UIA control.
    """
    try:
        rect = control.BoundingRectangle
        if not rect or rect.width() <= 0 or rect.height() <= 0:
            return False, 0, 0

        center_x = rect.left + rect.width() // 2
        center_y = rect.top + rect.height() // 2

        # Hardware-level mouse click via Win32 (< 2ms)
        win32api.SetCursorPos((center_x, center_y))
        win32api.mouse_event(win32con.MOUSEEVENTF_LEFTDOWN, center_x, center_y, 0, 0)
        win32api.mouse_event(win32con.MOUSEEVENTF_LEFTUP, center_x, center_y, 0, 0)
        return True, center_x, center_y
    except Exception as e:
        log.error(f"Failed to click control center: {e}")
        return False, 0, 0

def locate_and_click_control(description: str) -> Tuple[bool, str]:
    """
    Main entry point: Tries ultra-fast local UIA grounding first (< 30ms).
    Returns (success, message).
    """
    control = find_interactive_element(description)
    if control:
        ok, cx, cy = click_control_center(control)
        if ok:
            name = control.Name or description
            return True, f"Clicked '{name}' at ({cx}, {cy}) in milliseconds, Sir."
    
    return False, f"Could not find UI control matching '{description}' locally."
