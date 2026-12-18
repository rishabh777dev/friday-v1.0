"""
core/decision_router.py
Dual-Engine Strategy & Guard Router powered by Google Decision 2 API
(`gemini-decision-2` via google-genai Decisions API, calibrated probabilities + multimodal),
with graceful fallback to JEV (`core/system_one_reflex.py`) and local heuristics.
"""
import asyncio
import json
import logging
import os
import re
import time
from typing import Any, Dict, List, Optional

log = logging.getLogger(__name__)

DECISION_MODEL = os.getenv("FRIDAY_DECISION_MODEL", "gemini-decision-2")
_RULES_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "data",
    "trigger_rules.json",
)

_TURN_QUESTIONS: Dict[str, Any] = {
    "execution_strategy": {
        "type": "choice",
        "instructions": (
            "Choose the single best execution strategy for FRIDAY, a Windows desktop & voice assistant "
            "with ClickyDraw whiteboards and Skydive-style desktop automation."
        ),
        "criteria": {
            "autonomous_desktop": (
                "Multi-step OS, browser, PDF, or app workflow (opening apps/chats/files, searching inside apps, "
                "clicking UI elements, dragging/highlighting paragraphs or text, copying/pasting, composing/navigating UI)."
            ),
            "fast_os_command": (
                "Single immediate deterministic OS command: minimize/maximize/restore/close active window, "
                "mute/volume adjust, play/pause/next media track, lock screen, take screenshot."
            ),
            "teach_whiteboard": (
                "Visual explanation, teaching, drawing diagrams, plotting graphs/math, sketching planets/systems, "
                "or editing/clearing a whiteboard or paper sketch on screen."
            ),
            "screen_guidance": (
                "User asks where a button is or how to perform a UI step themselves (point/circle/guide on screen "
                "without clicking for them)."
            ),
            "conversation_only": (
                "Casual voice chat, general knowledge Q&A, greetings, or reminders needing no OS control or drawing."
            ),
        },
    },
    "requires_drag_selection": {
        "type": "noul",
        "instructions": "Does the request ask to highlight, select text/paragraph, or drag-and-drop on screen?",
        "criteria": {
            "true_description": "User wants text highlighted/selected or an item dragged across the screen.",
            "false_description": "No mouse drag or text-selection operation is needed.",
        },
    },
    "needs_screen_grounding": {
        "type": "noul",
        "instructions": "Does fulfilling this request require reading or interacting with current screen content?",
        "criteria": {
            "true_description": "Refers to visible windows, chats, PDFs, buttons, cursor targets, or on-screen markup.",
            "false_description": "Can be answered or executed purely from voice/draw without reading desktop UI.",
        },
    },
    "risk_gate": {
        "type": "choice",
        "instructions": "Classify execution safety tier.",
        "criteria": {
            "safe_auto": "Safe read, open, search, highlight, window navigation, or whiteboard drawing — execute proactively.",
            "confirm_sensitive": "Sending external messages/emails, placing calls, submitting forms/payments, or deleting files.",
            "guide_only": "User explicitly wants visual guidance/callouts instead of Friday clicking.",
        },
    },
}

_STEP_VERIFY_QUESTIONS: Dict[str, Any] = {
    "goal_complete": {
        "type": "noul",
        "instructions": "Based on the current screenshot and OCR text, has the user's goal been completed visibly?",
        "criteria": {
            "true_description": "The target app/chat/file/selection/result requested by the user is clearly achieved on screen.",
            "false_description": "More steps (clicking, searching, opening, scrolling, or dragging) are still required.",
        },
    },
    "next_decision": {
        "type": "choice",
        "instructions": "Select the best next move for the autonomous desktop operator.",
        "criteria": {
            "done": "Goal is already complete on screen; finish now.",
            "continue_next_step": "Target element is visible or ready; proceed with the next click/drag/type step.",
            "use_search_shortcut": "A sidebar, chat list, or document needs Ctrl+F search rather than blind clicking.",
            "scroll_to_find": "Relevant window/document is open, but the needed content requires scrolling down/up.",
            "ask_user_takeover": "Login/CAPTCHA/ambiguous confirmation or blocked OS state requires human input.",
        },
    },
}


