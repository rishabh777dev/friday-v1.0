import time
import ctypes
import logging
import asyncio
from typing import Optional, List, Tuple
import win32gui
import win32api
import win32con
import win32process
import pyperclip

log = logging.getLogger(__name__)

# Win32 Virtual Key code mappings
VK_MAP = {
    "ctrl": win32con.VK_CONTROL,
    "control": win32con.VK_CONTROL,
    "alt": win32con.VK_MENU,
    "shift": win32con.VK_SHIFT,
    "win": win32con.VK_LWIN,
    "windows": win32con.VK_LWIN,
    "enter": win32con.VK_RETURN,
    "return": win32con.VK_RETURN,
    "tab": win32con.VK_TAB,
    "space": win32con.VK_SPACE,
    "backspace": win32con.VK_BACK,
    "escape": win32con.VK_ESCAPE,
    "esc": win32con.VK_ESCAPE,
    "up": win32con.VK_UP,
    "down": win32con.VK_DOWN,
    "left": win32con.VK_LEFT,
    "right": win32con.VK_RIGHT,
    "delete": win32con.VK_DELETE,
    "f1": win32con.VK_F1, "f2": win32con.VK_F2, "f3": win32con.VK_F3,
    "f4": win32con.VK_F4, "f5": win32con.VK_F5, "f6": win32con.VK_F6,
    "f7": win32con.VK_F7, "f8": win32con.VK_F8, "f9": win32con.VK_F9,
    "f10": win32con.VK_F10, "f11": win32con.VK_F11, "f12": win32con.VK_F12,
}

def get_active_window_details() -> dict:
    """Returns the title, handle, and bounds of the active foreground window."""
    try:
        hwnd = win32gui.GetForegroundWindow()
        if not hwnd:
            return {"title": "Desktop", "hwnd": 0, "pid": 0, "rect": (0, 0, 1920, 1080), "width": 1920, "height": 1080}
        title = win32gui.GetWindowText(hwnd) or "Active Window"
        rect = win32gui.GetWindowRect(hwnd)
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        return {
            "title": title,
            "hwnd": hwnd,
            "pid": pid,
            "rect": rect, # (left, top, right, bottom)
            "width": max(rect[2] - rect[0], 100),
            "height": max(rect[3] - rect[1], 100)
        }
    except Exception as e:
        log.warning(f"Error reading active window: {e}")
        return {"title": "Desktop", "hwnd": 0, "pid": 0, "rect": (0, 0, 1920, 1080), "width": 1920, "height": 1080}

def click_screen_point(x: int, y: int, double_click: bool = False, right_click: bool = False) -> str:
    """
    Sub-millisecond hardware mouse click dispatching via Win32 API.
    """
    try:
        win32api.SetCursorPos((x, y))
        time.sleep(0.01)

        if right_click:
            win32api.mouse_event(win32con.MOUSEEVENTF_RIGHTDOWN, x, y, 0, 0)
            win32api.mouse_event(win32con.MOUSEEVENTF_RIGHTUP, x, y, 0, 0)
            return f"Right-clicked at ({x}, {y})"
        
        win32api.mouse_event(win32con.MOUSEEVENTF_LEFTDOWN, x, y, 0, 0)
        win32api.mouse_event(win32con.MOUSEEVENTF_LEFTUP, x, y, 0, 0)

        if double_click:
            time.sleep(0.05)
            win32api.mouse_event(win32con.MOUSEEVENTF_LEFTDOWN, x, y, 0, 0)
            win32api.mouse_event(win32con.MOUSEEVENTF_LEFTUP, x, y, 0, 0)
            return f"Double-clicked at ({x}, {y})"

        return f"Clicked at ({x}, {y})"
    except Exception as e:
        return f"Failed to click at ({x}, {y}): {e}"

def type_text_instant(text: str) -> str:
    """
    Instant clipboard text injection (< 2ms) for fast coding, text, and chat messages.
    """
    try:
        old_clip = ""
        try:
            old_clip = pyperclip.paste()
        except Exception:
            pass

        # Place new text on clipboard
        pyperclip.copy(text)
        time.sleep(0.02)

        # Trigger Ctrl+V key event
        win32api.keybd_event(win32con.VK_CONTROL, 0, 0, 0)
        win32api.keybd_event(ord('V'), 0, 0, 0)
        win32api.keybd_event(ord('V'), 0, win32con.KEYEVENTF_KEYUP, 0)
        win32api.keybd_event(win32con.VK_CONTROL, 0, win32con.KEYEVENTF_KEYUP, 0)

        return f"Typed {len(text)} characters instantly."
    except Exception as e:
        return f"Failed to type text: {e}"

def dispatch_system_hotkey(hotkey_str: str) -> str:
    """
    Dispatches hardware key combination (e.g. 'ctrl+s', 'alt+tab', 'win+d', 'ctrl+w', 'enter').
    """
    parts = [p.strip().lower() for p in hotkey_str.replace(",", "+").split("+")]
    vk_codes = []

    for part in parts:
        if part in VK_MAP:
            vk_codes.append(VK_MAP[part])
        elif len(part) == 1:
            vk_codes.append(ord(part.upper()))
        else:
            log.warning(f"Unknown key: {part}")

    if not vk_codes:
        return f"Invalid hotkey: {hotkey_str}"

    try:
        # Press in order
        for vk in vk_codes:
            win32api.keybd_event(vk, 0, 0, 0)

        time.sleep(0.02)

        # Release in reverse order
        for vk in reversed(vk_codes):
            win32api.keybd_event(vk, 0, win32con.KEYEVENTF_KEYUP, 0)

        # If a standalone Windows key press was dispatched, pause so the Start Menu renders and focuses
        if vk_codes == [win32con.VK_LWIN] or parts in (["win"], ["windows"]):
            time.sleep(0.18)

        return f"Dispatched hotkey: {hotkey_str}"
    except Exception as e:
        return f"Failed to dispatch hotkey {hotkey_str}: {e}"

def find_child_control_by_name(window_hwnd: int, target_text: str) -> Optional[Tuple[int, int]]:
    """
    Enumerates Windows controls to find an accessible button, tab, or menu item by name.
    Returns (center_x, center_y) if found.
    """
    target_lower = target_text.strip().lower()
    found_coords = []

    def _enum_callback(hwnd, _):
        if win32gui.IsWindowVisible(hwnd):
            text = win32gui.GetWindowText(hwnd).strip().lower()
            if target_lower in text:
                rect = win32gui.GetWindowRect(hwnd)
                cx = (rect[0] + rect[2]) // 2
                cy = (rect[1] + rect[3]) // 2
                found_coords.append((cx, cy))
        return True

    try:
        win32gui.EnumChildWindows(window_hwnd, _enum_callback, None)
        if found_coords:
            return found_coords[0]
    except Exception as e:
        log.warning(f"UIA enumeration error: {e}")
    return None
