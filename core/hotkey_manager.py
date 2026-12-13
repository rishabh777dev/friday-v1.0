import ctypes
import ctypes.wintypes
import threading
import logging
from typing import Callable, Optional

logger = logging.getLogger(__name__)

HOTKEY_ID_MUTE = 1
HOTKEY_ID_DASHBOARD = 2
MOD_CTRL = 0x0002
MOD_SHIFT = 0x0004
VK_SPACE = 0x20
VK_D = 0x44

WM_HOTKEY = 0x0312
WM_QUIT = 0x0012

class HotkeyManager:
    """
    A global Windows hotkey manager that registers system-wide toggles.
    Supports seamless callback rebinding across LiveKit job sessions.
    """
    def __init__(self) -> None:
        self._thread: Optional[threading.Thread] = None
        self._running = False
        self._lock = threading.Lock()
        self._on_toggle_mute: Optional[Callable[[], None]] = None
        self._on_toggle_dashboard: Optional[Callable[[], None]] = None
        self._user32 = ctypes.windll.user32

    def start(self, on_toggle_mute_callback: Callable[[], None], on_toggle_dashboard_callback: Optional[Callable[[], None]] = None) -> None:
        """Start or rebind the hotkey manager in a background thread."""
        with self._lock:
            self._on_toggle_mute = on_toggle_mute_callback
            self._on_toggle_dashboard = on_toggle_dashboard_callback
            if self._running and self._thread and self._thread.is_alive():
                logger.info("HotkeyManager callbacks rebound to active session.")
                return

            self._running = True
            self._thread = threading.Thread(target=self._message_pump, daemon=True, name="HotkeyPumpThread")
            self._thread.start()
            logger.info("HotkeyManager background thread started.")

    def stop(self) -> None:
        """Stop the hotkey manager cleanly and unregister hotkeys."""
        with self._lock:
            if not self._running:
                return
            self._running = False
            thread = self._thread
            if thread and thread.ident:
                try:
                    self._user32.PostThreadMessageW(thread.ident, WM_QUIT, 0, 0)
                except Exception:
                    pass
        if thread and thread.is_alive() and threading.current_thread() is not thread:
            thread.join(timeout=1.5)
        logger.info("HotkeyManager stopped.")

    def _message_pump(self) -> None:
        """Dedicated daemon thread for the Windows message pump."""
        if not self._user32.RegisterHotKey(None, HOTKEY_ID_MUTE, MOD_CTRL | MOD_SHIFT, VK_SPACE):
            logger.warning("Could not register Ctrl+Shift+Space hotkey (may already be registered).")
        else:
            logger.info("Successfully registered Ctrl+Shift+Space hotkey.")

        if not self._user32.RegisterHotKey(None, HOTKEY_ID_DASHBOARD, MOD_CTRL | MOD_SHIFT, VK_D):
            logger.warning("Could not register Ctrl+Shift+D hotkey (may already be registered).")
        else:
            logger.info("Successfully registered Ctrl+Shift+D hotkey.")

        msg = ctypes.wintypes.MSG()
        while self._running:
            bRet = self._user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
            if bRet == 0 or bRet == -1:
                break

            if msg.message == WM_HOTKEY:
                if msg.wParam == HOTKEY_ID_MUTE and self._on_toggle_mute:
                    try:
                        self._on_toggle_mute()
                    except Exception as e:
                        logger.error(f"Error in on_toggle_mute callback: {e}", exc_info=True)
                elif msg.wParam == HOTKEY_ID_DASHBOARD and self._on_toggle_dashboard:
                    try:
                        self._on_toggle_dashboard()
                    except Exception as e:
                        logger.error(f"Error in on_toggle_dashboard callback: {e}", exc_info=True)

            self._user32.TranslateMessage(ctypes.byref(msg))
            self._user32.DispatchMessageW(ctypes.byref(msg))

        try:
            self._user32.UnregisterHotKey(None, HOTKEY_ID_MUTE)
            self._user32.UnregisterHotKey(None, HOTKEY_ID_DASHBOARD)
        except Exception:
            pass
        logger.info("Hotkeys unregistered.")

# Global singleton instance
hotkey_manager = HotkeyManager()
