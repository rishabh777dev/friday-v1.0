import asyncio
import time
import logging
import urllib.parse
import webbrowser
from typing import Optional, Dict, Any, List
from livekit.agents import function_tool, RunContext

log = logging.getLogger(__name__)

_BROWSER_EXES = {
    "opera.exe", "opera_gx.exe", "chrome.exe", "msedge.exe",
    "brave.exe", "firefox.exe", "vivaldi.exe", "arc.exe",
}


_PWA_APP_TITLES = (
    "chatgpt",
    "whatsapp",
    "spotify",
    "discord",
    "claude",
    "gemini",
    "notion",
    "perplexity",
    "openbot",
    "friday",
    "copilot",
)
_TABBED_BROWSER_MARKERS = (
    "microsoft edge",
    "google chrome",
    "mozilla firefox",
    "opera",
    "brave",
    "vivaldi",
    "comet",
    "new tab",
)


def _is_pwa_app_window(title: str, prefer_title: str = "") -> bool:
    """Returns True for standalone single-site PWAs (e.g. ChatGPT/WhatsApp) unless explicitly targeted."""
    t_clean = (title or "").strip().lower().replace("\u200b", "")
    if not t_clean:
        return False
    pt = (prefer_title or "").strip().lower().replace("\u200b", "")
    if pt and pt in t_clean:
        return False
    if any(marker in t_clean for marker in _TABBED_BROWSER_MARKERS):
        return False
    return any(t_clean == pwa or t_clean.startswith(pwa + " ") or t_clean.startswith(pwa + " -") for pwa in _PWA_APP_TITLES)


def _focus_open_browser(prefer_title: str = "") -> Optional[Dict[str, Any]]:
    """Focuses an active or open tabbed browser window, skipping standalone PWAs (like ChatGPT)."""
    from skills.system_control.window_manager import get_active_window, list_open_windows, unlock_and_set_foreground

    active = get_active_window()
    if active.get("hwnd") and active.get("exe", "").lower() in _BROWSER_EXES:
        active_title = active.get("title", "")
        if not _is_pwa_app_window(active_title, prefer_title):
            if not prefer_title or prefer_title.lower() in active_title.lower():
                return active

    windows = list_open_windows(include_minimized=True)
    browser_wins = [
        w for w in windows
        if w.get("exe", "").lower() in _BROWSER_EXES
        and not _is_pwa_app_window(w.get("title", ""), prefer_title)
    ]
    if not browser_wins:
        return None

    chosen = None
    if prefer_title:
        pt = prefer_title.lower()
        chosen = next((w for w in browser_wins if pt in w.get("title", "").lower()), None)
    if not chosen:
        # Prefer non-minimized windows carrying a standard tabbed browser suffix.
        chosen = next(
            (
                w for w in browser_wins
                if w.get("state") != "minimized"
                and any(m in (w.get("title", "").lower().replace("\u200b", "")) for m in _TABBED_BROWSER_MARKERS)
            ),
            None,
        )
    if not chosen:
        chosen = next((w for w in browser_wins if w.get("state") != "minimized"), browser_wins[0])

    if unlock_and_set_foreground(chosen["hwnd"]):
        time.sleep(0.12)
        return chosen
    return None


def _navigate_in_open_browser_or_open(url: str, prefer_title: str = "") -> str:
    """Navigates inside the currently open browser tab via Ctrl+L, or falls back to webbrowser.open."""
    from skills.system_control.input_engine import dispatch_system_hotkey, type_text_direct

    win = _focus_open_browser(prefer_title=prefer_title)
    if win:
        dispatch_system_hotkey("ctrl+l")
        time.sleep(0.10)
        type_text_direct(url)
        time.sleep(0.06)
        dispatch_system_hotkey("enter")
        return win.get("title") or win.get("exe") or "browser"

    webbrowser.open(url)
    return "default browser"


@function_tool()
async def browser_open_url(context: RunContext, url: str) -> str:
    """Open a specific URL in the active browser tab (or launch default browser if none open)."""
    if not url.startswith("http://") and not url.startswith("https://"):
        url = "https://" + url

    def _open():
        target = _navigate_in_open_browser_or_open(url)
        return f"Opened {url} in {target}."

    return await asyncio.to_thread(_open)


@function_tool()
async def browser_search_google(context: RunContext, query: str) -> str:
    """Search Google with a query inside the active browser or default browser."""
    encoded_query = urllib.parse.quote_plus(query)
    url = f"https://www.google.com/search?q={encoded_query}"

    def _open():
        target = _navigate_in_open_browser_or_open(url)
        return f"Searching Google for '{query}' in {target}."

    return await asyncio.to_thread(_open)


@function_tool()
async def browser_open_youtube(context: RunContext) -> str:
    """Focus existing YouTube tab/browser if open, or open YouTube home page."""
    def _open():
        win = _focus_open_browser(prefer_title="youtube")
        if win and "youtube" in (win.get("title") or "").lower():
            return f"Focused existing YouTube window '{win['title']}'."
        target = _navigate_in_open_browser_or_open("https://www.youtube.com", prefer_title="youtube")
        return f"Opened YouTube in {target}."
    return await asyncio.to_thread(_open)


