# friday/skills/system_control/mouse_click.py
import pyautogui
#from livekit.plugins.tool_utils import function_tool

#@function_tool
def click_position(x: int = None, y: int = None) -> str:
    """Clicks at a given position or current mouse position."""
    if x is not None and y is not None:
        pyautogui.click(x, y)
    else:
        pyautogui.click()
    return "Clicked."