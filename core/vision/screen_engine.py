import os
import io
import time
import json
import ctypes
import logging
import asyncio
from typing import Dict, Any
from PIL import Image, ImageGrab
from dotenv import dotenv_values

try:
    ctypes.WinDLL("user32", use_last_error=True).SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
except Exception:
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass

log = logging.getLogger(__name__)
logging.getLogger("google_genai.models").setLevel(logging.ERROR)

_project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_env_path = os.path.join(_project_root, ".env")
_env_vars = dotenv_values(_env_path)
_api_key = _env_vars.get("GOOGLE_API_KEY") or os.environ.get("GOOGLE_API_KEY")

_gemini_client = None

VISION_MODELS = [
    "gemini-3.5-flash",
    "gemini-3.1-flash-lite",
    "gemini-3.6-flash",
]
_MODEL_COOLDOWN_UNTIL: Dict[str, float] = {}


def _ordered_vision_models() -> list[str]:
    """Places healthy models ahead of recently 429/503-cooled models to eliminate wasted retry latency."""
    now = time.monotonic()
    ready = [m for m in VISION_MODELS if _MODEL_COOLDOWN_UNTIL.get(m, 0.0) <= now]
    cooled = [m for m in VISION_MODELS if m not in ready]
    return ready + cooled


def _record_model_failure(model_name: str, err: Exception) -> None:
    msg = str(err)
    if "429" in msg or "RESOURCE_EXHAUSTED" in msg:
        _MODEL_COOLDOWN_UNTIL[model_name] = time.monotonic() + 900.0
    elif "503" in msg or "UNAVAILABLE" in msg:
        _MODEL_COOLDOWN_UNTIL[model_name] = time.monotonic() + 120.0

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
    """Returns title and visible physical (left, top, right, bottom) of top user window, skipping Friday HUD."""
    try:
        from skills.system_control.input_engine import get_active_window_details
        win = get_active_window_details()
        return win.get("title", "Desktop"), win.get("rect", (0, 0, 1920, 1080))
    except Exception as e:
        log.warning(f"Failed to get active window bounds: {e}")
        return "Desktop", (0, 0, 1920, 1080)

def capture_screen_image(active_window_only: bool = False, max_dimension: int = 1024) -> tuple[Image.Image, tuple[int, int, int, int]]:
    """
    High-speed screen capture with MSS + PIL ImageGrab fallback.
    Preserves exact physical virtual-desktop offsets across all monitors and DPI scales.
    """
    img = None
    offset = (0, 0, 1920, 1080)

    try:
        import mss
        with mss.mss() as sct:
            v_screen = sct.monitors[0]
            v_left, v_top = v_screen["left"], v_screen["top"]
            v_right = v_left + v_screen["width"]
            v_bottom = v_top + v_screen["height"]

            if active_window_only:
                _title, (left, top, right, bottom) = get_active_window_bounds()
                c_left = max(left, v_left)
                c_top = max(top, v_top)
                c_right = min(right, v_right)
                c_bottom = min(bottom, v_bottom)
                width = max(c_right - c_left, 100)
                height = max(c_bottom - c_top, 100)
                monitor = {"top": c_top, "left": c_left, "width": width, "height": height}
                sct_img = sct.grab(monitor)
                offset = (monitor["left"], monitor["top"], monitor["width"], monitor["height"])
            else:
                monitor = v_screen
                sct_img = sct.grab(monitor)
                offset = (monitor["left"], monitor["top"], monitor["width"], monitor["height"])

            img = Image.frombytes("RGB", sct_img.size, sct_img.bgra, "raw", "BGRX")
    except Exception as e:
        log.debug(f"MSS capture attempt: {e}")

    if img is None:
        try:
            if active_window_only:
                _title, (left, top, right, bottom) = get_active_window_bounds()
                bbox = (left, top, right, bottom)
                img = ImageGrab.grab(bbox=bbox, all_screens=True)
                offset = (left, top, max(right - left, 1), max(bottom - top, 1))
            else:
                user32 = ctypes.windll.user32
                vx = int(user32.GetSystemMetrics(76))
                vy = int(user32.GetSystemMetrics(77))
                img = ImageGrab.grab(all_screens=True)
                offset = (vx, vy, img.size[0], img.size[1])
        except Exception as e:
            log.debug(f"ImageGrab fallback attempt: {e}")

    if img is None:
        raise RuntimeError("Desktop capture unavailable (screen locked or headless session).")

    if max(img.size) > max_dimension:
        scale = max_dimension / max(img.size)
        new_size = (int(img.size[0] * scale), int(img.size[1] * scale))
        img = img.resize(new_size, Image.Resampling.BILINEAR)

    return img, offset

