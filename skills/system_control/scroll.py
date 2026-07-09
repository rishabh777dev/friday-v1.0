# friday/skills/system_control/scroll.py
import pyautogui
from livekit.agents import function_tool

@function_tool
def scroll(direction: str = "down", amount: int = 500) -> str:
    """Scrolls the screen up or down."""
    if direction.lower() == "up":
        pyautogui.scroll(amount)
    else:
        pyautogui.scroll(-amount)
    return f"Scrolled {direction}."