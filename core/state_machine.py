import time
import logging
import threading
from enum import Enum
from typing import Callable, List, Optional

logger = logging.getLogger(__name__)

class State(Enum):
    ACTIVE = "ACTIVE"
    MUTED = "MUTED"
    SLEEP = "SLEEP"

class FridayStateMachine:
    """
    A thread-safe 3-state machine managing Friday's operational states.
    States: ACTIVE, MUTED, SLEEP.
    """
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._state: State = State.ACTIVE
        self._last_interaction_time: float = time.time()
        self._callbacks: List[Callable[[str], None]] = []
        logger.info(f"FridayStateMachine initialized in {self._state.value} state.")

    @property
    def state(self) -> str:
        """Return the current state as a string."""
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
    def is_sleeping(self) -> bool:
        with self._lock:
            return self._state == State.SLEEP

    def _transition_to(self, new_state: State) -> None:
        """Internal method to transition states and notify callbacks."""
        with self._lock:
            if self._state == new_state:
                return
            old_state = self._state
            self._state = new_state
            self._last_interaction_time = time.time()
            
            logger.info(f"State transition: {old_state.value} -> {self._state.value} at {self._last_interaction_time}")
            
            # Notify callbacks
            for callback in self._callbacks:
                try:
                    callback(self._state.value)
                except Exception as e:
                    logger.error(f"Error in state change callback: {e}", exc_info=True)

    def mute(self) -> None:
        """Transition to MUTED state."""
        self._transition_to(State.MUTED)

    def unmute(self) -> None:
        """Transition to ACTIVE state."""
        self._transition_to(State.ACTIVE)

    def sleep(self) -> None:
        """Transition to SLEEP state."""
        self._transition_to(State.SLEEP)

    def on_state_change(self, callback: Callable[[str], None]) -> None:
        """Register a callback for UI bridge notifications."""
        with self._lock:
            if callback not in self._callbacks:
                self._callbacks.append(callback)

    def check_inactivity(self, timeout_seconds: int = 60) -> bool:
        """
        Check if the system has been inactive for the given timeout.
        If ACTIVE and inactive for >= timeout_seconds, returns True.
        """
        with self._lock:
            if self._state != State.ACTIVE:
                return False
            inactive_time = time.time() - self._last_interaction_time
            return inactive_time >= timeout_seconds

    def update_interaction_time(self) -> None:
        """Update the last interaction time to prevent auto-sleep."""
        with self._lock:
            self._last_interaction_time = time.time()
