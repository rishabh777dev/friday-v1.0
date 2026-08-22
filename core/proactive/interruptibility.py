import logging
import ctypes
import ctypes.wintypes
import win32gui

logger = logging.getLogger(__name__)

class InterruptibilityEngine:
    """
    An alert priority scoring engine that decides whether Friday should interrupt the user.
    """
    def __init__(self) -> None:
        pass

    def score_interruptibility(self) -> float:
        """
        Returns a float 0.0-1.0 representing how interruptible the user is.
        0.0 = DO NOT INTERRUPT (e.g., gaming, presenting)
        1.0 = Highly interruptible (e.g., idle on desktop)
        """
        try:
            hwnd = win32gui.GetForegroundWindow()
            if hwnd:
                window_title = win32gui.GetWindowText(hwnd).lower()
                
                # Check for full-screen games, presentations, or meetings
                do_not_disturb_keywords = [
                    "powerpoint slide show", 
                    "zoom meeting", 
                    "teams", 
                    "netflix", 
                    "youtube",
                    "league of legends",
                    "valorant"
                ]
                
                if any(kw in window_title for kw in do_not_disturb_keywords):
                    return 0.0
                    
                # Standard active work context
                return 0.5
        except Exception as e:
            logger.warning(f"Failed to check foreground window context: {e}")
            
        # Default to fully interruptible if we can't determine context
        return 1.0

    def should_interrupt(self, alert_severity: str) -> bool:
        """
        Decide whether to interrupt based on alert severity and current context score.
        """
        if alert_severity == 'critical':
            return True
            
        score = self.score_interruptibility()
        
        if alert_severity == 'warning':
            return score > 0.4
            
        if alert_severity == 'info':
            return score > 0.8
            
        return False
