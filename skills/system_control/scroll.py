# friday/skills/system_control/scroll.py
try:
    import win32api
    import win32con
    _USE_WIN32 = True
except ImportError:
    _USE_WIN32 = False
    import ctypes

from livekit.agents import function_tool

@function_tool
def scroll(direction: str = "down", amount: int = 500) -> str:
    """Scrolls the screen up or down using native Windows events."""
    clicks = amount if direction.lower() == "up" else -amount
    if _USE_WIN32:
        win32api.mouse_event(win32con.MOUSEEVENTF_WHEEL, 0, 0, clicks, 0)
    else:
        ctypes.windll.user32.mouse_event(0x0800, 0, 0, clicks, 0)
    return f"Scrolled {direction}."