class TriggerRuleStore:
    """Stores Skydive-style custom user automation triggers (`whenever X -> do Y`)."""

    def __init__(self, path: str = _RULES_PATH) -> None:
        self.path = path
        self._rules: List[Dict[str, Any]] = []
        self._load()

    def _load(self) -> None:
        try:
            if os.path.exists(self.path):
                with open(self.path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, list):
                    self._rules = [r for r in data if isinstance(r, dict)]
        except Exception:
            self._rules = []

    def _save(self) -> None:
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump(self._rules, f, indent=2)
        except Exception as e:
            log.debug(f"[DecisionRouter] Failed saving trigger rules: {e}")

    def list_rules(self) -> List[Dict[str, Any]]:
        return list(self._rules)

    def add_rule(self, trigger: str, action: str, modality: str = "voice_or_screen") -> Dict[str, Any]:
        rule = {
            "id": f"rule_{int(time.time() * 1000) % 1000000}",
            "trigger": trigger.strip(),
            "action": action.strip(),
            "modality": modality.strip() or "voice_or_screen",
            "enabled": True,
            "created_at": time.time(),
        }
        self._rules = [r for r in self._rules if r.get("trigger", "").lower() != rule["trigger"].lower()]
        self._rules.append(rule)
        self._save()
        return rule

    def remove_rule(self, rule_id_or_trigger: str) -> bool:
        key = (rule_id_or_trigger or "").strip().lower()
        before = len(self._rules)
        self._rules = [
            r for r in self._rules
            if r.get("id", "").lower() != key and key not in r.get("trigger", "").lower()
        ]
        changed = len(self._rules) != before
        if changed:
            self._save()
        return changed


def _heuristic_route(user_text: str) -> Dict[str, Any]:
    """Ultra-fast deterministic offline fallback if Decision 2 & JEV are unreachable."""
    low = (user_text or "").strip().lower()
    wants_drag = any(w in low for w in ("highlight", "select paragraph", "select this", "drag", "mark this paragraph"))
    if any(w in low for w in ("draw", "sketch", "whiteboard", "plain board", "grid board", "diagram", "graph", "teach me", "explain on board")):
        strategy = "teach_whiteboard"
    elif any(w in low for w in ("how do i", "show me where", "where is the", "circle the", "guide me", "which button")):
        strategy = "screen_guidance"
    elif re.match(r"^(minimize|maximize|close|restore|mute|unmute|pause|play|volume up|volume down)\b", low) and "and " not in low:
        strategy = "fast_os_command"
    elif any(w in low for w in ("open ", "click ", "pdf", "whatsapp", "highlight ", "folder", "search ", "scroll ", "type ")):
        strategy = "autonomous_desktop"
    else:
        strategy = "conversation_only"

    risk = "confirm_sensitive" if any(w in low for w in ("send whatsapp", "send email", "delete ", "remove file", "call ")) else "safe_auto"
    return {
        "engine": "local_heuristic",
        "latency_ms": 0.2,
        "execution_strategy": strategy,
        "confidence": 0.72,
        "requires_drag_selection": wants_drag,
        "needs_screen_grounding": strategy in ("autonomous_desktop", "screen_guidance") or wants_drag,
        "risk_gate": risk,
        "matched_rules": [],
    }


