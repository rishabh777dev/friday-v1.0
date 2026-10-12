import asyncio
import logging
import time
from typing import Callable, Optional, Dict, Any, List

from core.proactive.system_monitor import SystemMonitor
from core.proactive.interruptibility import InterruptibilityEngine

logger = logging.getLogger(__name__)

class ProactiveObserver:
    """
    The main proactive event observer tying system monitors and interruptibility context together.
    """
    def __init__(self) -> None:
        self.system_monitor = SystemMonitor()
        self.interruptibility = InterruptibilityEngine()
        self._speak_callback: Optional[Callable[[str], None]] = None
        self._pending_alerts: List[Dict[str, Any]] = []
        self._last_alert_times: Dict[str, float] = {}
        self._dedup_window_seconds = 300  # 5 minutes

    async def start(self, speak_callback: Callable[[str], None]) -> None:
        """Start all watchers with the given callback for proactive speaking."""
        self._speak_callback = speak_callback
        
        # Start system monitor watcher
        await self.system_monitor.start_monitoring(self._handle_alert)
        logger.info("ProactiveObserver started.")

    def stop(self) -> None:
        """Stop all watchers."""
        self.system_monitor.stop_monitoring()
        logger.info("ProactiveObserver stopped.")

    def get_pending_alerts(self) -> List[Dict[str, Any]]:
        """Return and clear queued alerts that were not delivered."""
        alerts = list(self._pending_alerts)
        self._pending_alerts.clear()
        return alerts

    def _handle_alert(self, alert: Dict[str, Any]) -> None:
        """Process incoming alerts from monitors."""
        message = alert.get("message", "Unknown alert")
        severity = alert.get("severity", "info")

        # Deduplication check
        alert_key = alert.get("key", message)
        now = time.time()
        last_time = self._last_alert_times.get(alert_key, 0.0)
        if now - last_time < self._dedup_window_seconds:
            logger.debug(f"Alert deduplicated (too soon): {message}")
            return
            
        self._last_alert_times[alert_key] = now

        # Interruptibility check
        if self.interruptibility.should_interrupt(severity):
            if self._speak_callback:
                try:
                    self._speak_callback(message)
                except Exception as e:
                    logger.error(f"Error calling speak callback: {e}", exc_info=True)
                    self._pending_alerts.append(alert)
        else:
            logger.info(f"User not interruptible, queueing alert: {message}")
            self._pending_alerts.append(alert)
