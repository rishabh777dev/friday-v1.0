# friday/skills/system_control/scroll.py
import time
import ctypes
from ctypes import wintypes

try:
    import win32api
    import win32con
    _USE_WIN32 = True
except ImportError:
    _USE_WIN32 = False

from livekit.agents import function_tool

MOUSEEVENTF_WHEEL = 0x0800
MOUSEEVENTF_HWHEEL = 0x01000


def _ensure_cursor_over_active_window():
    """Moves cursor into the active user window if currently parked outside it or over Friday HUD."""
    try:
        from .input_engine import get_active_window_details
        win = get_active_window_details()
        l, t, r, b = win.get("rect", (0, 0, 0, 0))
        if (r - l) > 120 and (b - t) > 120:
            cx, cy = win32api.GetCursorPos() if _USE_WIN32 else (0, 0)
            if not (l + 20 <= cx <= r - 20 and t + 70 <= cy <= b - 20):
                target_x = (l + r) // 2
                target_y = max(t + 120, (t + b) // 2)
                if _USE_WIN32:
                    win32api.SetCursorPos((target_x, target_y))
                else:
                    ctypes.windll.user32.SetCursorPos(target_x, target_y)
    except Exception:
        pass


@function_tool
def scroll(direction: str = "down", amount: int = 500) -> str:
    """Scrolls vertically ('up'/'down') or horizontally ('left'/'right') over the active user window."""
    dir_clean = (direction or "down").strip().lower()
    mag = max(120, min(abs(int(amount)), 3600))

    _ensure_cursor_over_active_window()

    if dir_clean in ("left", "right"):
        flag = MOUSEEVENTF_HWHEEL
        signed_delta = mag if dir_clean == "right" else -mag
    else:
        flag = MOUSEEVENTF_WHEEL
        signed_delta = mag if dir_clean in ("up", "u") else -mag

    step_sign = 1 if signed_delta > 0 else -1
    remaining = abs(signed_delta)
    user32 = ctypes.windll.user32
    user32.mouse_event.argtypes = (wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, ctypes.c_size_t)

    while remaining > 0:
        chunk = min(120, remaining) * step_sign
        user32.mouse_event(flag, 0, 0, wintypes.DWORD(chunk & 0xFFFFFFFF).value, 0)
        remaining -= min(120, remaining)
        if remaining > 0:
            time.sleep(0.012)

    return f"Scrolled {dir_clean} ({abs(signed_delta)}px)."
