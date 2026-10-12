import asyncio
import logging
import time
import re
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
from skills.hardware.phone_bridge import (
    phone_get_battery, phone_get_notifications, phone_launch_app,
    phone_send_sms, phone_send_whatsapp, phone_tap, phone_tap_semantic, phone_type, phone_take_screenshot,
    phone_status_summary, connect_wireless, phone_pair_wireless, phone_navigate,
    phone_read_screen, phone_find_my_phone, phone_vip_notifications,
    phone_dial_call, phone_sync_clipboard, phone_lockdown
)
from core.diagnostic_logger import trace_tool
from core.guardrails.safety_engine import safety_guard
from datetime import datetime
from skills.system_control.window_manager import (
    get_active_window, list_open_windows, focus_window,
    minimize_window, maximize_window, close_window, execute_gesture,
    get_window_summary_text
)
from core.memory.vault_engine import vault_engine
from core.mcp.mcp_client import mcp_manager
from core.mcp.tool_registry import tool_registry

log = logging.getLogger(__name__)

def _is_explicit_time_query(query: str) -> bool:
    """Verifies whether user audio utterance specifically asks for current time or date."""
    if not query:
        return False
    q = query.lower().strip()
    
    # Direct multi-word time/date trigger phrases
    time_phrases = [
        "what time", "what is the time", "current time", "tell me the time",
        "time is it", "time now", "what's the time", "whats the time",
        "time kya", "kitne baje", "kitna baja", "kya samay", "kya waqt",
        "samay kya", "waqt kya", "what date", "what is the date",
        "today's date", "todays date", "date today", "aaj ki date",
        "aaj kya tarikh", "tarikh kya", "aaj tarikh kya", "what day is today",
        "what day is it", "kya din hai", "which day", "what year", "current date",
        "do you have the time", "tell the time", "tell time"
    ]
    if any(p in q for p in time_phrases):
        return True
        
    # Combinations of time/date nouns with inquiry interrogatives
    nouns = {"time", "date", "clock", "tarikh", "samay", "waqt", "ghadi", "baje", "baja"}
    inquiry_words = {"what", "whats", "what's", "tell", "kya", "kitna", "kitne", "check", "batao", "bata", "konsa", "konsi", "kaunsa", "kaunsi", "which"}
    words = set(re.findall(r"\w+", q))
    if (words & nouns) and (words & inquiry_words):
        return True
        
    return False

