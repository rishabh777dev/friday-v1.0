import time
import uuid
import logging
from enum import Enum
from dataclasses import dataclass
from typing import Optional, Dict, Any, Tuple

logger = logging.getLogger(__name__)

class RiskLevel(Enum):
    SAFE = "SAFE"
    CAUTION = "CAUTION"
    DANGEROUS = "DANGEROUS"

@dataclass
class SafetyResult:
    allowed: bool
    risk_level: RiskLevel
    reason: str
    requires_confirmation: bool
    prompt: Optional[str] = None

class SafetyEngine:
    """
    Guardrail safety engine for FRIDAY.
    Evaluates actions before they are executed and handles confirmation for dangerous actions.
    """
    def __init__(self, confirmation_timeout_seconds: int = 30):
        self.confirmation_timeout_seconds = confirmation_timeout_seconds
        self._pending_confirmations: Dict[str, Dict[str, Any]] = {}

    def _cleanup_expired(self) -> None:
        """Removes expired pending confirmations."""
        current_time = time.time()
        expired_ids = [
            action_id for action_id, details in self._pending_confirmations.items()
            if current_time - details.get("timestamp", 0) > self.confirmation_timeout_seconds
        ]
        for action_id in expired_ids:
            del self._pending_confirmations[action_id]

    def evaluate_action(
        self, 
        tool_name: str, 
        action: str = "", 
        target: str = "", 
        kwargs: Optional[Dict[str, Any]] = None
    ) -> SafetyResult:
        """
        Evaluates an action and returns a SafetyResult indicating if it's allowed or needs confirmation.
        """
        if kwargs is None:
            kwargs = {}
            
        action_lower = action.lower()
        target_lower = target.lower()

        # Folder/File deletion
        if tool_name == "folder_file" and action_lower == "delete":
            return SafetyResult(
                allowed=False,
                risk_level=RiskLevel.DANGEROUS,
                reason="File deletion requires explicit confirmation.",
                requires_confirmation=True,
                prompt=f"Sir, this will delete '{target}'. Do you confirm?"
            )

        # System control - core processes
        if tool_name == "system_control" and action_lower == "close":
            core_processes = ["explorer.exe", "dwm.exe", "csrss.exe", "system", "svchost.exe", "winlogon.exe"]
            if any(proc in target_lower for proc in core_processes):
                return SafetyResult(
                    allowed=False,
                    risk_level=RiskLevel.DANGEROUS,
                    reason="Cannot close core Windows system process",
                    requires_confirmation=False,
                    prompt=None
                )

        # Comms and reminders
        if tool_name == "comms_and_reminders" and action_lower == "send_email":
            return SafetyResult(
                allowed=False,
                risk_level=RiskLevel.CAUTION,
                reason="Sending emails requires confirmation to prevent accidental messages.",
                requires_confirmation=True,
                prompt=f"Sir, you are about to send an email to '{target}'. Should I proceed?"
            )

        # Shell / CLI execution
        if tool_name in ("shell", "cli", "run_command"):
            destructive_keywords = ["rmdir /s /q", "del /f", "format", "reg delete"]
            command = kwargs.get("command", "") or kwargs.get("CommandLine", "") or action
            command_lower = command.lower()
            if any(kw in command_lower for kw in destructive_keywords):
                return SafetyResult(
                    allowed=False,
                    risk_level=RiskLevel.DANGEROUS,
                    reason="Destructive shell command detected.",
                    requires_confirmation=True,
                    prompt=f"Sir, this command '{command}' performs a destructive operation. Do you confirm?"
                )

        # Safe defaults
        return SafetyResult(
            allowed=True,
            risk_level=RiskLevel.SAFE,
            reason="Action appears safe.",
            requires_confirmation=False
        )

    def register_pending_confirmation(self, action_id: str, details: Dict[str, Any]) -> str:
        """Registers an action that needs user confirmation."""
        self._cleanup_expired()
        
        details_copy = dict(details)
        details_copy["timestamp"] = time.time()
        self._pending_confirmations[action_id] = details_copy
        return action_id

    def confirm_pending_action(self, action_id: str) -> Optional[Dict[str, Any]]:
        """Confirms and returns the details of a pending action, removing it from pending."""
        self._cleanup_expired()
        if action_id in self._pending_confirmations:
            details = self._pending_confirmations.pop(action_id)
            return details
        return None

    def cancel_pending_action(self, action_id: str) -> None:
        """Cancels a pending action by removing it from the pending list."""
        self._cleanup_expired()
        if action_id in self._pending_confirmations:
            del self._pending_confirmations[action_id]

    def has_pending_confirmation(self) -> bool:
        """Returns True if there are any active pending confirmations."""
        self._cleanup_expired()
        return len(self._pending_confirmations) > 0

    def get_latest_pending(self) -> Optional[Tuple[str, Dict[str, Any]]]:
        """Returns the most recent pending confirmation, if any."""
        self._cleanup_expired()
        if not self._pending_confirmations:
            return None
        
        # Find the one with the latest timestamp
        latest_item = max(
            self._pending_confirmations.items(), 
            key=lambda item: item[1].get("timestamp", 0)
        )
        return latest_item

safety_guard = SafetyEngine()
