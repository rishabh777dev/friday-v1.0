import time
import ctypes
from ctypes import wintypes
import logging
import asyncio
import threading
from typing import Optional, List, Tuple
import win32gui
import win32api
import win32con
import win32process
import win32clipboard

# Set Per-Monitor v2 DPI awareness so Win32, UIA, and MSS share exact physical coordinates
_USER32_DLL = ctypes.WinDLL("user32", use_last_error=True)
try:
    _USER32_DLL.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
except Exception:
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            _USER32_DLL.SetProcessDPIAware()
        except Exception:
            pass

log = logging.getLogger(__name__)
_INPUT_LOCK = threading.RLock()


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class INPUT_I(ctypes.Union):
    _fields_ = [
        ("mi", MOUSEINPUT),
        ("ki", KEYBDINPUT),
        ("hi", HARDWAREINPUT),
    ]


class INPUT(ctypes.Structure):
    _fields_ = [
        ("type", wintypes.DWORD),
        ("ii", INPUT_I),
    ]


_INPUT_KEYBOARD = 1
_KEYEVENTF_EXTENDEDKEY = 0x0001
_KEYEVENTF_KEYUP = 0x0002
_KEYEVENTF_UNICODE = 0x0004
_EXTENDED_VKS = {
    win32con.VK_LEFT, win32con.VK_RIGHT, win32con.VK_UP, win32con.VK_DOWN,
    win32con.VK_HOME, win32con.VK_END, win32con.VK_PRIOR, win32con.VK_NEXT,
    win32con.VK_INSERT, win32con.VK_DELETE, win32con.VK_LWIN, win32con.VK_RWIN,
}

_USER32_DLL.SendInput.argtypes = (wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
_USER32_DLL.SendInput.restype = wintypes.UINT


def _get_primary_screen_size() -> Tuple[int, int]:
    try:
        w = int(_USER32_DLL.GetSystemMetrics(0))
        h = int(_USER32_DLL.GetSystemMetrics(1))
        if w > 0 and h > 0:
            return w, h
    except Exception:
        pass
    return 1920, 1080


def _is_window_cloaked(hwnd: int) -> bool:
    cloaked = ctypes.c_int(0)
    try:
        ctypes.windll.dwmapi.DwmGetWindowAttribute(
            hwnd, 14, ctypes.byref(cloaked), ctypes.sizeof(cloaked)
        )
        return cloaked.value != 0
    except Exception:
        return False


def _get_visible_window_rect(hwnd: int) -> Tuple[int, int, int, int]:
    rect = wintypes.RECT()
    try:
        hr = ctypes.windll.dwmapi.DwmGetWindowAttribute(
            hwnd, 9, ctypes.byref(rect), ctypes.sizeof(rect)
        )
        if hr == 0 and (rect.right - rect.left) > 0 and (rect.bottom - rect.top) > 0:
            return (int(rect.left), int(rect.top), int(rect.right), int(rect.bottom))
    except Exception:
        pass
    return win32gui.GetWindowRect(hwnd)


def ensure_user_window_focus() -> int:
    """Ensures keyboard focus is not stranded on Friday's own overlay/HUD before typing or hotkeys."""
    try:
        hwnd = win32gui.GetForegroundWindow()
        title = (win32gui.GetWindowText(hwnd) or "").strip().lower() if hwnd else ""
        if hwnd and "friday dynamic island" not in title and title != "program manager":
            return hwnd
        from .window_manager import list_open_windows, unlock_and_set_foreground
        for w in list_open_windows(include_minimized=False):
            t_low = (w.get("title") or "").strip().lower()
            if t_low and "friday dynamic island" not in t_low:
                if unlock_and_set_foreground(w["hwnd"]):
                    time.sleep(0.04)
                    return w["hwnd"]
        return hwnd or 0
    except Exception:
        return 0


def _make_vk_input(vk: int, keyup: bool = False) -> INPUT:
    flags = _KEYEVENTF_KEYUP if keyup else 0
    if vk in _EXTENDED_VKS:
        flags |= _KEYEVENTF_EXTENDEDKEY
    return INPUT(
        type=_INPUT_KEYBOARD,
        ii=INPUT_I(ki=KEYBDINPUT(wVk=vk, wScan=0, dwFlags=flags, time=0, dwExtraInfo=0)),
    )


def _make_unicode_input(code_unit: int, keyup: bool = False) -> INPUT:
    flags = _KEYEVENTF_UNICODE | (_KEYEVENTF_KEYUP if keyup else 0)
    return INPUT(
        type=_INPUT_KEYBOARD,
        ii=INPUT_I(ki=KEYBDINPUT(wVk=0, wScan=code_unit, dwFlags=flags, time=0, dwExtraInfo=0)),
    )


def _send_input_events(events: List[INPUT]) -> Tuple[int, int]:
    if not events:
        return 0, 0
    arr = (INPUT * len(events))(*events)
    ctypes.set_last_error(0)
    sent = int(_USER32_DLL.SendInput(len(events), arr, ctypes.sizeof(INPUT)))
    err = ctypes.get_last_error() if sent != len(events) else 0
    return sent, err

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
    "home": win32con.VK_HOME,
    "end": win32con.VK_END,
    "pageup": win32con.VK_PRIOR,
    "pagedown": win32con.VK_NEXT,
    "insert": win32con.VK_INSERT,
    "slash": 0xBF,
    "/": 0xBF,
    "f1": win32con.VK_F1, "f2": win32con.VK_F2, "f3": win32con.VK_F3,
    "f4": win32con.VK_F4, "f5": win32con.VK_F5, "f6": win32con.VK_F6,
    "f7": win32con.VK_F7, "f8": win32con.VK_F8, "f9": win32con.VK_F9,
    "f10": win32con.VK_F10, "f11": win32con.VK_F11, "f12": win32con.VK_F12,
}