@function_tool()
async def browser_search_youtube(context: RunContext, query: str) -> str:
    """Search YouTube for videos in the active/existing YouTube browser tab (or open one)."""
    encoded_query = urllib.parse.quote_plus(query)
    url = f"https://www.youtube.com/results?search_query={encoded_query}"

    def _open():
        target = _navigate_in_open_browser_or_open(url, prefer_title="youtube")
        return f"Searching YouTube for '{query}' in {target}."

    return await asyncio.to_thread(_open)


@function_tool()
async def browser_play_youtube_video(context: RunContext, query: str) -> str:
    """Autonomously search YouTube in the active browser AND click/play the top matching video result."""
    clean_q = (query or "").strip()
    if not clean_q:
        return "Please specify what video or song to search and play on YouTube."

    encoded_query = urllib.parse.quote_plus(clean_q)
    url = f"https://www.youtube.com/results?search_query={encoded_query}"

    target = await asyncio.to_thread(_navigate_in_open_browser_or_open, url, "youtube")
    await asyncio.sleep(2.1)

    from skills.system_control.uia_engine import find_element_bounds
    from skills.system_control.input_engine import click_screen_point, get_active_window_details
    from core.vision.screen_engine import locate_ui_element_on_screen
    from core.ui_bridge import broadcast_screen_draw

    clicked_pos = None
    first_word = next((w for w in clean_q.split() if len(w) >= 3), clean_q)
    uia_res = await asyncio.to_thread(find_element_bounds, first_word)
    win_info = await asyncio.to_thread(get_active_window_details)
    top_y = win_info["rect"][1] if win_info else 0
    if uia_res and uia_res.get("found") and uia_res["y"] > top_y + 180:
        clicked_pos = (uia_res["x"], uia_res["y"])

    if not clicked_pos:
        vis_res = await locate_ui_element_on_screen(
            f"the first main YouTube video title link or thumbnail for '{clean_q}' below the search bar (NOT an ad and NOT navigation sidebar)",
            active_window_only=True,
        )
        if vis_res and vis_res.get("found"):
            clicked_pos = (int(vis_res["x"]), int(vis_res["y"]))

    if clicked_pos:
        vx, vy = clicked_pos
        await asyncio.to_thread(click_screen_point, vx, vy, False, False, True)
        broadcast_screen_draw(action="click", x=vx, y=vy, w=48, h=48, label=clean_q, duration=1.4, color="emerald", coord_space="physical")
        return f"Searched YouTube for '{clean_q}' in {target} and clicked the top video at ({vx}, {vy})."

    return f"Opened YouTube search results for '{clean_q}' in {target}, ready for video selection."


@function_tool()
async def browser_navigate(context: RunContext, action: str) -> str:
    """
    Navigate active browser: 'refresh', 'back', 'forward', 'new_tab', 'close_tab'.
    Focuses browser window first and dispatches via atomic SendInput.
    """
    from skills.system_control.input_engine import dispatch_system_hotkey
    action_clean = action.strip().lower()

    hotkey_map = {
        "refresh": ("f5", "Refreshed browser page."),
        "reload": ("f5", "Refreshed browser page."),
        "f5": ("f5", "Refreshed browser page."),
        "back": ("alt+left", "Navigated back."),
        "previous": ("alt+left", "Navigated back."),
        "forward": ("alt+right", "Navigated forward."),
        "next": ("alt+right", "Navigated forward."),
        "new_tab": ("ctrl+t", "Opened new browser tab."),
        "tab": ("ctrl+t", "Opened new browser tab."),
        "close_tab": ("ctrl+w", "Closed current tab."),
        "close": ("ctrl+w", "Closed current tab."),
    }

    def _run():
        win = _focus_open_browser()
        if not win:
            return "No open browser window found to navigate."
        if action_clean in hotkey_map:
            hk, msg = hotkey_map[action_clean]
            dispatch_system_hotkey(hk)
            return msg
        return f"Dispatched browser navigation: {action}"

    return await asyncio.to_thread(_run)


@function_tool()
async def browser_close_tab(context: RunContext) -> str:
    """Close the current browser tab."""
    return await browser_navigate(context, "close_tab")



@function_tool()
async def browser_extract_text(context: RunContext, selector: Optional[str] = None) -> str:
    """Extract visible text from active browser."""
    from core.vision.screen_engine import analyze_screen_with_vision
    return await analyze_screen_with_vision("Read and summarize all the text visible on this webpage.", active_window_only=True)

@function_tool()
async def browser_take_screenshot(context: RunContext, filename: Optional[str] = None) -> str:
    """Capture a screenshot."""
    from core.vision.screen_engine import capture_screen_image
    img, _ = capture_screen_image()
    save_path = filename or "browser_screenshot.png"
    img.save(save_path)
    return f"Saved screenshot to {save_path}"
