# friday/skills/system_control/type_text.py
import pyautogui
#from livekit.plugins.tool_utils import function_tool

#@function_tool
def type_text(text: str) -> str:
    """Types text on the screen."""
    pyautogui.write(text)
    return f"Typed: {text}"