def get_active_window_details() -> dict:
    """Returns title, handle, and visible physical bounds of the top user window, skipping Friday HUD."""
    try:
        hwnd = win32gui.GetForegroundWindow()
        title = win32gui.GetWindowText(hwnd) if hwnd else ""
        if not hwnd or "friday dynamic island" in (title or "").lower():
            found = []
            def _enum_cb(h, _):
                if win32gui.IsWindowVisible(h) and not win32gui.IsIconic(h) and not _is_window_cloaked(h):
                    t = win32gui.GetWindowText(h) or ""
                    if t.strip() and "friday dynamic island" not in t.lower() and t != "Program Manager":
                        l, tp, r, b = _get_visible_window_rect(h)
                        if (r - l) > 150 and (b - tp) > 100:
                            found.append((h, t))
                            return False
                return True
            try:
                win32gui.EnumWindows(_enum_cb, None)
            except Exception:
                pass
            if found:
                hwnd, title = found[0]

        if not hwnd:
            sw, sh = _get_primary_screen_size()
            return {"title": "Desktop", "hwnd": 0, "pid": 0, "rect": (0, 0, sw, sh), "width": sw, "height": sh}
        title = title or win32gui.GetWindowText(hwnd) or "Active Window"
        rect = _get_visible_window_rect(hwnd)
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        return {
            "title": title,
            "hwnd": hwnd,
            "pid": pid,
            "rect": rect,
            "width": max(rect[2] - rect[0], 100),
            "height": max(rect[3] - rect[1], 100)
        }
    except Exception as e:
        log.warning(f"Error reading active window: {e}")
        sw, sh = _get_primary_screen_size()
        return {"title": "Desktop", "hwnd": 0, "pid": 0, "rect": (0, 0, sw, sh), "width": sw, "height": sh}

def glide_mouse_to(target_x: int, target_y: int, duration_ms: int = 500) -> str:
    """
    Smoothly glides the mouse cursor to (target_x, target_y) using cubic-bezier ease-in-out easing.
    Provides physical human-grade cursor presence (HeyClicky glide design).
    """
    try:
        start_x, start_y = win32api.GetCursorPos()
        steps = max(15, int(duration_ms / 20))
        delay = (duration_ms / 1000.0) / steps

        def ease_in_out(t: float) -> float:
            return 3 * (1 - t) * t * t + t * t * t if t < 0.5 else 1 - pow(-2 * t + 2, 3) / 2

        for i in range(1, steps + 1):
            t = i / steps
            e = ease_in_out(t)
            curr_x = int(start_x + (target_x - start_x) * e)
            curr_y = int(start_y + (target_y - start_y) * e)
            win32api.SetCursorPos((curr_x, curr_y))
            time.sleep(delay)

        win32api.SetCursorPos((target_x, target_y))
        return f"Glided smoothly to ({target_x}, {target_y}) in {duration_ms}ms"
    except Exception as e:
        win32api.SetCursorPos((target_x, target_y))
        return f"Fallback moved to ({target_x}, {target_y}): {e}"

