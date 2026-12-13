"""
FRIDAY Autonomous Safety and Action Guardrail Engine
Stark Industries Two-Phase Authorization Protocol
"""
import time
import uuid
import logging
from enum import Enum
from typing import Dict, Any, Optional, Tuple, NamedTuple, Callable

log = logging.getLogger(__name__)

class RiskLevel(Enum):
    SAFE = 0       # Read operations, app opening, status checks (Auto-execute)
    CAUTION = 1    # Low-impact state changes (Screen lock, clearing background cache)
    SENSITIVE = 2  # Messages, calls, file deletion (Explicit authorization required)
    DANGEROUS = 3  # OS destruction, critical process termination (Hard blocked)

class SafetyResult(NamedTuple):
    allowed: bool
    risk_level: RiskLevel
    reason: str
    requires_confirmation: bool
    confirmation_prompt: Optional[str] = None
    action_id: Optional[str] = None

# Critical OS processes that must never be terminated
FORBIDDEN_PROCESSES = {
    "explorer.exe", "explorer", "dwm.exe", "dwm", "csrss.exe", "csrss",
    "smss.exe", "services.exe", "lsass.exe", "winlogon.exe", "system",
    "svchost.exe", "registry", "fontdrvhost.exe"
}

# Critical system directories that must never be deleted
FORBIDDEN_PATHS = {
    r"c:\windows", r"c:\windows\system32", r"c:\program files",
    r"c:\program files (x86)", r"c:\users\default"
}

