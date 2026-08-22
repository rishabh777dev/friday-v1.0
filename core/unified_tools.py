import asyncio
import logging
from livekit.agents import function_tool, RunContext

from skills.system_control.open_app import open_app, close_app
from skills.system_control.folder_file import folder_file
from skills.system_control.scroll import scroll
from skills.system_control.input_engine import (
    get_active_window_details, click_screen_point, type_text_instant,
    dispatch_system_hotkey, find_child_control_by_name
)
from core.vision.screen_engine import (
    analyze_screen_with_vision, locate_ui_element_on_screen
)
from skills.productivity.spotify_interact import (
    spotify_play_pause, spotify_next, spotify_previous,
    spotify_volume, spotify_search_play, spotify_get_current,
    spotify_create_playlist, spotify_shuffle, spotify_repeat,
    spotify_queue, spotify_like_song, spotify_unlike_song,
    spotify_seek
)
from skills.productivity.browser_interact import (
    browser_open_url, browser_search_google, browser_navigate,
    browser_search_youtube, browser_play_youtube_video, browser_open_youtube
)
from skills.productivity.reminder import set_reminder
from skills.system_control.memory_tools import (
    remember_user_detail, recall_memory, diagnose_system_status, record_learned_lesson
)
from tools.system_tools import get_weather, send_email
from core.diagnostic_logger import trace_tool
from datetime import datetime

from core.guardrails.safety_engine import safety_guard

log = logging.getLogger(__name__)

@function_tool()
@trace_tool
async def get_datetime(context: RunContext) -> str:
    """Get the current date and time in Indian Standard Time (IST)."""
    current = datetime.now()
    return f"Date: {current.strftime('%B %d, %Y')}, Time: {current.strftime('%I:%M %p')} (IST)"

@function_tool()
@trace_tool
async def system_control(context: RunContext, action: str, target: str = "") -> str:
    """
    Primary desktop OS control: Open ANY app, software, tool, or game installed on Windows dynamically.
    - action: 'open' (target=app name like 'claude', 'canva', 'antigravity', 'vs code', 'spotify', 'calculator', 'chrome', etc.)
    - action: 'close' (target=window title)
    - action: 'scroll_up' / 'scroll_down'
    - action: 'folder_file' (target=command like 'open Downloads' or 'delete file.txt')
    """
    action = action.strip().lower()
    
    # ─── Safety Guardrail Check ───
    safety_check = safety_guard.evaluate_action(
        tool_name="system_control" if action != "folder_file" else "folder_file",
        action=action if action != "folder_file" else target.split()[0] if target else "",
        target=target
    )
    if not safety_check.allowed:
        if safety_check.prompt:
            return safety_check.prompt
        return f"Blocked by Safety Guard: {safety_check.reason}"

    if action == "open":
        return await open_app(context, target)
    elif action == "close":
        return await close_app(context, target)
    elif action == "scroll_up":
        return await asyncio.to_thread(scroll, "up", 500)
    elif action == "scroll_down":
        return await asyncio.to_thread(scroll, "down", 500)
    elif action in ("folder_file", "file", "folder"):
        return await folder_file(target)
    return f"Unknown system action: {action}"

