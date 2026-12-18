"""
core/live_context.py
Live Desktop, Browser URL, Memory, Alert & Standby Context Manager.
Provides non-blocking up-to-date OS awareness so FRIDAY never operates on stale boot state.
"""
import asyncio
import logging
import time
from datetime import datetime
from typing import Any, Callable, Dict, Optional

log = logging.getLogger(__name__)

BROWSER_EXES = {
    "opera.exe", "opera_gx.exe", "chrome.exe", "msedge.exe",
    "brave.exe", "firefox.exe", "vivaldi.exe", "arc.exe",
}

TRANSIENT_TITLES = {
    "",
    "task switching",
    "program manager",
    "windows input experience",
    "search",
    "start",
    "action center",
    "notification center",
    "windows default lock screen",
    "toolbarhiddenwindow",
}


class LiveContextManager:
    """Maintains a debounced live snapshot of active app, URL, open windows, and pending alerts."""

    def __init__(self) -> None:
        self._last_snapshot: Dict[str, Any] = {
            "hwnd": 0,
            "title": "",
            "exe": "",
            "url": "",
            "summary": "",
            "footer": "",
            "ts": 0.0,
        }
        self._refresh_lock = asyncio.Lock()

    def collect_sync(self, proactive_observer=None) -> Dict[str, Any]:
        """Collects active window, browser URL (if browser focused), open windows, and alerts."""
        from skills.system_control.window_manager import get_active_window, list_open_windows
        from core.ui_bridge import get_ui_config

        active = get_active_window()
        hwnd = active.get("hwnd", 0)
        title = active.get("title", "")
        exe = active.get("exe", "")

        def _is_ignored_win(t: str, ex: str = "") -> bool:
            low = (t or "").strip().lower()
            ex_l = (ex or "").strip().lower()
            return (
                "friday dynamic island" in low
                or "friday screen overlay" in low
                or low in TRANSIENT_TITLES
                or ex_l in {"mspcmanager.exe", "wispr flow.exe", "wisprflow.exe", "friday.exe"}
            )

        # If HUD or transient shell overlay (Task Switching / Program Manager / MSPCManager) holds focus, pick top real window
        if not hwnd or _is_ignored_win(title, exe):
            for w in list_open_windows(include_minimized=False):
                wt = w.get("title") or ""
                we = w.get("exe") or ""
                if not _is_ignored_win(wt, we):
                    hwnd = w["hwnd"]
                    title = wt
                    exe = we
                    break
            if _is_ignored_win(title, exe) and self._last_snapshot.get("title"):
                return dict(self._last_snapshot)

        url = ""
        if hwnd and exe.lower() in BROWSER_EXES:
            try:
                from skills.system_control.uia_engine import get_browser_address_bar_url
                url = get_browser_address_bar_url(hwnd)
            except Exception:
                url = ""

        windows = [
            w for w in list_open_windows(include_minimized=True)
            if "friday dynamic island" not in (w.get("title") or "").lower()
        ]
        apps_list = []
        for w in windows[:10]:
            name = w["title"]
            if len(name) > 42:
                name = name[:39] + "..."
            st = f"({w['state']})" if w["state"] != "visible" else ""
            apps_list.append(f"{name} {st}".strip())

        active_str = f"{title} [{exe}]" if title else "Desktop"
        url_part = f" | Active URL: {url}" if url else ""
        summary = f"Active Window: {active_str}{url_part} | Open Windows ({len(windows)}): {', '.join(apps_list)}"
        footer = f"[LIVE DESKTOP: Active='{title[:55]}' [{exe or 'os'}]{f' URL={url[:80]}' if url else ''} | Open={len(windows)}]"

        pending_alerts = []
        if proactive_observer is not None:
            try:
                pending_alerts = proactive_observer.get_pending_alerts()
            except Exception:
                pass

        ui_cfg = get_ui_config()
        snapshot = {
            "hwnd": hwnd,
            "title": title,
            "exe": exe,
            "url": url,
            "summary": summary,
            "footer": footer,
            "pending_alerts": pending_alerts,
            "ui_config": ui_cfg,
            "ts": time.time(),
        }
        self._last_snapshot = snapshot
        return snapshot

    async def refresh(self, proactive_observer=None) -> Dict[str, Any]:
        async with self._refresh_lock:
            return await asyncio.to_thread(self.collect_sync, proactive_observer)

    def get_cached_footer(self, allow_sync: bool = True) -> str:
        """Returns recent footer, optionally refreshing synchronously if stale."""
        if allow_sync and time.time() - float(self._last_snapshot.get("ts", 0.0)) > 2.0:
            try:
                self.collect_sync()
            except Exception:
                pass
        return self._last_snapshot.get("footer", "")


live_context = LiveContextManager()


def get_compact_context_footer(allow_sync: bool = True) -> str:
    return live_context.get_cached_footer(allow_sync=allow_sync)


def get_extra_context_blocks(state_machine=None, proactive_observer=None) -> str:
    """Builds concise recent episodes, reflexion lessons, pending alerts, and standby notes for prompts."""
    blocks = []
    try:
        from core.memory.memory_manager import memory_engine
        episodes = memory_engine.get_recent_episodes(limit=3)
        if episodes:
            ep_lines = []
            for ep in reversed(episodes):
                u = (ep.get("user_input") or "")[:90]
                a = (ep.get("agent_response") or "")[:90]
                if u or a:
                    ep_lines.append(f"- User: '{u}' -> FRIDAY: '{a}'")
            if ep_lines:
                blocks.append("# Recent Conversation Episodes:\n" + "\n".join(ep_lines))
    except Exception:
        pass

    try:
        from core.reflexion.reflexion_engine import reflexion_engine
        with reflexion_engine._get_connection() as conn:
            rows = conn.execute(
                "SELECT task_domain, problem_description, proven_solution FROM learned_lessons ORDER BY success_count DESC, id DESC LIMIT 4"
            ).fetchall()
        if rows:
            l_lines = [f"- [{r['task_domain']}] {r['problem_description']} -> {r['proven_solution']}" for r in rows]
            blocks.append("# Learned Execution Remedies:\n" + "\n".join(l_lines))
    except Exception:
        pass

    if state_machine is not None:
        try:
            notes = state_machine.get_ambient_notes()
            if notes:
                note_lines = [f"- {n}" for n in notes[-6:]]
                blocks.append("# Standby Ambient Notes Observed Earlier:\n" + "\n".join(note_lines))
        except Exception:
            pass

    if proactive_observer is not None:
        try:
            alerts = proactive_observer._pending_alerts
            if alerts:
                a_lines = [f"- [{a.get('severity', 'info')}] {a.get('message', '')}" for a in alerts[-3:]]
                blocks.append("# Queued System Alerts:\n" + "\n".join(a_lines))
        except Exception:
            pass

    return "\n\n".join(blocks)