class SafetyEngine:
    """
    Evaluates actions against safety guardrails, manages a 30-second TTL
    pending action queue, and handles user authorization tokens.
    """
    def __init__(self, default_ttl: float = 30.0):
        self.default_ttl = default_ttl
        self._pending: Dict[str, Dict[str, Any]] = {}

    def _cleanup_expired(self) -> None:
        """Purges expired pending actions from the queue."""
        now = time.time()
        expired = [aid for aid, item in self._pending.items() if item.get("expires_at", 0) < now]
        for aid in expired:
            log.info(f"Pending action {aid} expired and was purged safely.")
            del self._pending[aid]

    def evaluate_action(
        self,
        tool_name: str,
        action: str = "",
        target: str = "",
        message: str = "",
        kwargs: Optional[Dict[str, Any]] = None
    ) -> SafetyResult:
        """
        Evaluates a requested action and returns a SafetyResult with risk tier and prompt.
        """
        self._cleanup_expired()
        kw = kwargs or {}
        tool = (tool_name or "").strip().lower()
        act = (action or "").strip().lower()
        tgt = (target or kw.get("target") or "").strip().lower()
        msg = (message or kw.get("message") or "").strip()

        # 1. Critical OS Process Termination (Hard Block)
        if tool in ("system_control", "open_app", "window_control") and act in ("close", "kill", "terminate"):
            for proc in FORBIDDEN_PROCESSES:
                if proc == tgt or tgt.endswith(proc) or proc.replace(".exe", "") == tgt:
                    return SafetyResult(
                        allowed=False,
                        risk_level=RiskLevel.DANGEROUS,
                        reason=f"Cannot terminate protected Windows OS process '{tgt}'.",
                        requires_confirmation=False
                    )

        # 2. File & Directory Deletion
        if tool in ("folder_file", "filesystem") and act in ("delete", "remove", "rmdir"):
            normalized_tgt = tgt.replace("/", "\\")
            for path in FORBIDDEN_PATHS:
                if path in normalized_tgt:
                    return SafetyResult(
                        allowed=False,
                        risk_level=RiskLevel.DANGEROUS,
                        reason=f"Protected system path '{tgt}' cannot be deleted.",
                        requires_confirmation=False
                    )
            return SafetyResult(
                allowed=True,
                risk_level=RiskLevel.SENSITIVE,
                reason="File/folder deletion is irreversible.",
                requires_confirmation=True,
                confirmation_prompt=f"Sir, this will permanently delete '{target}'. Please confirm if you want me to proceed."
            )

        # 3. Mobile Outgoing Communications (WhatsApp / SMS / Call)
        if tool == "phone_control":
            if act in ("whatsapp", "send_whatsapp", "whatsapp_message", "wa"):
                recip = target or kw.get("target") or kw.get("number") or "the recipient"
                clean_preview = f"'{msg}'" if msg else "your message"
                return SafetyResult(
                    allowed=True,
                    risk_level=RiskLevel.SENSITIVE,
                    reason="External communication requires authorization.",
                    requires_confirmation=True,
                    confirmation_prompt=f"Sir, I have prepared the WhatsApp message to {recip}: {clean_preview}. Shall I send it now?"
                )
            elif act in ("send_sms", "sms", "text"):
                recip = target or kw.get("number") or "the recipient"
                clean_preview = f"'{msg}'" if msg else "your text"
                return SafetyResult(
                    allowed=True,
                    risk_level=RiskLevel.SENSITIVE,
                    reason="External SMS dispatch requires authorization.",
                    requires_confirmation=True,
                    confirmation_prompt=f"Sir, I have prepared the SMS to {recip}: {clean_preview}. Shall I send it?"
                )
            elif act in ("call", "dial", "phone_call"):
                recip = target or kw.get("number") or "the contact"
                return SafetyResult(
                    allowed=True,
                    risk_level=RiskLevel.SENSITIVE,
                    reason="Outgoing voice call requires authorization.",
                    requires_confirmation=True,
                    confirmation_prompt=f"Sir, placing an outgoing call to {recip}. Should I dial?"
                )

        # 4. Email Dispatch
        if tool in ("comms_and_reminders", "system_tools") and act in ("send_email", "email", "mail"):
            recip = target or kw.get("target") or "the recipient"
            subj = kw.get("subject", "no subject")
            return SafetyResult(
                allowed=True,
                risk_level=RiskLevel.SENSITIVE,
                reason="Sending email requires authorization.",
                requires_confirmation=True,
                confirmation_prompt=f"Sir, I have prepared the email to {recip} regarding '{subj}'. Shall I send it now?"
            )

        # Default: All read, navigation, screenshot, and app launch operations are SAFE
        return SafetyResult(
            allowed=True,
            risk_level=RiskLevel.SAFE,
            reason="Standard read-only or reversible operation.",
            requires_confirmation=False
        )

    def register_pending_action(
        self,
        tool_name: str,
        func: Callable,
        args: tuple = (),
        kwargs: Optional[dict] = None,
        description: str = ""
    ) -> str:
        """Holds an action in the authorization queue for up to 30 seconds."""
        self._cleanup_expired()
        action_id = f"act_{uuid.uuid4().hex[:6]}"
        self._pending[action_id] = {
            "id": action_id,
            "tool_name": tool_name,
            "func": func,
            "args": args,
            "kwargs": kwargs or {},
            "description": description,
            "created_at": time.time(),
            "expires_at": time.time() + self.default_ttl
        }
        log.info(f"Safety Guard held action {action_id} ('{description}') pending authorization.")
        return action_id

    def get_latest_pending(self) -> Optional[Dict[str, Any]]:
        """Retrieves the most recent pending action if still valid."""
        self._cleanup_expired()
        if not self._pending:
            return None
        return max(self._pending.values(), key=lambda x: x["created_at"])

    async def execute_pending_async(self, action_id: Optional[str] = None) -> Tuple[bool, str]:
        """Asynchronously authorizes and executes the held action."""
        self._cleanup_expired()
        pending = None
        if action_id and action_id in self._pending:
            pending = self._pending.pop(action_id)
        elif not action_id and self._pending:
            latest = self.get_latest_pending()
            if latest:
                pending = self._pending.pop(latest["id"])

        if not pending:
            return False, "No pending action found or authorization timed out, Sir."

        import asyncio
        import inspect

        func = pending["func"]
        args = pending["args"]
        kwargs = pending["kwargs"]

        try:
            # Unwrap LiveKit FunctionTool wrappers if present
            raw_func = getattr(func, "_func", None) or getattr(func, "func", None) or getattr(func, "__wrapped__", None) or func
            if inspect.iscoroutinefunction(raw_func):
                res = await raw_func(*args, **kwargs)
            elif inspect.iscoroutinefunction(func):
                res = await func(*args, **kwargs)
            else:
                res = await asyncio.to_thread(func, *args, **kwargs)
                if inspect.isawaitable(res):
                    res = await res
            return True, str(res)
        except Exception as e:
            log.error(f"Error executing confirmed action: {e}")
            return False, f"Action execution error: {e}"

    def cancel_action(self, action_id: Optional[str] = None) -> str:
        """Discards a held action."""
        self._cleanup_expired()
        if action_id and action_id in self._pending:
            del self._pending[action_id]
            return "Action cancelled safely, Sir. No changes were made."
        elif self._pending:
            latest = self.get_latest_pending()
            if latest:
                del self._pending[latest["id"]]
                return "Action cancelled safely, Sir. No changes were made."
        return "No pending actions to cancel, Sir."

    def has_pending(self) -> bool:
        self._cleanup_expired()
        return len(self._pending) > 0

# Global Singleton Instance
safety_guard = SafetyEngine()
