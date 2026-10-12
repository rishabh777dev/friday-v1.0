"""
core/system_one_reflex.py
FRIDAY Millisecond System 1 Reflex Engine powered by TypeSafe AI JEV.
Evaluates user voice transcripts in ~80ms and executes deterministic OS,
desktop window, UI click, and phone actions directly in milliseconds.
"""
import os
import re
import time
import asyncio
import logging
from typing import Optional, Dict, Any, Tuple
import win32gui
import win32con
from dotenv import load_dotenv

from typesafe_sdk import AsyncTypeSafeClient, Choice, Noul, Score
from skills.system_control.input_engine import type_text_instant, click_screen_point
from skills.system_control.window_manager import get_active_window
from skills.system_control.uia_engine import locate_and_click_control
from core.guardrails.safety_engine import safety_guard

log = logging.getLogger(__name__)

# Ensure environment is loaded
project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(dotenv_path=os.path.join(project_root, ".env"))

class SystemOneReflex:
    def __init__(self):
        self.api_key = os.getenv("TYPESAFE_API_KEY")
        self.client: Optional[AsyncTypeSafeClient] = None
        if self.api_key:
            self.client = AsyncTypeSafeClient(api_key=self.api_key)
        else:
            log.warning("TYPESAFE_API_KEY not found in environment. Reflex fast-path disabled.")

    async def evaluate_turn(self, user_transcript: str) -> Optional[Dict[str, Any]]:
        """
        Runs a parallel speculative fan-out query on JEV across all micro-actions.
        Returns typed decisions, probabilities, and confidence scores in ~75ms.
        """
        if not self.client or not user_transcript.strip():
            return None

        t0 = time.perf_counter()
        try:
            res = await self.client.system_one(
                state=user_transcript,
                model="jev-latest",
                questions={
                    # 1. Primary Action Category
                    "action_category": Choice(
                        instructions="What kind of direct deterministic action is the user requesting?",
                        criteria={
                            "window_control": "Minimize, maximize, restore, or close active window",
                            "ui_click": "Click a visible button, icon, link, or screen element (e.g. 'click the blue button', 'click save')",
                            "add_paste": "Add, paste, or insert text or code into the current window or editor",
                            "media_control": "Play, pause, skip, or volume change for Spotify/music",
                            "phone_action": "Tap or interact with the user's mobile phone",
                            "open_app": "Launch an installed program or switch application",
                            "none": "Open-ended conversation, asking questions, general advice, or complex reasoning"
                        }
                    ),
                    # 2. Window Micro-Action
                    "window_command": Choice(
                        instructions="If a window operation is requested, which exact action is it?",
                        criteria={
                            "minimize": "Minimize the current or active window",
                            "maximize": "Maximize the current window",
                            "close": "Close the current or active window",
                            "restore": "Restore or un-maximize window",
                            "none": "Not a window operation"
                        }
                    ),
                    # 3. Visual Element Grounding
                    "is_visual_click": Noul(
                        instructions="Does the user explicitly ask to click a button, icon, or visual control on screen (e.g., 'click this blue button', 'click run')?"
                    ),
                    # 4. Mobile Phone Scope
                    "is_phone_target": Noul(
                        instructions="Is this action specifically targeted at the user's mobile phone (e.g. 'on my phone', 'tap WhatsApp on phone')?"
                    ),
                    # 5. Media Toggle
                    "is_media_play_pause": Noul(
                        instructions="Does this request ask to play, pause, or resume music or media?"
                    )
                }
            )
            elapsed_ms = (time.perf_counter() - t0) * 1000
            ans = res.answers
            
            result = {
                "category": ans["action_category"].choice,
                "category_conf": ans["action_category"].confidence,
                "window_cmd": ans["window_command"].choice,
                "window_conf": ans["window_command"].confidence,
                "is_visual_click": ans["is_visual_click"].noul,
                "is_phone_target": ans["is_phone_target"].noul,
                "is_media_toggle": ans["is_media_play_pause"].noul,
                "latency_ms": elapsed_ms
            }
            log.info(f"⚡ [JEV REFLEX] Evaluated in {elapsed_ms:.1f}ms: category='{result['category']}' (conf={result['category_conf']:.2f})")
            return result

        except Exception as e:
            log.warning(f"JEV Reflex evaluation error: {e}")
            return None

    async def dispatch_fast_path(self, reflex: Dict[str, Any], raw_text: str) -> Tuple[bool, str]:
        """
        Executes deterministic micro-actions in sub-5ms Win32 or local UIA.
        Returns (executed: bool, message: str).
        """
        cat = reflex.get("category")
        conf = reflex.get("category_conf", 0.0)

        # High confidence threshold for fast-path auto-execution
        if conf < 0.80 and reflex.get("is_visual_click", 0) < 0.85 and reflex.get("is_media_toggle", 0) < 0.85:
            return False, ""

        # --- 1. WINDOW CONTROL (< 2ms) ---
        if cat == "window_control" and reflex.get("window_conf", 0.0) >= 0.85:
            cmd = reflex.get("window_cmd")
            hwnd = win32gui.GetForegroundWindow()
            if not hwnd:
                return False, ""

            if cmd == "minimize":
                win32gui.ShowWindow(hwnd, win32con.SW_MINIMIZE)
                return True, "Minimized window, Sir."
            elif cmd == "maximize":
                win32gui.ShowWindow(hwnd, win32con.SW_MAXIMIZE)
                return True, "Maximized window, Sir."
            elif cmd == "restore":
                win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
                return True, "Restored window, Sir."
            elif cmd == "close":
                active = get_active_window()
                guard = safety_guard.evaluate_action("system_control", "close", active.get("exe", ""))
                if not guard.allowed:
                    return True, f"Sir, {guard.reason}"
                win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
                return True, "Closed active window, Sir."

        # --- 2. VISUAL UI CLICK (< 35ms UIA or Cloud Vision Fallback) ---
        if cat == "ui_click" or reflex.get("is_visual_click", 0.0) >= 0.85:
            # Extract target description from user utterance
            # Examples: "click the blue button", "click on save", "click run"
            desc_match = re.search(r"(?:click|tap|press)\s+(?:on\s+)?(?:the\s+|this\s+)?(.*?)(?:\s+button|\s+icon|\s+link|$)", raw_text, re.IGNORECASE)
            element_desc = desc_match.group(1).strip() if desc_match else raw_text
            if not element_desc:
                element_desc = raw_text

            # Try Tier 1: Local UIA (< 30ms)
            ok, msg = locate_and_click_control(element_desc)
            if ok:
                return True, msg

            # Tier 2: Cloud Vision fallback
            try:
                from core.vision.screen_engine import locate_ui_element_on_screen
                coords = await locate_ui_element_on_screen(element_desc)
                if coords.get("found"):
                    cx, cy = coords["x"], coords["y"]
                    click_screen_point(cx, cy)
                    return True, f"Located and clicked '{element_desc}' at ({cx}, {cy}), Sir."
            except Exception as e:
                log.debug(f"Vision fallback note: {e}")

            return True, f"I looked for '{element_desc}', but couldn't locate it on screen, Sir."

        # --- 3. ADD / PASTE TEXT (< 3ms) ---
        if cat == "add_paste":
            # Extract content to add if stated
            add_match = re.search(r"(?:add|paste|insert|type)\s+(?:that|this|the text|the following)?[:\s]*(.*)", raw_text, re.IGNORECASE)
            content = add_match.group(1).strip() if add_match else ""
            if content:
                type_text_instant(content)
                return True, f"Injected into active editor, Sir."
            else:
                # Dispatch Ctrl+V directly
                import win32api
                win32api.keybd_event(win32con.VK_CONTROL, 0, 0, 0)
                win32api.keybd_event(ord('V'), 0, 0, 0)
                win32api.keybd_event(ord('V'), 0, win32con.KEYEVENTF_KEYUP, 0)
                win32api.keybd_event(win32con.VK_CONTROL, 0, win32con.KEYEVENTF_KEYUP, 0)
                return True, "Pasted from clipboard, Sir."

        # --- 4. MEDIA PLAY/PAUSE (< 15ms) ---
        if cat == "media_control" or reflex.get("is_media_toggle", 0.0) >= 0.85:
            from skills.productivity.spotify_interact import spotify_play_pause
            await spotify_play_pause()
            return True, "Toggled playback, Sir."

        # --- 5. PHONE TAP SEMANTIC (< 150ms) ---
        if cat == "phone_action" or reflex.get("is_phone_target", 0.0) >= 0.85:
            tap_match = re.search(r"(?:tap|click|press)\s+(?:on\s+)?(?:the\s+)?(.*?)(?:\s+on my phone|\s+on phone|$)", raw_text, re.IGNORECASE)
            target = tap_match.group(1).strip() if tap_match else ""
            if target:
                from skills.hardware.phone_bridge import phone_tap_semantic
                res = await asyncio.to_thread(phone_tap_semantic, target)
                return True, res

        return False, ""

system_one_reflex = SystemOneReflex()