async def analyze_screen_with_vision(query: str = "Describe what is currently on the screen", active_window_only: bool = True) -> str:
    """Captures screen and sends to Gemini Vision with fast 12s timeout."""
    def _sync_call():
        t0 = time.time()
        try:
            img, _offset = capture_screen_image(active_window_only=active_window_only, max_dimension=1440)
            title, _ = get_active_window_bounds()

            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=85)
            img_bytes = buf.getvalue()

            client = get_gemini_client()
            from google.genai import types

            prompt = f"""You are FRIDAY's visual awareness system.
Active window title: '{title}'.
User request: "{query}"

Rules:
- Report ONLY what is clearly visible inside this screenshot. NEVER invent or guess unseen apps, websites, or text.
- If asked to list visible items/sites/buttons/errors, transcribe their exact labels cleanly.
- Keep the response complete, direct, and concise (1-4 short sentences)."""

            response = None
            last_err = None
            used_model = None
            for m in _ordered_vision_models():
                try:
                    response = client.models.generate_content(
                        model=m,
                        contents=[
                            types.Part.from_bytes(data=img_bytes, mime_type="image/jpeg"),
                            prompt
                        ],
                        config=types.GenerateContentConfig(
                            temperature=0.1,
                            max_output_tokens=600,
                            thinking_config=types.ThinkingConfig(thinking_budget=0),
                        )
                    )
                    if response and response.text:
                        used_model = m
                        _MODEL_COOLDOWN_UNTIL.pop(m, None)
                        break
                except Exception as err:
                    _record_model_failure(m, err)
                    log.warning(f"Vision analyze model {m} failed: {err}")
                    last_err = err
                    continue

            elapsed = (time.time() - t0) * 1000
            if response and response.text:
                log.info(f"👁️ Vision analysis completed in {elapsed:.1f}ms via {used_model}")
                return response.text.strip()
            return f"Unable to analyze screen: {last_err}"

        except Exception as e:
            elapsed = (time.time() - t0) * 1000
            log.error(f"Error in vision analysis ({elapsed:.1f}ms): {e}")
            return f"I had trouble reading the screen: {str(e)[:120]}"

    try:
        return await asyncio.wait_for(asyncio.to_thread(_sync_call), timeout=12.0)
    except asyncio.TimeoutError:
        return "Screen analysis timed out, Sir. Please ask me to look again."

async def locate_ui_element_on_screen(description: str, active_window_only: bool = True) -> Dict[str, Any]:
    """
    Uses Gemini Vision Grounding to return physical center (x, y) AND bounding dimensions (w, h)
    for clicking and pixel-accurate HeyClicky screen drawing.
    """
    def _sync_locate():
        try:
            img, (offset_left, offset_top, win_width, win_height) = capture_screen_image(
                active_window_only=active_window_only,
                max_dimension=1440
            )
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=85)
            img_bytes = buf.getvalue()

            client = get_gemini_client()
            from google.genai import types

            prompt = f"""Locate the UI element, button, icon, or text region described as: '{description}'.
Return ONLY a valid JSON object:
{{"box_2d": [ymin, xmin, ymax, xmax], "found": true}}
Coordinates MUST be integers normalized from 0 to 1000 relative to this screenshot image ([top, left, bottom, right]).
If not visible anywhere in this screenshot, return {{"found": false}}."""

            response = None
            last_err = None
            for m in _ordered_vision_models():
                try:
                    response = client.models.generate_content(
                        model=m,
                        contents=[
                            types.Part.from_bytes(data=img_bytes, mime_type="image/jpeg"),
                            prompt
                        ],
                        config=types.GenerateContentConfig(
                            temperature=0.0,
                            max_output_tokens=300,
                            thinking_config=types.ThinkingConfig(thinking_budget=0),
                        )
                    )
                    if response and response.text:
                        _MODEL_COOLDOWN_UNTIL.pop(m, None)
                        break
                except Exception as err:
                    _record_model_failure(m, err)
                    log.warning(f"Vision locate model {m} failed: {err}")
                    last_err = err
                    continue

            if not (response and response.text):
                if last_err:
                    log.warning(f"Vision locate failed across models: {last_err}")
                return {"found": False}

            import re
            raw_text = response.text.strip()
            try:
                data = json.loads(raw_text)
            except Exception:
                json_match = re.search(r"\{.*\}", raw_text, re.DOTALL)
                if json_match:
                    try:
                        data = json.loads(json_match.group(0))
                    except Exception:
                        data = {}
                else:
                    data = {}

            if data.get("found", False) and isinstance(data.get("box_2d"), (list, tuple)) and len(data["box_2d"]) == 4:
                ymin, xmin, ymax, xmax = [float(v) for v in data["box_2d"]]
                center_x_norm = (xmin + xmax) / 2.0 / 1000.0
                center_y_norm = (ymin + ymax) / 2.0 / 1000.0

                screen_x = int(offset_left + (center_x_norm * win_width))
                screen_y = int(offset_top + (center_y_norm * win_height))
                box_w = max(24, int(abs(xmax - xmin) / 1000.0 * win_width))
                box_h = max(24, int(abs(ymax - ymin) / 1000.0 * win_height))

                return {
                    "found": True,
                    "x": screen_x,
                    "y": screen_y,
                    "w": box_w,
                    "h": box_h,
                    "box_2d": [ymin, xmin, ymax, xmax],
                    "coord_space": "physical",
                }
        except Exception as e:
            log.warning(f"Locate bounding box error: {e}")
        return {"found": False}

    try:
        return await asyncio.wait_for(asyncio.to_thread(_sync_locate), timeout=12.0)
    except asyncio.TimeoutError:
        return {"found": False}