class DecisionRouter:
    """Unified Google Decision 2 API router with JEV & heuristic fallback."""

    def __init__(self) -> None:
        self._client = None
        self._warmed = False
        self.rules = TriggerRuleStore()

    async def warm_up(self) -> bool:
        """Warms TLS + HTTP connection to Decision 2 once at boot (~1.5s background)."""
        if self._warmed:
            return True
        try:
            await self.route_turn("hello", timeout_s=5.0)
            self._warmed = True
            return True
        except Exception:
            return False

    def _get_client(self):
        if self._client is not None:
            return self._client
        api_key = os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY")
        if not api_key:
            return None
        from google import genai
        self._client = genai.Client(api_key=api_key, http_options={"api_version": "v1beta"})
        return self._client

    @staticmethod
    def _build_turn_input(
        user_text: str,
        active_window: str = "",
        ocr_snippet: str = "",
        screenshot_b64: Optional[str] = None,
        mime_type: str = "image/jpeg",
    ) -> Any:
        parts = [f"USER_REQUEST: {user_text.strip()}"]
        if active_window:
            parts.append(f"ACTIVE_WINDOW: {active_window.strip()[:180]}")
        if ocr_snippet:
            parts.append(f"VISIBLE_SCREEN_OCR:\n{ocr_snippet.strip()[:1200]}")
        text_block = "\n".join(parts)
        if screenshot_b64:
            return [
                {"type": "text", "text": text_block},
                {"type": "image", "data": screenshot_b64, "mime_type": mime_type},
            ]
        return text_block

    async def route_turn(
        self,
        user_text: str,
        active_window: str = "",
        ocr_snippet: str = "",
        screenshot_b64: Optional[str] = None,
        timeout_s: float = 4.0,
    ) -> Dict[str, Any]:
        """Routes a user turn cleanly using Google Decision 2 (`gemini-decision-2`)."""
        clean_text = (user_text or "").strip()
        if not clean_text:
            return _heuristic_route("")

        t0 = time.perf_counter()
        client = await asyncio.to_thread(self._get_client)
        if client is not None:
            questions = dict(_TURN_QUESTIONS)
            enabled_rules = [r for r in self.rules.list_rules() if r.get("enabled")]
            for idx, r in enumerate(enabled_rules[:4]):
                questions[f"custom_rule_{idx}"] = {
                    "type": "noul",
                    "instructions": f"Does the user input trigger rule '{r['trigger']}'?",
                }
            payload_input = self._build_turn_input(
                clean_text, active_window=active_window, ocr_snippet=ocr_snippet, screenshot_b64=screenshot_b64
            )
            try:
                resp = await asyncio.wait_for(
                    client.aio.decisions.create(
                        model=DECISION_MODEL,
                        input=payload_input,
                        questions=questions,
                    ),
                    timeout=timeout_s,
                )
                answers = resp.answers or {}
                strat_ans = answers.get("execution_strategy")
                drag_ans = answers.get("requires_drag_selection")
                screen_ans = answers.get("needs_screen_grounding")
                risk_ans = answers.get("risk_gate")

                matched_rules = []
                for idx, r in enumerate(enabled_rules[:4]):
                    rans = answers.get(f"custom_rule_{idx}")
                    if rans and float(getattr(rans, "noul", 0.0)) >= 0.72:
                        matched_rules.append({"rule": r, "prob": float(rans.noul)})

                res = {
                    "engine": DECISION_MODEL,
                    "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
                    "execution_strategy": getattr(strat_ans, "choice", "conversation_only"),
                    "confidence": float(getattr(strat_ans, "confidence", 0.0)),
                    "probabilities": dict(getattr(strat_ans, "probabilities", {}) or {}),
                    "requires_drag_selection": float(getattr(drag_ans, "noul", 0.0)) >= 0.55,
                    "drag_prob": float(getattr(drag_ans, "noul", 0.0)),
                    "needs_screen_grounding": float(getattr(screen_ans, "noul", 0.0)) >= 0.55,
                    "risk_gate": getattr(risk_ans, "choice", "safe_auto"),
                    "matched_rules": matched_rules,
                }
                log.info(
                    f"🧭 [Decision2] strategy={res['execution_strategy']} ({res['confidence']:.2f}) "
                    f"drag={res['requires_drag_selection']} in {res['latency_ms']}ms"
                )
                return res
            except Exception as e:
                log.warning(f"[DecisionRouter] Decision 2 failed ({e}); trying fallback.")

        # Secondary fallback: JEV (SystemOneReflex) if configured
        try:
            from core.system_one_reflex import system_one_reflex
            if system_one_reflex.is_enabled():
                jev = await system_one_reflex.evaluate_turn(clean_text)
                if jev:
                    fallback = _heuristic_route(clean_text)
                    cat = jev.get("action_category", "none")
                    if cat == "window_control" and jev.get("action_category_conf", 0) >= 0.75:
                        fallback["execution_strategy"] = "fast_os_command"
                    elif cat in ("open_app", "ui_click", "add_paste") and fallback["execution_strategy"] == "conversation_only":
                        fallback["execution_strategy"] = "autonomous_desktop"
                    fallback["engine"] = "jev-latest"
                    fallback["latency_ms"] = round((time.perf_counter() - t0) * 1000, 1)
                    return fallback
        except Exception as e:
            log.debug(f"[DecisionRouter] JEV fallback skipped: {e}")

        return _heuristic_route(clean_text)

    async def evaluate_step(
        self,
        goal: str,
        step_summary: str,
        screenshot_b64: str,
        ocr_snippet: str = "",
        mime_type: str = "image/jpeg",
        timeout_s: float = 3.0,
    ) -> Dict[str, Any]:
        """Multimodal Decision 2 check: verifies if an autonomous desktop step reached its goal."""
        t0 = time.perf_counter()
        client = await asyncio.to_thread(self._get_client)
        if client is None:
            return {
                "engine": "local_heuristic",
                "goal_complete": False,
                "goal_prob": 0.0,
                "next_decision": "continue_next_step",
                "latency_ms": 0.0,
            }
        try:
            prompt_text = (
                f"GOAL: {goal}\nRECENT_STEPS: {step_summary}\n"
                f"OCR_EXCERPT:\n{(ocr_snippet or '')[:900]}"
            )
            resp = await asyncio.wait_for(
                client.aio.decisions.create(
                    model=DECISION_MODEL,
                    input=[
                        {"type": "text", "text": prompt_text},
                        {"type": "image", "data": screenshot_b64, "mime_type": mime_type},
                    ],
                    questions=_STEP_VERIFY_QUESTIONS,
                ),
                timeout=timeout_s,
            )
            answers = resp.answers or {}
            done_ans = answers.get("goal_complete")
            next_ans = answers.get("next_decision")
            prob = float(getattr(done_ans, "noul", 0.0))
            return {
                "engine": DECISION_MODEL,
                "goal_complete": prob >= 0.76,
                "goal_prob": prob,
                "next_decision": getattr(next_ans, "choice", "continue_next_step"),
                "next_confidence": float(getattr(next_ans, "confidence", 0.0)),
                "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
            }
        except Exception as e:
            log.debug(f"[DecisionRouter] evaluate_step fallback: {e}")
            return {
                "engine": "fallback",
                "goal_complete": False,
                "goal_prob": 0.0,
                "next_decision": "continue_next_step",
                "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
            }


decision_router = DecisionRouter()