@function_tool()
@trace_tool
async def browser_control(context: RunContext, action: str, query: str = "", url: str = "") -> str:
    """
    Web search and YouTube control ONLY when user explicitly asks to search the web or YouTube.
    - action: 'search_google' (query='search keywords' - use ONLY when user asks to search Google/web)
    - action: 'search_youtube' (query='video title')
    - action: 'open_youtube'
    - action: 'open_url' (url='https://...')
    - action: 'navigate' (query='back'/'forward'/'refresh')
    """
    action = action.strip().lower()
    clean_query = query.strip()

    # Safety Redirection: If model mistakenly routed "open <app>" to search_google, redirect to system_control
    if action in ("search_google", "google", "search") and clean_query.lower().startswith("open "):
        app_target = clean_query[5:].strip()
        log.info(f"⚡ Smart Redirect: Routed '{clean_query}' from browser_control to system_control(open, '{app_target}')")
        return await system_control(context, "open", app_target)

    if action in ("search_google", "google", "search"):
        return await browser_search_google(context, query)
    elif action in ("search_youtube", "youtube_search"):
        return await browser_search_youtube(context, query)
    elif action in ("open_youtube", "youtube"):
        return await browser_open_youtube(context)
    elif action in ("open_url", "url", "open"):
        return await browser_open_url(context, url or query)
    elif action == "navigate":
        return await browser_navigate(context, query)
    return f"Unknown browser action: {action}"

@function_tool()
@trace_tool
async def screen_awareness(context: RunContext, action: str, query: str = "", target: str = "active_window") -> str:
    """
    Look at the computer screen, analyze active window, diagnose visual bugs, or read text.
    - action: 'analyze' (query='what is on my screen / what error is this'), 'active_window' (get active app title/status), 'locate' (query='button or UI label name to find')
    - target: 'active_window' (default for speed) or 'full_screen'
    """
    action = action.strip().lower()
    active_only = (target != "full_screen")

    if action in ("analyze", "see", "read", "inspect", "look"):
        prompt_q = query or "Describe what is currently on the screen and any important status/code/errors."
        return await analyze_screen_with_vision(prompt_q, active_window_only=active_only)

    elif action in ("active_window", "status", "window"):
        win = await asyncio.to_thread(get_active_window_details)
        return f"Active Window: '{win['title']}' (PID: {win['pid']}, Dimensions: {win['width']}x{win['height']})"

    elif action in ("locate", "find"):
        res = await locate_ui_element_on_screen(query, active_window_only=active_only)
        if res.get("found"):
            return f"Found '{query}' at screen coordinates ({res['x']}, {res['y']})"
        return f"Could not visually locate '{query}' on screen."

    return f"Unknown screen awareness action: {action}"

@function_tool()
@trace_tool
async def screen_action(context: RunContext, action: str, target: str = "", text: str = "", coords: str = "") -> str:
    """
    Perform direct computer actions: click buttons, type text instantly, or trigger hotkeys.
    - action: 'click' (target='button name' or coords='x,y'), 'double_click', 'type' (text='string to paste'), 'hotkey' (target='ctrl+s' / 'alt+tab' / 'enter' / 'win+d')
    """
    action = action.strip().lower()

    if action in ("click", "double_click", "right_click"):
        is_double = (action == "double_click")
        is_right = (action == "right_click")

        if coords:
            try:
                parts = [int(p.strip()) for p in coords.split(",")]
                return await asyncio.to_thread(click_screen_point, parts[0], parts[1], double_click=is_double, right_click=is_right)
            except Exception as e:
                return f"Invalid coordinates '{coords}': {e}"

        if target:
            win = await asyncio.to_thread(get_active_window_details)
            hwnd = win.get("hwnd", 0)
            uia_coords = await asyncio.to_thread(find_child_control_by_name, hwnd, target)
            if uia_coords:
                return await asyncio.to_thread(click_screen_point, uia_coords[0], uia_coords[1], double_click=is_double, right_click=is_right)

            vision_res = await locate_ui_element_on_screen(target, active_window_only=True)
            if vision_res.get("found"):
                return await asyncio.to_thread(click_screen_point, vision_res["x"], vision_res["y"], double_click=is_double, right_click=is_right)

            return f"Unable to locate '{target}' via UI Automation or Vision."

    elif action in ("type", "paste", "write"):
        return await asyncio.to_thread(type_text_instant, text)

    elif action in ("hotkey", "press", "key"):
        return await asyncio.to_thread(dispatch_system_hotkey, target or text)

    return f"Unknown screen action: {action}"