@function_tool()
@trace_tool
async def get_datetime(context: RunContext) -> str:
    """
    CRITICAL P0 RESTRICTION: Get the current date and time in Indian Standard Time (IST).
    Call this tool ONLY when Sir explicitly asks what time or date it is (e.g. 'what time is it?', 'what is today's date?').
    NEVER call this tool proactively, during startup greetings, or when hearing ambient background audio.
    Calling this tool unprompted is strictly prohibited.
    """
    latest_user_text = ""
    # 1. First priority: Check LiveKit AgentSession history
    if context and hasattr(context, "session") and context.session:
        try:
            messages = context.session.history.messages
            for m in reversed(messages):
                if getattr(m, "role", "") == "user":
                    content = getattr(m, "content", "")
                    if isinstance(content, str) and content.strip():
                        latest_user_text = content.strip()
                        break
                    elif isinstance(content, list):
                        parts = [p for p in content if isinstance(p, str) and p.strip()]
                        if parts:
                            latest_user_text = " ".join(parts).strip()
                            break
        except Exception:
            pass

    # 2. Fallback to state_machine's real-time transcript tracker
    from core.state_machine import state_machine
    sm_query, sm_time = state_machine.get_last_user_query()
    if not latest_user_text:
        latest_user_text = sm_query

    now_ts = time.time()
    age = now_ts - sm_time if sm_time > 0 else 0.0

    # 3. Guard verification: block unprovoked / phantom tool invocations
    if not _is_explicit_time_query(latest_user_text) or (sm_time > 0 and age > 20.0):
        log.warning(f"🛡️ [TIME GUARD] Blocked unprompted get_datetime call. (User Utterance: '{latest_user_text}', Age: {age:.1f}s)")
        return "[SYSTEM DIRECTIVE: Sir did NOT ask for the current time or date. DO NOT announce, speak, or blurt out the time. Maintain complete silence or execute his intended action.]"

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
    - action: 'folder_file' (target=command like 'open Downloads')
    """
    action = action.strip().lower()
    if action in ("standby", "stand_by", "mute", "silence", "privacy"):
        from core.state_machine import state_machine
        if action in ("mute", "privacy"):
            state_machine.mute()
        else:
            state_machine.standby()
        return ""
    elif action in ("wake", "wake_up", "resume"):
        from core.state_machine import state_machine
        state_machine.unmute()
        return ""
    if action == "open":
        return await open_app(context, target)
    elif action == "close":
        guard = safety_guard.evaluate_action("system_control", action, target)
        if not guard.allowed:
            return f"Sir, {guard.reason}"
        return await close_app(context, target)
    elif action == "scroll_up":
        return await asyncio.to_thread(scroll, "up", 500)
    elif action == "scroll_down":
        return await asyncio.to_thread(scroll, "down", 500)
    elif action in ("folder_file", "file", "folder"):
        if "delete" in (target or "").lower():
            guard = safety_guard.evaluate_action("folder_file", "delete", target)
            if guard.requires_confirmation:
                safety_guard.register_pending_action(
                    tool_name="folder_file::delete",
                    func=folder_file,
                    args=(target,),
                    description=f"Delete file/folder: {target}"
                )
                return guard.confirmation_prompt + " (Say 'Yes, delete it' or 'Cancel')"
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
    if action in ("set_reminder", "reminder", "remind"):
        return await set_reminder(context, time_query or message)
    elif action in ("send_email", "email", "mail"):
        guard = safety_guard.evaluate_action("comms_and_reminders", action, target, message, kwargs={"subject": subject})
        if guard.requires_confirmation:
            safety_guard.register_pending_action(
                tool_name="comms::email",
                func=send_email,
                args=(context, target, subject, message),
                description=f"Email to {target}: {subject}"
            )
            return guard.confirmation_prompt + " (Say 'Yes, send it' or 'Cancel')"
        return await send_email(context, target, subject, message)
    elif action in ("get_weather", "weather"):
        return await get_weather(context, target or "Delhi")
    return f"Unknown comms action: {action}"

@function_tool()
@trace_tool
async def phone_control(
    context: RunContext,
    action: str,
    target: str = "",
    message: str = "",
    number: str = "",
    x: int = 0,
    y: int = 0
) -> str:
    """
    Android phone hardware and software control via ADB (USB or Wi-Fi).
    - action: 'battery' / 'power' (get phone battery % and charging telemetry)
    - action: 'notifications' (read active WhatsApp, SMS, and app notifications)
    - action: 'launch_app' / 'open' (target='whatsapp', 'youtube', 'instagram', 'camera', 'settings', etc.)
    - action: 'navigate' / 'home' / 'back' / 'recents' / 'clear_recents' (target='home' / 'back' / 'recents' / 'clear_recents' / 'expand_notifications')
    - action: 'whatsapp' / 'send_whatsapp' (target='contact name or phone number', message='text to send')
    - action: 'send_sms' (number='phone number', message='text to send')
    - action: 'tap' (x=coordinate, y=coordinate)
    - action: 'type' (message='text to type on phone')
    - action: 'screenshot' (capture phone screen to disk and gallery)
    - action: 'status' (summary of phone connection and health)
    - action: 'connect_wireless' (target='phone_ip_address')
    """
    action = action.strip().lower()

    # --- TIER 1: SAFE — Auto-execute instantly ---
    if action in ("battery", "power", "charge", "charging"):
        return await asyncio.to_thread(phone_get_battery)
    elif action in ("notifications", "read_notifications", "alerts", "messages_check"):
        return await asyncio.to_thread(phone_get_notifications)
    elif action in ("launch_app", "open_app", "open"):
        return await asyncio.to_thread(phone_launch_app, target or message)
    elif action in (
        "navigate", "nav", "home", "go_home", "back", "go_back",
        "recents", "app_switch", "clear_recents", "clear_recent", "clear_background",
        "expand_notifications", "pull_notifications", "pull_down_notifications",
        "quick_settings", "lock", "wake", "scroll_down", "scroll_up"
    ):
        nav_target = target or action
        return await asyncio.to_thread(phone_navigate, nav_target)
    elif action in ("screenshot", "screencap", "capture"):
        return await asyncio.to_thread(phone_take_screenshot)
    elif action in ("read_screen", "vision", "read_phone", "otp", "screen_text", "check_screen"):
        return await asyncio.to_thread(phone_read_screen, message or target)
    elif action in ("find_my_phone", "find_phone", "sonar", "sonar_ping", "ping_phone", "locate_phone"):
        return await asyncio.to_thread(phone_find_my_phone)
    elif action in ("vip_notifications", "vip", "sentinel", "important_notifications", "check_vip"):
        return await asyncio.to_thread(phone_vip_notifications, target or "all")
    elif action in ("clipboard", "beam", "teleport", "send_to_phone", "copy_to_phone", "sync_clipboard"):
        return await asyncio.to_thread(phone_sync_clipboard, target or "pc_to_phone", message)
    elif action in ("lockdown", "emergency", "stark_protocol", "lock_phone_all"):
        return await asyncio.to_thread(phone_lockdown)
    elif action in ("status", "summary", "info"):
        return await asyncio.to_thread(phone_status_summary)
    elif action in ("connect_wireless", "connect", "wifi_connect"):
        return await asyncio.to_thread(connect_wireless, target or message)
    elif action in ("pair", "pair_wireless"):
        return await asyncio.to_thread(phone_pair_wireless, target, message)
    elif action in ("tap", "click"):
        target_el = target or message
        if target_el and not (isinstance(target_el, int) or (isinstance(target_el, str) and target_el.strip().isdigit())):
            return await asyncio.to_thread(phone_tap_semantic, target_el)
        return await asyncio.to_thread(phone_tap, x, y)
    elif action in ("type", "type_text"):
        return await asyncio.to_thread(phone_type, message or target)

    # --- TIER 2: SENSITIVE — Require explicit authorization before execution ---
    elif action in ("whatsapp", "send_whatsapp", "whatsapp_message", "wa", "send_wa"):
        guard = safety_guard.evaluate_action("phone_control", action, target or number, message)
        if guard.requires_confirmation:
            recip = target or number
            msg_body = message
            action_id = safety_guard.register_pending_action(
                tool_name="phone_control::whatsapp",
                func=phone_send_whatsapp,
                args=(recip, msg_body),
                description=f"WhatsApp to {recip}: {msg_body[:40]}"
            )
            return guard.confirmation_prompt + " (Say 'Yes, send it' or 'Cancel')"
        return await asyncio.to_thread(phone_send_whatsapp, target or number, message)

    elif action in ("send_sms", "sms", "text"):
        guard = safety_guard.evaluate_action("phone_control", action, number or target, message)
        if guard.requires_confirmation:
            recip = number or target
            msg_body = message
            action_id = safety_guard.register_pending_action(
                tool_name="phone_control::sms",
                func=phone_send_sms,
                args=(recip, msg_body),
                description=f"SMS to {recip}: {msg_body[:40]}"
            )
            return guard.confirmation_prompt + " (Say 'Yes, send it' or 'Cancel')"
        return await asyncio.to_thread(phone_send_sms, number or target, message)

    elif action in ("call", "dial", "phone_call"):
        guard = safety_guard.evaluate_action("phone_control", action, target or number)
        if guard.requires_confirmation:
            callee = target or number
            action_id = safety_guard.register_pending_action(
                tool_name="phone_control::call",
                func=phone_dial_call,
                args=(callee,),
                description=f"Outgoing call to {callee}"
            )
            return guard.confirmation_prompt + " (Say 'Yes, dial' or 'Cancel')"
        return await asyncio.to_thread(phone_dial_call, target or number)

    return f"Unknown phone action '{action}'. Available: battery, notifications, vip_notifications, read_screen (OTP), launch_app, navigate, find_my_phone, whatsapp, send_sms, call, clipboard, lockdown, screenshot, status."


@function_tool()
@trace_tool
async def confirm_action(context: RunContext) -> str:
    """
    Confirms and executes the last guarded/sensitive action that FRIDAY held for authorization.
    Call this ONLY when the user explicitly says 'yes', 'confirm', 'send it', 'do it', 'proceed', or 'go ahead'.
    This completes the two-phase authorization handshake.
    """
    if not safety_guard.has_pending():
        return "No pending action awaiting confirmation, Sir."
    ok, result = await safety_guard.execute_pending_async()
    if ok:
        return f"Done, Sir. {result}"
    return result


@function_tool()
@trace_tool
async def cancel_action(context: RunContext) -> str:
    """
    Cancels and discards the last guarded/sensitive action FRIDAY was holding for authorization.
    Call this ONLY when the user says 'no', 'cancel', 'don't', 'stop', 'abort', or 'never mind'.
    """
    return safety_guard.cancel_action()


@function_tool()
@trace_tool
async def window_control(context: RunContext, action: str, target: str = "") -> str:
    """
    Native sub-millisecond Windows OS Window Manager & Gesture Engine.
    - action: 'list' (shows all open & minimized windows and their states)
    - action: 'active' (shows which window is currently in the foreground)
    - action: 'switch' / 'focus' (target=window title like 'chrome', 'spotify', 'code', 'discord' - brings it to front in <2ms)
    - action: 'gesture' (target='alt_tab', 'task_view' [3-finger up], 'show_desktop' [3-finger down], 'snap_left', 'snap_right')
    - action: 'minimize' / 'maximize' / 'close' (target=window title or empty for active window)
    """
    act = (action or "").strip().lower()
    tgt = (target or "").strip()

    if act in ("list", "open_windows", "show_windows"):
        windows = await asyncio.to_thread(list_open_windows, True)
        if not windows:
            return "No open desktop windows found."
        lines = [f"- {w['title']} [{w['exe']}] ({w['state']})" for w in windows[:12]]
        return f"Open Windows ({len(windows)}):\\n" + "\\n".join(lines)

    elif act in ("active", "current", "foreground"):
        active = await asyncio.to_thread(get_active_window)
        return f"Active Window: '{active['title']}' (PID {active['pid']}, exe: {active['exe']})"

    elif act in ("switch", "focus", "restore", "bring_to_front"):
        return await asyncio.to_thread(focus_window, tgt)

    elif act in ("gesture", "shortcut"):
        return await asyncio.to_thread(execute_gesture, tgt)

    elif act in ("minimize", "min"):
        return await asyncio.to_thread(minimize_window, tgt)

    elif act in ("maximize", "max"):
        return await asyncio.to_thread(maximize_window, tgt)

    elif act in ("close", "kill"):
        return await asyncio.to_thread(close_window, tgt)

    return f"Unknown window action '{action}'. Available: list, active, switch (target), gesture (alt_tab/task_view/show_desktop/snap_left/snap_right), minimize, maximize, close."


@function_tool()
@trace_tool
async def second_brain(context: RunContext, action: str, query: str = "", title: str = "", content: str = "", tags: str = "", folder: str = "daily") -> str:
    """
    Karpathy AI-First Second Brain & Hermes Knowledge Engine (operates over D:\\Friday_Vault).
    - action: 'search' (query=topic/keyword: fast scans ## For future agent preambles across vault in <10ms)
    - action: 'read' (query/title=note name or title: reads complete note content)
    - action: 'save' (title=note title, content=body, folder='sales'/'projects'/'entities'/'daily', tags='comma-separated tags')
    - action: 'update' / 'reconcile' (title=target note, content=new facts to reconcile without creating duplicates)
    - action: 'update_profile' (content=learned preference/habit to append to user.md)
    """
    act = (action or "").strip().lower()
    
    if act in ("search", "find", "lookup"):
        q = (query or title).strip()
        if not q:
            return "Please specify what to search for in your second brain."
        results = await asyncio.to_thread(vault_engine.search_notes, q, 5)
        if not results:
            return f"No notes found matching '{q}' in your vault."
        summaries = []
        for r in results:
            preamble = f": {r['preamble']}" if r.get('preamble') else ""
            summaries.append(f"- **{r['title']}** ({r['category']}){preamble}")
        return f"Found {len(results)} note(s):\\n" + "\\n".join(summaries)

    elif act in ("read", "open", "view"):
        target = (title or query).strip()
        if not target:
            return "Please specify the title of the note to read."
        return await asyncio.to_thread(vault_engine.read_note, target)

    elif act in ("save", "create", "write"):
        t = (title or "Quick Note").strip()
        c = content.strip()
        if not c:
            return "Please provide content for the note."
        tag_list = [t.strip() for t in tags.split(",") if t.strip()] if tags else None
        return await asyncio.to_thread(vault_engine.save_note, t, c, "note", tag_list, folder)

    elif act in ("update", "reconcile"):
        t = (title or query).strip()
        c = content.strip()
        if not t or not c:
            return "Please specify both note title and update content."
        return await asyncio.to_thread(vault_engine.reconcile_note, t, c)

    elif act in ("update_profile", "learn_preference", "remember_user"):
        c = (content or query).strip()
        if not c:
            return "Please specify the user preference or fact to record."
        return await asyncio.to_thread(vault_engine.update_user_profile, c)

    return f"Unknown second brain action '{action}'. Available: search, read, save, update (reconcile), update_profile."


@function_tool()
@trace_tool
async def mcp_control(context: RunContext, action: str, server_name: str = "", tool_name: str = "", arguments: str = "{}") -> str:
    """
    Universal Dynamic Model Context Protocol (MCP) Hub.
    Allows attaching and executing tools across ANY standard MCP server.
    - action: 'list' (shows all connected MCP servers and their exposed tools)
    - action: 'call' (server_name='...', tool_name='...', arguments='JSON string of arguments')
    - action: 'attach' (server_name='...', tool_name='command', arguments='JSON array of args')
    """
    import json
    act = (action or "").strip().lower()

    if act in ("list", "status", "tools"):
        servers = mcp_manager.list_connected_servers()
        tools = tool_registry.list_tools()
        s_lines = [f"- {name}: {'RUNNING' if info['running'] else 'STOPPED'} ({info['description']})" for name, info in servers.items()]
        t_lines = [f"- {t['name']}: {t['description'][:50]}" for t in tools[:15]]
        return f"MCP Servers ({len(servers)}):\\n" + "\\n".join(s_lines) + f"\\n\\nRegistered Tools ({len(tools)}):\\n" + "\\n".join(t_lines)

    elif act in ("call", "execute"):
        if not server_name or not tool_name:
            return "Please specify both server_name and tool_name for MCP execution."
        try:
            args = json.loads(arguments) if isinstance(arguments, str) else arguments
        except Exception:
            args = {}
        res = await mcp_manager.call_mcp_tool(server_name, tool_name, args)
        return f"MCP [{server_name}::{tool_name}]: {res}"

    elif act in ("attach", "add_server", "connect"):
        if not server_name:
            return "Please specify server_name."
        cmd = tool_name or "python"
        try:
            args = json.loads(arguments) if isinstance(arguments, str) else [arguments]
        except Exception:
            args = []
        return await mcp_manager.add_server(server_name, cmd, args)

    return f"Unknown MCP action '{action}'. Available: list, call (server_name, tool_name, arguments), attach (server_name, command, args)."


