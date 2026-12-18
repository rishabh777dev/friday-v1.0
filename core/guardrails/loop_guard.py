"""
core/guardrails/loop_guard.py
Detects and halts repetitive no-progress tool/UI action loops (e.g. maximizing
the same window 6x or clicking the same failing button repeatedly).
"""
import time
import threading
from typing import Any, Dict, Optional, Tuple


class ActionLoopGuard:
    """Tracks recent action attempts per window context and blocks unproductive repeats."""

    def __init__(self, window_seconds: float = 25.0, max_repeats: int = 2) -> None:
        self.window_seconds = window_seconds
        self.max_repeats = max_repeats
        self._lock = threading.Lock()
        self._history: list[Tuple[float, Tuple[str, str, str, str], bool]] = []

    @staticmethod
    def _make_key(tool: str, action: str, target: str, window_sig: str) -> Tuple[str, str, str, str]:
        return (
            (tool or "").strip().lower(),
            (action or "").strip().lower(),
            (target or "").strip().lower()[:100],
            (window_sig or "").strip().lower()[:80],
        )

    def _prune_locked(self, now: float) -> None:
        cutoff = now - self.window_seconds
        if len(self._history) > 120 or (self._history and self._history[0][0] < cutoff):
            self._history = [item for item in self._history if item[0] >= cutoff]

    def check_and_record(
        self,
        tool: str,
        action: str,
        target: str = "",
        window_sig: str = "",
        max_override: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Records an action attempt and indicates whether it should be allowed.
        Intentional countable steps like volume_up or unique coordinates bypass this check
        when distinct targets/signatures are passed.
        """
        act_l = (action or "").strip().lower()
        # Allow inherently incremental commands unless spammed 6+ times
        limit = max_override if max_override is not None else (
            5 if act_l in ("volume_up", "volume_down", "scroll", "wait") else self.max_repeats
        )
        key = self._make_key(tool, action, target, window_sig)
        now = time.monotonic()

        with self._lock:
            self._prune_locked(now)
            same_count = sum(1 for _, k, _ in self._history if k == key)
            if same_count >= limit:
                return {
                    "allowed": False,
                    "repeat_count": same_count + 1,
                    "reason": (
                        f"LoopGuard stopped repeated '{tool}:{action}' on '{target or window_sig or 'current context'}' "
                        f"({same_count} attempts in {int(self.window_seconds)}s without state progress). "
                        "Use desktop_goal / WinRT OCR / Ctrl+F search, or inform the user cleanly."
                    ),
                }
            self._history.append((now, key, True))
            return {"allowed": True, "repeat_count": same_count + 1, "reason": ""}

    def mark_last_result(self, tool: str, action: str, target: str, success: bool, window_sig: str = "") -> None:
        key = self._make_key(tool, action, target, window_sig)
        with self._lock:
            for idx in range(len(self._history) - 1, -1, -1):
                ts, k, _ = self._history[idx]
                if k == key:
                    self._history[idx] = (ts, k, bool(success))
                    break

    def reset(self) -> None:
        with self._lock:
            self._history.clear()


loop_guard = ActionLoopGuard()
