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
            res = await asyncio.wait_for(
                self.client.system_one(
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
                ),
                timeout=1.2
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
        Executes high-confidence deterministic micro-actions cleanly off the event loop.
        Visual UI clicks & drawings are left to Gemini Live's unified tools to avoid double-execution races.
        """
        from core.state_machine import state_machine
        if state_machine.is_silent:
            return False, ""

        cat = reflex.get("category")
        conf = reflex.get("category_conf", 0.0)

        # Strict threshold so reflex only intercepts unambiguous instant OS / media commands
        if conf < 0.88 and reflex.get("is_media_toggle", 0) < 0.90:
            return False, ""

        # --- 1. WINDOW CONTROL (< 5ms off-loop) ---
        if cat == "window_control" and reflex.get("window_conf", 0.0) >= 0.88:
            cmd = reflex.get("window_cmd")

            def _do_window_cmd():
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
                return False, ""

            return await asyncio.to_thread(_do_window_cmd)

        # --- 2. MEDIA PLAY/PAUSE (< 15ms) ---
        if cat == "media_control" and reflex.get("is_media_toggle", 0.0) >= 0.90:
            lower = raw_text.lower()
            if any(w in lower for w in ("pause", "resume", "play music", "stop music", "stop the song")):
                from skills.productivity.spotify_interact import spotify_play_pause
                await spotify_play_pause(None)
                return True, "Toggled playback, Sir."

        return False, ""

system_one_reflex = SystemOneReflex()
