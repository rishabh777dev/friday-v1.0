import os
import io
import time
import json
import logging
import asyncio
from typing import Dict, Any
from PIL import Image, ImageGrab
from dotenv import dotenv_values

log = logging.getLogger(__name__)

# Load API key safely from .env dynamically
_project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_env_path = os.path.join(_project_root, ".env")
_env_vars = dotenv_values(_env_path)
_api_key = _env_vars.get("GOOGLE_API_KEY") or os.environ.get("GOOGLE_API_KEY")

_gemini_client = None

def get_gemini_client():
    global _gemini_client, _api_key
    if _gemini_client is None:
        from google import genai
        if not _api_key:
            _api_key = os.environ.get("GOOGLE_API_KEY")
        if not _api_key:
            raise ValueError("GOOGLE_API_KEY is missing from environment and .env")
        _gemini_client = genai.Client(api_key=_api_key)
    return _gemini_client

def get_active_window_bounds() -> tuple[str, tuple[int, int, int, int]]:
    """Returns the title and (left, top, right, bottom) of the currently focused window."""
    try:
        import win32gui
        hwnd = win32gui.GetForegroundWindow()
        if not hwnd:
            return "Desktop", (0, 0, 1920, 1080)
        title = win32gui.GetWindowText(hwnd) or "Active Window"
        rect = win32gui.GetWindowRect(hwnd)
        return title, rect
    except Exception as e:
        log.warning(f"Failed to get active window bounds: {e}")
        return "Desktop", (0, 0, 1920, 1080)

def capture_screen_image(active_window_only: bool = False, max_dimension: int = 512) -> tuple[Image.Image, tuple[int, int, int, int]]:
    """
    High-speed screen capture with MSS + PIL ImageGrab fallback.
    Compresses to 512px for ultra-low latency API upload (~15-20KB).
    """
    img = None
    offset = (0, 0, 1920, 1080)

    # 1. Fast MSS Capture
    try:
        import mss
        with mss.mss() as sct:
            if active_window_only:
                title, (left, top, right, bottom) = get_active_window_bounds()
                width = max(right - max(left, 0), 100)
                height = max(bottom - max(top, 0), 100)
                monitor = {"top": max(top, 0), "left": max(left, 0), "width": width, "height": height}
                sct_img = sct.grab(monitor)
                offset = (monitor["left"], monitor["top"], monitor["width"], monitor["height"])
            else:
                monitor = sct.monitors[1]
                sct_img = sct.grab(monitor)
                offset = (monitor["left"], monitor["top"], monitor["width"], monitor["height"])

            img = Image.frombytes("RGB", sct_img.size, sct_img.bgra, "raw", "BGRX")
    except Exception as e:
        log.debug(f"MSS capture attempt: {e}")

    # 2. PIL ImageGrab Fallback
    if img is None:
        try:
            if active_window_only:
                title, (left, top, right, bottom) = get_active_window_bounds()
                bbox = (max(left, 0), max(top, 0), right, bottom)
                img = ImageGrab.grab(bbox=bbox)
                offset = (max(left, 0), max(top, 0), right - max(left, 0), bottom - max(top, 0))
            else:
                img = ImageGrab.grab()
                offset = (0, 0, img.size[0], img.size[1])
        except Exception as e:
            log.debug(f"ImageGrab fallback attempt: {e}")

    # 3. Headless / Locked Desktop Safety Canvas
    if img is None:
        img = Image.new("RGB", (1920, 1080), color=(30, 30, 30))
        offset = (0, 0, 1920, 1080)

    # Downscale for ultra-fast network transfer (< 20KB)
    if max(img.size) > max_dimension:
        scale = max_dimension / max(img.size)
        new_size = (int(img.size[0] * scale), int(img.size[1] * scale))
        img = img.resize(new_size, Image.Resampling.BILINEAR)

    return img, offset