@function_tool()
@trace_tool
async def media_control(context: RunContext, action: str, query: str = "", volume: int = 50, state: bool = True, mode: str = "context", seconds: int = 30) -> str:
    """
    Control Spotify and media playback.
    - action: 'play_pause', 'next', 'previous', 'volume' (volume=0-100), 'search_play' (query='song/artist/playlist'), 'get_current', 'queue' (query='song name'), 'shuffle' (state=True/False), 'repeat' (mode='track'/'context'/'off'), 'like', 'unlike', 'seek' (seconds=30 or -30), 'create_playlist' (query='playlist name')
    """
    action = action.strip().lower()
    if action in ("play_pause", "play", "pause", "toggle", "resume"):
        return await spotify_play_pause(context)
    elif action in ("next", "skip"):
        return await spotify_next(context)
    elif action in ("previous", "prev", "back"):
        return await spotify_previous(context)
    elif action == "volume":
        return await spotify_volume(context, volume)
    elif action in ("search_play", "play_song", "play_track", "play_playlist"):
        return await spotify_search_play(context, query)
    elif action in ("queue", "add_queue", "play_next"):
        return await spotify_queue(context, query)
    elif action in ("shuffle", "toggle_shuffle"):
        return await spotify_shuffle(context, state)
    elif action in ("repeat", "loop"):
        return await spotify_repeat(context, mode)
    elif action in ("like", "save", "favorite", "like_song"):
        return await spotify_like_song(context)
    elif action in ("unlike", "unsave", "remove_like"):
        return await spotify_unlike_song(context)
    elif action in ("seek", "jump", "forward", "rewind"):
        return await spotify_seek(context, seconds)
    elif action in ("get_current", "now_playing", "current", "song_info"):
        return await spotify_get_current(context)
    elif action == "create_playlist":
        return await spotify_create_playlist(context, query)
    return f"Unknown media action: {action}"

@function_tool()
@trace_tool
async def memory_control(context: RunContext, action: str, category: str = "general", topic: str = "", detail: str = "", query: str = "") -> str:
    """
    Manage long-term memory, self-diagnostics, and learned lessons.
    - action: 'remember' (category='contact/preference/habit', topic='name', detail='value'), 'recall' (query='search term'), 'diagnostics', 'record_lesson' (topic='problem', detail='solution')
    """
    action = action.strip().lower()
    if action in ("remember", "save", "store"):
        return await remember_user_detail(context, category, topic, detail)
    elif action in ("recall", "search", "get"):
        return await recall_memory(context, query or topic)
    elif action in ("diagnostics", "status", "health"):
        return await diagnose_system_status(context)
    elif action in ("record_lesson", "lesson"):
        return await record_learned_lesson(context, category or "general", topic, detail)
    return f"Unknown memory action: {action}"

@function_tool()
@trace_tool
async def comms_and_reminders(context: RunContext, action: str, target: str = "", message: str = "", subject: str = "", time_query: str = "") -> str:
    """
    Send emails, set reminders, and check weather.
    - action: 'set_reminder' (time_query='in 10 minutes to drink water'), 'send_email' (target='to_email', subject='...', message='...'), 'get_weather' (target='city name')
    """
    action = action.strip().lower()
    
    # ─── Safety Guardrail Check ───
    safety_check = safety_guard.evaluate_action(
        tool_name="comms_and_reminders",
        action=action,
        target=target,
        kwargs={"message": message, "subject": subject}
    )
    if not safety_check.allowed and not safety_check.requires_confirmation:
        return f"Blocked by Safety Guard: {safety_check.reason}"

    if action in ("set_reminder", "reminder", "remind"):
        return await set_reminder(context, time_query or message)
    elif action in ("send_email", "email", "mail"):
        return await send_email(context, target, subject, message)
    elif action in ("get_weather", "weather"):
        return await get_weather(context, target or "Delhi")
    return f"Unknown comms action: {action}"
