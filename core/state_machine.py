import time
import logging
import threading
from enum import Enum
from pathlib import Path
from typing import Callable, List, Optional

logger = logging.getLogger(__name__)

class State(Enum):
    ACTIVE = "ACTIVE"
    MUTED = "MUTED"        # Hard Privacy: completely deaf/confidential, no ambient buffer
    STANDBY = "STANDBY"    # Stark Lab Observer: voice 100% muted, silently logs ambient notes
    SLEEP = "SLEEP"        # Inactivity timeout

class FridayStateMachine:
    """
    A thread-safe state machine managing Friday's operational and attention states.
    """
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._state: State = State.ACTIVE
        self._last_interaction_time: float = time.time()
        self._last_user_query: str = ""
        self._last_user_query_time: float = 0.0
        self._callbacks: List[Callable[[str], None]] = []
        self._ambient_notes: List[str] = []
        self._ambient_file_path = Path(r"D:\Friday_Vault\daily\ambient_notes.md")
        logger.info(f"FridayStateMachine initialized in {self._state.value} state.")

    @property
    def state(self) -> str:
        with self._lock:
            return self._state.value

    @property
    def is_active(self) -> bool:
        with self._lock:
            return self._state == State.ACTIVE

    @property
    def is_muted(self) -> bool:
        with self._lock:
            return self._state == State.MUTED

    @property
    def is_standby(self) -> bool:
        with self._lock:
            return self._state == State.STANDBY

    @property
    def is_sleeping(self) -> bool:
        with self._lock:
            return self._state == State.SLEEP

    @property
    def is_silent(self) -> bool:
        """True if Friday's voice output should be suppressed (MUTED, STANDBY, or SLEEP)."""
        with self._lock:
            return self._state in (State.MUTED, State.STANDBY, State.SLEEP)

    def _transition_to(self, new_state: State) -> None:
        """Transition states and notify callbacks outside the lock to prevent reentrant deadlocks."""
        with self._lock:
            if self._state == new_state:
                return
            old_state = self._state
            self._state = new_state
            self._last_interaction_time = time.time()
            callbacks = list(self._callbacks)
            logger.info(f"State transition: {old_state.value} -> {new_state.value} at {self._last_interaction_time}")

        for callback in callbacks:
            try:
                callback(new_state.value)
            except Exception as e:
                logger.error(f"Error in state change callback: {e}", exc_info=True)

    def mute(self) -> None:
        """Transition to MUTED state (Hard Privacy: wipes ambient buffer)."""
        with self._lock:
            self._ambient_notes.clear()
        self._transition_to(State.MUTED)

    def standby(self) -> None:
        """Transition to STANDBY state (Stark Lab Observer: silent note-taker)."""
        self._transition_to(State.STANDBY)

    def unmute(self) -> None:
        """Transition to ACTIVE state."""
        self._transition_to(State.ACTIVE)

    def sleep(self) -> None:
        """Transition to SLEEP state."""
        self._transition_to(State.SLEEP)

    def add_ambient_note(self, text: str) -> None:
        """Appends a transcribed ambient line while in STANDBY mode, and logs to vault off-lock."""
        clean_text = text.strip()
        if not clean_text:
            return
        timestamp = time.strftime("%H:%M:%S")
        entry = f"[{timestamp}] {clean_text}"
        with self._lock:
            self._ambient_notes.append(entry)

        def _write_disk():
            try:
                vault_dir = self._ambient_file_path.parent
                vault_dir.mkdir(parents=True, exist_ok=True)
                date_str = time.strftime("%Y-%m-%d")
                if not self._ambient_file_path.exists() or self._ambient_file_path.stat().st_size == 0:
                    self._ambient_file_path.write_text(f"# Ambient Discussion Log ({date_str})\n\n", encoding="utf-8")
                with open(self._ambient_file_path, "a", encoding="utf-8") as f:
                    f.write(f"- `{timestamp}`: {clean_text}\n")
            except Exception as e:
                logger.debug(f"Ambient note file write notice: {e}")

        threading.Thread(target=_write_disk, daemon=True).start()

    def get_ambient_notes(self) -> List[str]:
        with self._lock:
            return list(self._ambient_notes)

    def get_ambient_summary(self) -> str:
        with self._lock:
            if not self._ambient_notes:
                return ""
            return "\n".join(self._ambient_notes)

    def clear_ambient_buffer(self) -> None:
        with self._lock:
            self._ambient_notes.clear()

    def on_state_change(self, callback: Callable[[str], None]) -> None:
        with self._lock:
            if callback not in self._callbacks:
                self._callbacks.append(callback)

    def check_inactivity(self, timeout_seconds: int = 60) -> bool:
        with self._lock:
            if self._state != State.ACTIVE:
                return False
            inactive_time = time.time() - self._last_interaction_time
            return inactive_time >= timeout_seconds

    def update_interaction_time(self) -> None:
        with self._lock:
            self._last_interaction_time = time.time()

    def set_last_user_query(self, query: str) -> None:
        with self._lock:
            self._last_user_query = query.strip()
            self._last_user_query_time = time.time()
            self._ambient_discard_until = 0.0

    def get_last_user_query(self) -> tuple[str, float]:
        with self._lock:
            return getattr(self, "_last_user_query", ""), getattr(self, "_last_user_query_time", 0.0)

    def mark_ambient_discard(self, ttl_s: float = 5.0) -> None:
        """Marks a recent [AUDIO GATE] discard so phantom tool calls from Gemini Live are blocked."""
        with self._lock:
            now = time.time()
            last_real = getattr(self, "_last_user_query_time", 0.0)
            if (now - last_real) > 1.5:
                self._ambient_discard_until = now + float(ttl_s)

    def clear_ambient_discard(self) -> None:
        with self._lock:
            self._ambient_discard_until = 0.0

    def was_recent_ambient_discard(self) -> bool:
        with self._lock:
            now = time.time()
            until = getattr(self, "_ambient_discard_until", 0.0)
            last_real = getattr(self, "_last_user_query_time", 0.0)
            if last_real > 0 and (now - last_real) <= 1.5:
                return False
            return now < until

# Global singleton instance
state_machine = FridayStateMachine()