def click_screen_point(x: int, y: int, double_click: bool = False, right_click: bool = False, smooth: bool = True) -> str:
    """
    Hardware mouse click dispatching via Win32 API with optional smooth glide.
    """
    with _INPUT_LOCK:
        try:
            if smooth:
                glide_mouse_to(x, y, duration_ms=450)
            else:
                win32api.SetCursorPos((x, y))
            time.sleep(0.02)

            if right_click:
                win32api.mouse_event(win32con.MOUSEEVENTF_RIGHTDOWN, 0, 0, 0, 0)
                win32api.mouse_event(win32con.MOUSEEVENTF_RIGHTUP, 0, 0, 0, 0)
                return f"Right-clicked at ({x}, {y})"

            win32api.mouse_event(win32con.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
            win32api.mouse_event(win32con.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)

            if double_click:
                time.sleep(0.06)
                win32api.mouse_event(win32con.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
                win32api.mouse_event(win32con.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
                return f"Double-clicked at ({x}, {y})"

            return f"Clicked at ({x}, {y})"
        except Exception as e:
            return f"Failed to click at ({x}, {y}): {e}"

def type_text_direct(text: str) -> str:
    """
    Direct zero-clobber Unicode text injection via Win32 SendInput.
    Leaves user's copied clipboard completely intact (VoiceOS text-injector design).
    """
    with _INPUT_LOCK:
        try:
            ensure_user_window_focus()
            normalized = text.replace("\r\n", "\n").replace("\r", "\n")

            events: List[INPUT] = []
            for ch in normalized:
                if ch == "\n":
                    events.append(_make_vk_input(win32con.VK_RETURN, keyup=False))
                    events.append(_make_vk_input(win32con.VK_RETURN, keyup=True))
                else:
                    utf16_bytes = ch.encode("utf-16-le")
                    for idx in range(0, len(utf16_bytes), 2):
                        code_unit = int.from_bytes(utf16_bytes[idx:idx + 2], "little")
                        events.append(_make_unicode_input(code_unit, keyup=False))
                    for idx in range(0, len(utf16_bytes), 2):
                        code_unit = int.from_bytes(utf16_bytes[idx:idx + 2], "little")
                        events.append(_make_unicode_input(code_unit, keyup=True))

            batch_size = 32
            total_sent = 0
            for start in range(0, len(events), batch_size):
                batch = events[start:start + batch_size]
                sent, err = _send_input_events(batch)
                if sent != len(batch):
                    log.warning(
                        f"SendInput injected {sent}/{len(batch)} events (sizeof(INPUT)={ctypes.sizeof(INPUT)}, winerr={err}); falling back to clipboard paste."
                    )
                    return type_text_instant(text)
                total_sent += sent
                if len(events) > batch_size:
                    time.sleep(0.005)

            return f"Directly typed {len(text)} characters ({total_sent} key events) with zero clipboard clobbering."
        except Exception as e:
            log.warning(f"Direct typing fallback to instant clipboard paste: {e}")
            return type_text_instant(text)

def type_text_instant(text: str) -> str:
    """
    Instant clipboard text injection via SendInput(Ctrl+V) with leak-free clipboard restoration.
    """
    with _INPUT_LOCK:
        ensure_user_window_focus()
        old_clip: Optional[str] = None
        had_unicode = False
        try:
            win32clipboard.OpenClipboard()
            try:
                if win32clipboard.IsClipboardFormatAvailable(win32clipboard.CF_UNICODETEXT):
                    old_clip = win32clipboard.GetClipboardData(win32clipboard.CF_UNICODETEXT)
                    had_unicode = True
            except Exception:
                old_clip = None
            win32clipboard.EmptyClipboard()
            win32clipboard.SetClipboardText(text, win32clipboard.CF_UNICODETEXT)
        finally:
            try:
                win32clipboard.CloseClipboard()
            except Exception:
                pass

        try:
            time.sleep(0.03)
            sent, err = _send_input_events([
                _make_vk_input(win32con.VK_CONTROL, keyup=False),
                _make_vk_input(ord("V"), keyup=False),
                _make_vk_input(ord("V"), keyup=True),
                _make_vk_input(win32con.VK_CONTROL, keyup=True),
            ])
            if sent != 4:
                return f"Clipboard paste keystroke incomplete ({sent}/4, winerr={err})."
            time.sleep(0.16)
            return f"Typed {len(text)} characters via clipboard paste."
        except Exception as e:
            return f"Failed to type text: {e}"
        finally:
            if had_unicode and old_clip is not None:
                try:
                    win32clipboard.OpenClipboard()
                    try:
                        win32clipboard.EmptyClipboard()
                        win32clipboard.SetClipboardText(old_clip, win32clipboard.CF_UNICODETEXT)
                    finally:
                        win32clipboard.CloseClipboard()
                except Exception:
                    pass

def dispatch_system_hotkey(hotkey_str: str) -> str:
    """
    Dispatches hardware key combination (e.g. 'ctrl+s', 'alt+tab', 'win+d', 'ctrl+w', 'enter') via atomic SendInput.
    """
    parts = [p.strip().lower() for p in hotkey_str.replace(",", "+").split("+") if p.strip()]
    vk_codes: List[int] = []

    for part in parts:
        if part in VK_MAP:
            vk_codes.append(VK_MAP[part])
        elif len(part) == 1:
            scan = _USER32_DLL.VkKeyScanW(ord(part))
            if scan != -1 and (scan & 0xFF) != 0:
                vk_codes.append(scan & 0xFF)
            else:
                vk_codes.append(ord(part.upper()))
        else:
            log.warning(f"Unknown key: {part}")

    if not vk_codes:
        return f"Invalid hotkey: {hotkey_str}"

    with _INPUT_LOCK:
        try:
            is_win_launch = vk_codes == [win32con.VK_LWIN] or parts in (["win"], ["windows"])
            if not is_win_launch:
                ensure_user_window_focus()

            events = [_make_vk_input(vk, keyup=False) for vk in vk_codes]
            events.extend(_make_vk_input(vk, keyup=True) for vk in reversed(vk_codes))
            sent, err = _send_input_events(events)
            if sent != len(events):
                log.warning(f"Hotkey SendInput partial ({sent}/{len(events)}, winerr={err})")

            if is_win_launch:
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