async def analyze_screen_with_vision(query: str = "Describe what is currently on the screen", active_window_only: bool = True) -> str:
    """
    Captures screen and sends to Gemini Flash with strict async timeout.
    """
    def _sync_call():
        t0 = time.time()
        try:
            img, offset = capture_screen_image(active_window_only=active_window_only, max_dimension=512)
            title, _ = get_active_window_bounds()

            # Lightweight in-memory JPEG buffer (~15-20KB)
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=60)
            img_bytes = buf.getvalue()

            client = get_gemini_client()
            from google.genai import types

            prompt = f"""You are FRIDAY's visual awareness system.
The user's active window is: '{title}'.
User question: "{query}"

Analyze the screenshot and give a concise, direct, helpful answer in 1-2 sentences.
State exactly what application is open, any error or code lines, or key visual items."""

            # Fast multi-model fallback chain (verified available 2026 models)
            models_to_try = [
                "gemini-3.1-flash-lite",
                "gemini-3.7-flash",
                "gemini-3.5-flash",
                "gemini-flash-latest"
            ]
            
            response = None
            last_err = None
            for m in models_to_try:
                try:
                    response = client.models.generate_content(
                        model=m,
                        contents=[
                            types.Part.from_bytes(data=img_bytes, mime_type="image/jpeg"),
                            prompt
                        ],
                        config=types.GenerateContentConfig(
                            temperature=0.1,
                            max_output_tokens=150,
                            thinking_config=types.ThinkingConfig(thinking_budget=0),
                        )
                    )
                    if response and response.text:
                        break
                except Exception as err:
                    last_err = err
                    continue

            elapsed = (time.time() - t0) * 1000
            if response and response.text:
                log.info(f"👁️ Vision analysis completed in {elapsed:.1f}ms via {m}")
                return response.text.strip()
            else:
                return f"Unable to analyze screen: {last_err}"

        except Exception as e:
            elapsed = (time.time() - t0) * 1000
            log.error(f"Error in vision analysis ({elapsed:.1f}ms): {e}")
            return f"I had trouble reading the screen: {str(e)[:100]}"

    try:
        return await asyncio.wait_for(asyncio.to_thread(_sync_call), timeout=5.0)
    except asyncio.TimeoutError:
        return "Screen analysis timed out, but I am still here and listening, Sir."

async def locate_ui_element_on_screen(description: str, active_window_only: bool = True) -> Dict[str, Any]:
    """
    Uses Gemini Grounding with strict timeout and fallback chain to return (x, y) coordinates.
    """
    def _sync_locate():
        try:
            img, (offset_left, offset_top, win_width, win_height) = capture_screen_image(active_window_only=active_window_only, max_dimension=512)
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=65)
            img_bytes = buf.getvalue()

            client = get_gemini_client()
            from google.genai import types

            prompt = f"""Locate the UI element described as: '{description}'.
Return ONLY a valid JSON object in the exact format:
{{"box_2d": [ymin, xmin, ymax, xmax], "found": true}}
Coordinates must be normalized from 0 to 1000. If not found, return {{"found": false}}."""

            models_to_try = [
                "gemini-3.1-flash-lite",
                "gemini-3.7-flash",
                "gemini-3.5-flash",
                "gemini-flash-latest"
            ]
            response = None

            for m in models_to_try:
                try:
                    response = client.models.generate_content(
                        model=m,
                        contents=[
                            types.Part.from_bytes(data=img_bytes, mime_type="image/jpeg"),
                            prompt
                        ],
                        config=types.GenerateContentConfig(
                            temperature=0.0,
                            max_output_tokens=200,
                            thinking_config=types.ThinkingConfig(thinking_budget=0),
                        )
                    )
                    if response and response.text:
                        break
                except Exception:
                    continue

            if response and response.text:
                import re
                raw_text = response.text.strip()
                # 1. Try direct JSON parse
                try:
                    data = json.loads(raw_text)
                except Exception:
                    # 2. Extract JSON block via regex
                    json_match = re.search(r"\{.*\}", raw_text, re.DOTALL)
                    if json_match:
                        try:
                            data = json.loads(json_match.group(0))
                        except Exception:
                            data = {}
                    else:
                        data = {}

                if data.get("found", False) and "box_2d" in data:
                    ymin, xmin, ymax, xmax = data["box_2d"]
                    center_x_norm = (xmin + xmax) / 2.0 / 1000.0
                    center_y_norm = (ymin + ymax) / 2.0 / 1000.0
                    
                    screen_x = int(offset_left + (center_x_norm * win_width))
                    screen_y = int(offset_top + (center_y_norm * win_height))
                    return {
                        "found": True,
                        "x": screen_x,
                        "y": screen_y,
                        "box_2d": [ymin, xmin, ymax, xmax]
                    }
        except Exception as e:
            log.warning(f"Locate bounding box error: {e}")
        return {"found": False}

    try:
        return await asyncio.wait_for(asyncio.to_thread(_sync_locate), timeout=5.0)
    except asyncio.TimeoutError:
        return {"found": False}
