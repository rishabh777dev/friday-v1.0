from core.ui_bridge import broadcast_screen_draw, broadcast_screen_clear, broadcast_sketch_card, get_ui_config
import ast
import asyncio
import json
import logging
import time
import re
from typing import Any, Dict, Optional
from livekit.agents import function_tool, RunContext

from skills.system_control.open_app import open_app, close_app
from skills.system_control.folder_file import folder_file
from skills.system_control.scroll import scroll
from skills.system_control.input_engine import (
    get_active_window_details, click_screen_point, type_text_instant,
    type_text_direct, glide_mouse_to, dispatch_system_hotkey, find_child_control_by_name,
    _get_primary_screen_size
)
from skills.system_control.uia_engine import find_element_bounds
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
    browser_search_youtube, browser_play_youtube_video, browser_open_youtube,
    browser_extract_text
)
from skills.productivity.reminder import set_reminder
from skills.system_control.memory_tools import (
    remember_user_detail, recall_memory, diagnose_system_status, record_learned_lesson
)
from tools.system_tools import get_weather, send_email, search_web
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
_SCREEN_ACTION_LOCK = asyncio.Lock()
_ACTION_EPOCH = 0


def bump_action_epoch() -> int:
    """Increments the action generation counter so queued pre-interruption OS actions abort safely."""
    global _ACTION_EPOCH
    _ACTION_EPOCH += 1
    return _ACTION_EPOCH


def get_action_epoch() -> int:
    return _ACTION_EPOCH


_ECHOED_RESULT_PREFIXES = (
    "overlay drawing executed",
    "teacher whiteboard active",
    "✅ success",
    "❌ failed",
    "[live desktop:",
    "[system directive:",
    "unable to locate",
    "scrolled down",
    "scrolled up",
)

def _normalize_clicky_code(raw_code: str) -> str:
    """Strips markdown fences and normalizes accidental Python kwargs or string coords in ClickyDraw DSL."""
    if not raw_code:
        return ""
    cleaned = re.sub(r"^```[\w-]*\s*\r?\n?", "", raw_code.strip())
    cleaned = re.sub(r"\r?\n?```\s*$", "", cleaned).strip()
    if not cleaned:
        return ""

    out_lines = []
    # Process statements terminated by newlines or semicolons cleanly without touching JS comments/blocks
    for chunk in re.split(r"(?<=[;\n])", cleaned):
        s = chunk.strip()
        if not s:
            continue
        trailing_semi = s.endswith(";")
        core_stmt = s[:-1].strip() if trailing_semi else s
        if not core_stmt or core_stmt.startswith("//") or core_stmt.startswith("var ") or core_stmt.startswith("let ") or core_stmt.startswith("const "):
            out_lines.append(s)
            continue
        try:
            tree = ast.parse(core_stmt, mode="eval")
        except Exception:
            out_lines.append(s)
            continue

        node = tree.body
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            fn = node.func.id
            args_vals = []
            kw_dict = {}
            valid = True
            for i, a in enumerate(node.args):
                try:
                    val = ast.literal_eval(a)
                except Exception:
                    valid = False
                    break
                if i == 0 and isinstance(val, str) and fn in ("circle", "ellipse", "rect", "box", "arrow", "line", "text"):
                    nums = [int(float(n)) if float(n).is_integer() else float(n) for n in re.findall(r"-?\d+(?:\.\d+)?", val)]
                    if len(nums) >= 2:
                        args_vals.extend(nums)
                        continue
                if isinstance(val, dict) and i == len(node.args) - 1:
                    kw_dict.update(val)
                else:
                    args_vals.append(val)
            if valid:
                for kw in node.keywords:
                    try:
                        kval = ast.literal_eval(kw.value)
                    except Exception:
                        valid = False
                        break
                    kname = "tone" if kw.arg == "color" else kw.arg
                    kw_dict[kname] = kval
            if valid and (node.keywords or (node.args and isinstance(getattr(node.args[0], "value", None), str) and args_vals)):
                parts = [json.dumps(v) for v in args_vals]
                if kw_dict:
                    if "color" in kw_dict and "tone" not in kw_dict:
                        kw_dict["tone"] = kw_dict.pop("color")
                    parts.append(json.dumps(kw_dict))
                rebuilt = f"{fn}({', '.join(parts)})"
                out_lines.append(rebuilt + (";" if trailing_semi else ""))
                continue
        out_lines.append(s)
    return "\n".join(out_lines)


def _parse_xy_coords(coords: str):
    parts = [int(float(p.strip())) for p in coords.split(",") if p.strip()]
    if len(parts) < 2:
        raise ValueError("Expected 'x,y'")
    return parts[0], parts[1]

def _type_with_ui_config(text: str) -> str:
    use_direct = bool(get_ui_config().get("persistentInjector", True))
    if use_direct:
        return type_text_direct(text)
    return type_text_instant(text)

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
            raw_msgs = context.session.history.messages
            messages = raw_msgs() if callable(raw_msgs) else raw_msgs
            for m in reversed(list(messages)):
                if getattr(m, "role", "") == "user":
                    txt = getattr(m, "text_content", None)
                    if isinstance(txt, str) and txt.strip():
                        latest_user_text = txt.strip()
                        break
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
async def system_control(context: RunContext, action: str, target: str = "", count: int = 1) -> str:
    """
    Primary desktop OS control: Open ANY app, software, tool, or game installed on Windows dynamically.
    - action: 'open' (target=app name like 'claude', 'canva', 'antigravity', 'vs code', 'spotify', 'calculator', 'chrome', etc.)
    - action: 'close' (target=window title)
    - action: 'scroll_up' / 'scroll_down' / 'scroll_left' / 'scroll_right' (use `count=N` to scroll multiple times cleanly in a single call instead of spawning parallel calls!)
    - action: 'folder_file' (target=command like 'open Downloads')
    NOTE: When opening an app to inspect or analyze it, call `system_control(action='open', ...)` first and wait for it to return BEFORE calling `screen_awareness`.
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
    blocked = _is_blocked_by_ambient_gate()
    if blocked:
        return blocked
    if action == "open":
        return await open_app(context, target)
    elif action == "close":
        guard = safety_guard.evaluate_action("system_control", action, target)
        if not guard.allowed:
            return f"Sir, {guard.reason}"
        return await close_app(context, target)
    elif action in ("scroll_up", "scroll_down", "scroll_left", "scroll_right"):
        dir_name = action.replace("scroll_", "")
        steps = max(1, min(30, int(count or 1)))
        epoch = get_action_epoch()
        async with _SCREEN_ACTION_LOCK:
            if get_action_epoch() != epoch:
                return "Scroll aborted due to new user interruption."
            last_msg = ""
            for i in range(steps):
                if get_action_epoch() != epoch:
                    return f"Scroll stopped cleanly after {i}/{steps} steps due to interruption."
                last_msg = await asyncio.to_thread(scroll, dir_name, 500)
                if steps > 1 and i < steps - 1:
                    await asyncio.sleep(0.09)
            return last_msg if steps == 1 else f"Scrolled {dir_name} {steps} times."
    elif action in ("folder_file", "file", "folder"):
        if not target:
            return "Please specify file or folder command (e.g. 'open Downloads' or 'create folder Projects')."
        tgt_l = target.lower()
        if any(w in tgt_l for w in ("delete", "remove", "rmdir", "unlink", "erase")):
            guard = safety_guard.evaluate_action("folder_file", "delete", target)
            if not guard.allowed:
                return f"Sir, {guard.reason}"
            if guard.requires_confirmation:
                safety_guard.register_pending_action(
                    tool_name="folder_file::delete",
                    func=folder_file,
                    args=(target,),
                    description=f"Delete file/folder: {target}"
                )
                return guard.confirmation_prompt + " (Say 'Yes, delete it' or 'Cancel')"
        return await folder_file(target)
    return f"Unknown system action: {action}"

@function_tool()
@trace_tool
async def browser_control(context: RunContext, action: str, query: str = "", url: str = "") -> str:
    """
    Browser, YouTube, and fast headless web search control.
    - action:
        * 'play_youtube' (query='song or video title' -> searches YouTube in active browser AND clicks/plays the top video)
        * 'search_youtube' (query='video title')
        * 'open_youtube' (focuses open YouTube window or opens YouTube)
        * 'search_google' / 'web_search' (query='search keywords')
        * 'search_quick' (query='fact question' -> fast headless web answer without cluttering tabs)
        * 'open_url' (url='https://...')
        * 'navigate' (query='back' / 'forward' / 'refresh' / 'new_tab' / 'close_tab')
        * 'extract_text' (reads text from currently open webpage)
    """
    blocked = _is_blocked_by_ambient_gate()
    if blocked:
        return blocked
    action = action.strip().lower()
    clean_query = query.strip()

    # Safety Redirection: If model mistakenly routed "open <app>" to search_google, redirect to system_control
    if action in ("search_google", "google", "search") and clean_query.lower().startswith("open "):
        app_target = clean_query[5:].strip()
        log.info(f"⚡ Smart Redirect: Routed '{clean_query}' from browser_control to system_control(open, '{app_target}')")
        return await system_control(context, "open", app_target)

    epoch = get_action_epoch()
    if action in ("play_youtube", "play_video", "youtube_play"):
        async with _SCREEN_ACTION_LOCK:
            if get_action_epoch() != epoch:
                return "Browser action cancelled due to interruption."
            return await browser_play_youtube_video(context, query or url)
    elif action in ("search_quick", "quick_search", "duckduckgo", "fact_search"):
        return await search_web(context, query or url)
    elif action in ("search_google", "google", "search"):
        async with _SCREEN_ACTION_LOCK:
            if get_action_epoch() != epoch:
                return "Browser search cancelled due to interruption."
            return await browser_search_google(context, query)
    elif action in ("search_youtube", "youtube_search"):
        async with _SCREEN_ACTION_LOCK:
            if get_action_epoch() != epoch:
                return "YouTube search cancelled due to interruption."
            return await browser_search_youtube(context, query)
    elif action in ("open_youtube", "youtube"):
        async with _SCREEN_ACTION_LOCK:
            if get_action_epoch() != epoch:
                return "Open YouTube cancelled due to interruption."
            return await browser_open_youtube(context)
    elif action in ("open_url", "url", "open"):
        async with _SCREEN_ACTION_LOCK:
            if get_action_epoch() != epoch:
                return "Open URL cancelled due to interruption."
            return await browser_open_url(context, url or query)
    elif action == "navigate":
        async with _SCREEN_ACTION_LOCK:
            if get_action_epoch() != epoch:
                return "Browser navigate cancelled due to interruption."
            return await browser_navigate(context, query)
    elif action in ("extract_text", "read_page"):
        return await browser_extract_text(context, query or None)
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

async def _resolve_target_bounds(target: str) -> dict:
    """3-tier UI grounding: Modern UIA (<30ms) -> Win32 child lookup -> Gemini Vision (active window then full screen)."""
    if not target:
        return {"found": False}

    norm = target.strip().lower()
    if any(norm.startswith(pref) or pref in norm for pref in _ECHOED_RESULT_PREFIXES):
        log.warning(f"🛡️ Ignored echoed tool-output target in _resolve_target_bounds: '{target[:60]}'")
        return {"found": False}
    if norm in (
        "active_window", "active window", "current_window", "current window",
        "window", "screen", "full_screen", "full screen", "desktop", "center", "middle"
    ):
        win = await asyncio.to_thread(get_active_window_details)
        rect = win.get("rect")
        if rect and len(rect) == 4:
            l, t, r, b = rect
            if (r - l) > 40 and (b - t) > 40:
                return {
                    "found": True,
                    "x": (l + r) // 2,
                    "y": (t + b) // 2,
                    "w": min(420, max(120, r - l - 40)),
                    "h": min(280, max(80, b - t - 40)),
                    "coord_space": "physical",
                }
        sw, sh = await asyncio.to_thread(_get_primary_screen_size)
        return {
            "found": True,
            "x": sw // 2,
            "y": sh // 2,
            "w": min(420, sw // 3),
            "h": min(280, sh // 3),
            "coord_space": "physical",
        }

    # Tier 1: Windows UI Automation (fast-capped inside browsers)
    uia_res = await asyncio.to_thread(find_element_bounds, target)
    if uia_res and uia_res.get("found"):
        return uia_res

    # Tier 1.5: Fast Local Windows WinRT OCR (~25-60ms offline; skipped for pure visual/relational controls)
    visual_icon_words = (
        "icon", "logo", "avatar", "profile picture", "thumbnail", "image",
        "photo", "checkbox", "radio", "slider", "toggle", "dropdown",
        "arrow", "chevron", "hamburger", "seat",
    )
    relational_words = (
        "after ", "before ", "under ", "below ", "above ", "cheapest",
        "lowest", "highest", "earliest", "latest", "first ", "second ",
        "third ", "nearest", "date ", "showtime ",
    )
    wants_vision = any(vw in norm for vw in visual_icon_words) or any(rw in norm for rw in relational_words)
    try:
        from skills.system_control.ocr_engine import find_text_bounds
        ocr_res = await asyncio.to_thread(find_text_bounds, target, True)
        if ocr_res and ocr_res.get("found"):
            score = int(ocr_res.get("score", 0))
            min_score = 97 if wants_vision else 88
            if score >= min_score:
                return ocr_res
    except Exception:
        pass

    # Tier 2: Win32 native child control
    win = await asyncio.to_thread(get_active_window_details)
    hwnd = win.get("hwnd", 0)
    if hwnd:
        child_coords = await asyncio.to_thread(find_child_control_by_name, hwnd, target)
        if child_coords:
            return {
                "found": True,
                "x": child_coords[0],
                "y": child_coords[1],
                "w": 120,
                "h": 48,
                "coord_space": "physical",
            }

    # Tier 3a: Cloud Vision inside active window
    vision_res = await locate_ui_element_on_screen(target, active_window_only=True)
    if vision_res.get("found"):
        return vision_res

    # Tier 3b: Full-screen fallback (desktop icons, taskbar, non-focused windows)
    return await locate_ui_element_on_screen(target, active_window_only=False)

async def _run_screen_step(
    act: str,
    target: str = "",
    text: str = "",
    coords: str = "",
    press_enter: bool = False,
) -> str:
    """Executes one deterministic OS input step while caller holds _SCREEN_ACTION_LOCK."""
    act = (act or "").strip().lower()

    if act in ("click", "double_click", "right_click"):
        is_double = (act == "double_click")
        is_right = (act == "right_click")
        px, py = None, None
        if coords:
            try:
                px, py = _parse_xy_coords(coords)
            except Exception as e:
                return f"Invalid coordinates '{coords}': {e}"
        elif target:
            res = await _resolve_target_bounds(target)
            if not res.get("found"):
                return f"Unable to locate '{target}' via UI Automation or Vision."
            px, py = int(res["x"]), int(res["y"])
        else:
            return f"Coordinates or target required for {act}."

        msg = await asyncio.to_thread(click_screen_point, px, py, double_click=is_double, right_click=is_right)
        tone = "amber" if is_right else ("sky" if is_double else "mint")
        broadcast_screen_draw(
            action=act,
            x=px,
            y=py,
            w=44,
            h=44,
            label=target or f"{px},{py}",
            duration=1.1,
            color=tone,
            coord_space="physical",
        )
        return msg

    if act in ("click_type", "click_and_type", "click_type_enter", "search", "search_and_enter"):
        do_enter = press_enter or act in ("click_type_enter", "search", "search_and_enter")
        px, py = None, None
        if coords:
            try:
                px, py = _parse_xy_coords(coords)
            except Exception as e:
                return f"Invalid coordinates '{coords}': {e}"
        elif target:
            res = await _resolve_target_bounds(target)
            if not res.get("found"):
                return f"Unable to locate '{target}' to click and type into."
            px, py = int(res["x"]), int(res["y"])

        parts_out = []
        if px is not None and py is not None:
            click_msg = await asyncio.to_thread(click_screen_point, px, py, False, False, True)
            parts_out.append(click_msg)
            broadcast_screen_draw(
                action="click",
                x=px,
                y=py,
                w=44,
                h=44,
                label=target or "Focus",
                duration=1.1,
                color="mint",
                coord_space="physical",
            )
            await asyncio.sleep(0.12)

        if text:
            type_msg = await asyncio.to_thread(_type_with_ui_config, text)
            parts_out.append(type_msg)
            broadcast_screen_draw(
                action="type",
                x=px or 0,
                y=py or 0,
                label=text[:36],
                duration=1.4,
                color="cyan",
                coord_space="physical",
            )
        if do_enter:
            await asyncio.sleep(0.06)
            hk_msg = await asyncio.to_thread(dispatch_system_hotkey, "enter")
            parts_out.append(hk_msg)
            broadcast_screen_draw(
                action="hotkey",
                label="Enter",
                duration=0.9,
                color="violet",
                coord_space="physical",
            )
        return " -> ".join(parts_out) if parts_out else "No action performed."

    if act in ("glide", "move", "cursor"):
        glide_dur = int(get_ui_config().get("cursorGlideSpeed", 500) or 500)
        px, py = None, None
        if coords:
            try:
                px, py = _parse_xy_coords(coords)
            except Exception as e:
                return f"Invalid coordinates '{coords}': {e}"
        elif target:
            res = await _resolve_target_bounds(target)
            if not res.get("found"):
                return f"Unable to locate '{target}' via UI Automation or Vision."
            px, py = int(res["x"]), int(res["y"])
        else:
            return "Coordinates or target element required for glide (e.g. coords='x,y' or target='search bar')"

        msg = await asyncio.to_thread(glide_mouse_to, px, py, glide_dur)
        broadcast_screen_draw(action="laser", x=px, y=py, w=40, h=40, label=target, duration=1.2, color="cyan", coord_space="physical")
        return msg

    if act in ("type", "paste", "write"):
        parts_out = []
        px, py = None, None
        if coords or target:
            if coords:
                try:
                    px, py = _parse_xy_coords(coords)
                except Exception as e:
                    return f"Invalid coordinates '{coords}': {e}"
            elif target:
                res = await _resolve_target_bounds(target)
                if res.get("found"):
                    px, py = int(res["x"]), int(res["y"])
            if px is not None and py is not None:
                parts_out.append(await asyncio.to_thread(click_screen_point, px, py, False, False, True))
                broadcast_screen_draw(action="click", x=px, y=py, w=42, h=42, label=target or "Type target", duration=1.0, color="mint", coord_space="physical")
                await asyncio.sleep(0.11)

        type_msg = await asyncio.to_thread(_type_with_ui_config, text)
        parts_out.append(type_msg)
        broadcast_screen_draw(action="type", x=px or 0, y=py or 0, label=text[:36], duration=1.4, color="cyan", coord_space="physical")
        if press_enter:
            await asyncio.sleep(0.06)
            parts_out.append(await asyncio.to_thread(dispatch_system_hotkey, "enter"))
        return " -> ".join(parts_out)

    if act in ("hover", "inspect", "tooltip"):
        px, py = None, None
        if coords:
            try:
                px, py = _parse_xy_coords(coords)
            except Exception as e:
                return f"Invalid coordinates '{coords}': {e}"
        elif target:
            res = await _resolve_target_bounds(target)
            if not res.get("found"):
                return f"Unable to locate '{target}' to hover."
            px, py = int(res["x"]), int(res["y"])
        else:
            return "Coordinates or target required for hover."
        from skills.system_control.input_engine import hover_screen_point
        msg = await asyncio.to_thread(hover_screen_point, px, py, 0.35)
        broadcast_screen_draw(action="laser", x=px, y=py, w=40, h=40, label=target or "Inspect", duration=1.0, color="cyan", coord_space="physical")
        return msg

    if act in ("drag", "drag_drop", "drag_select", "highlight_drag", "select_text"):
        from skills.system_control.input_engine import drag_screen_points
        from skills.system_control.ocr_engine import find_drag_span_bounds
        from core.vision.screen_engine import locate_multiple_on_screen
        x1 = y1 = x2 = y2 = None
        clean_coords = (coords or "").strip()
        if clean_coords and ("->" in clean_coords or ";" in clean_coords or " to " in clean_coords.lower()):
            sep = "->" if "->" in clean_coords else (";" if ";" in clean_coords else " to ")
            parts_c = re.split(re.escape(sep), clean_coords, maxsplit=1, flags=re.IGNORECASE)
            if len(parts_c) == 2:
                try:
                    x1, y1 = _parse_xy_coords(parts_c[0])
                    x2, y2 = _parse_xy_coords(parts_c[1])
                except Exception as e:
                    return f"Invalid drag coordinates '{coords}': {e}"
        elif target or text:
            start_q = target.strip()
            end_q = text.strip()
            if not end_q and " to " in start_q.lower():
                m_span = re.match(r"^(?:from\s+)?(.+?)\s+to\s+(.+)$", start_q, flags=re.IGNORECASE)
                if m_span:
                    start_q, end_q = m_span.group(1).strip(), m_span.group(2).strip()
            span = await asyncio.to_thread(find_drag_span_bounds, start_q, end_q, True)
            if span and span.get("found"):
                x1, y1, x2, y2 = span["start_x"], span["start_y"], span["end_x"], span["end_y"]
            else:
                batch = await locate_multiple_on_screen([start_q, end_q] if end_q else [start_q], active_window_only=True)
                if end_q and len(batch) >= 2 and batch[0].get("found") and batch[1].get("found"):
                    x1, y1 = int(batch[0]["x"]) - max(6, int(batch[0].get("w", 20) // 2)), int(batch[0]["y"])
                    x2, y2 = int(batch[1]["x"]) + max(6, int(batch[1].get("w", 20) // 2)), int(batch[1]["y"])
                elif len(batch) >= 1 and batch[0].get("found"):
                    bw = int(batch[0].get("w", 120))
                    x1, y1 = int(batch[0]["x"]) - bw // 2, int(batch[0]["y"])
                    x2, y2 = int(batch[0]["x"]) + bw // 2, int(batch[0]["y"])
        if x1 is None or y1 is None or x2 is None or y2 is None:
            return f"Unable to locate drag range ('{target}' -> '{text}') on screen."
        broadcast_screen_draw(
            action="highlight",
            x=min(x1, x2),
            y=min(y1, y2) - 8,
            w=max(40, abs(x2 - x1) + 8),
            h=max(24, abs(y2 - y1) + 18),
            label=target[:28] or "Selected",
            duration=3.0,
            color="sky",
            coord_space="physical",
        )
        return await asyncio.to_thread(drag_screen_points, x1, y1, x2, y2, False)

    if act in ("hotkey", "press", "key"):
        hk = (target or text or "").strip()
        msg = await asyncio.to_thread(dispatch_system_hotkey, hk)
        broadcast_screen_draw(action="hotkey", label=hk.upper(), duration=1.0, color="violet", coord_space="physical")
        return msg

    if act in ("scroll", "scroll_up", "scroll_down", "scroll_left", "scroll_right"):
        dir_val = act.replace("scroll_", "") if "_" in act else (target or text or "down")
        return await asyncio.to_thread(scroll, dir_val, 500)

    if act in ("wait", "sleep"):
        ms = min(5000, max(50, int(float(target or text or 300))))
        await asyncio.sleep(ms / 1000.0)
        return f"Waited {ms}ms"

    return f"Unknown screen action: {act}"


_CLICK_TYPE_REQUIRING_TARGET = frozenset({
    "click", "double_click", "right_click",
    "click_type", "click_and_type", "click_type_enter",
    "search", "search_and_enter",
})


def _is_blocked_by_ambient_gate() -> Optional[str]:
    """Returns a block reason if [AUDIO GATE] just discarded background noise with no newer user speech."""
    try:
        from core.state_machine import state_machine
        if state_machine.was_recent_ambient_discard():
            return "Blocked: recent audio was discarded by [AUDIO GATE] as background noise/hallucination. Stay silent."
    except Exception:
        pass
    return None
_VERIFY_SCREEN_ACTIONS = frozenset({
    "click", "double_click", "right_click",
    "click_type", "click_and_type", "click_type_enter",
    "search", "search_and_enter", "type", "paste", "write", "hotkey",
})


def _validate_screen_step_args(act: str, target: str, coords: str, text: str) -> Optional[str]:
    """Rejects blind click/type commands that have neither target nor coords."""
    a = (act or "").strip().lower()
    if a in _CLICK_TYPE_REQUIRING_TARGET and not (target or "").strip() and not (coords or "").strip():
        return (
            f"Refused blind '{a}': both 'target' and 'coords' are empty. "
            "Specify a visible target label or coordinates before clicking/typing."
        )
    if a in ("type", "paste", "write") and not (text or ""):
        return f"Refused empty '{a}': 'text' is required."
    return None


def _capture_screen_verify_snapshot() -> Dict[str, Any]:
    """Captures active window title, URL (if browser), and grayscale PIL image for click verification."""
    snap: Dict[str, Any] = {"title": "", "exe": "", "url": "", "rect": None, "img": None}
    try:
        details = get_active_window_details() or {}
        snap["title"] = str(details.get("title") or "")
        snap["rect"] = details.get("rect")
    except Exception:
        pass
    try:
        from skills.system_control.window_manager import get_active_window
        snap["exe"] = str((get_active_window() or {}).get("exe") or "").lower()
    except Exception:
        pass
    if snap["exe"] in {"chrome.exe", "msedge.exe", "opera.exe", "brave.exe", "firefox.exe", "vivaldi.exe", "arc.exe"}:
        try:
            from skills.system_control.uia_engine import get_browser_address_bar_url
            snap["url"] = get_browser_address_bar_url() or ""
        except Exception:
            pass
    try:
        import mss
        from PIL import Image
        with mss.mss() as sct:
            mon = sct.monitors[0]
            rect = snap.get("rect")
            if rect and snap["title"] != "Desktop":
                rl, rt, rr, rb = [int(v) for v in rect]
                left = max(int(mon["left"]), rl)
                top = max(int(mon["top"]), rt)
                w = max(80, min(int(mon["width"]) - (left - int(mon["left"])), rr - left))
                h = max(60, min(int(mon["height"]) - (top - int(mon["top"])), rb - top))
            else:
                mon1 = sct.monitors[1]
                left, top, w, h = int(mon1["left"]), int(mon1["top"]), int(mon1["width"]), int(mon1["height"])
            snap["capture_origin"] = (left, top, w, h)
            raw = sct.grab({"left": left, "top": top, "width": w, "height": h})
            snap["img"] = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX").convert("L")
    except Exception:
        pass
    return snap


def _compute_pil_rms(img_a: Any, img_b: Any) -> float:
    import math
    from PIL import ImageChops
    diff = ImageChops.difference(img_a, img_b)
    hist = diff.histogram()
    sq = sum(i * i * cnt for i, cnt in enumerate(hist))
    return math.sqrt(sq / float(max(1, img_a.size[0] * img_a.size[1])))


def _verify_screen_action_result(
    before: Dict[str, Any],
    after: Dict[str, Any],
    act: str,
    res_msg: str,
) -> str:
    """Appends honest verification status comparing before/after UI state, URL, and pixel delta."""
    msg_low = (res_msg or "").lower()
    if any(err in msg_low for err in ("unable to locate", "invalid ", "refused ", "aborted", "cancelled", "unknown screen")):
        return res_msg

    title_b = (before.get("title") or "").strip()
    title_a = (after.get("title") or "").strip()
    url_b = (before.get("url") or "").strip()
    url_a = (after.get("url") or "").strip()
    title_changed = bool(title_a and title_a != title_b)
    url_changed = bool(url_a and url_a != url_b)

    global_rms = 0.0
    max_block_rms = 0.0
    local_rms = 0.0

    img_b = before.get("img")
    img_a = after.get("img")
    size_changed = False
    if img_b is not None and img_a is not None:
        size_changed = (img_b.size != img_a.size)
        try:
            thumb_b = img_b.resize((240, 144))
            thumb_a = img_a.resize((240, 144))
            global_rms = _compute_pil_rms(thumb_b, thumb_a)

            # Check 6x4 spatial grid so small pill/checkbox toggles still register.
            for gx in range(6):
                for gy in range(4):
                    box = (gx * 40, gy * 36, (gx + 1) * 40, (gy + 1) * 36)
                    b_rms = _compute_pil_rms(thumb_b.crop(box), thumb_a.crop(box))
                    if b_rms > max_block_rms:
                        max_block_rms = b_rms

            m = re.search(r"\((\d+)\s*,\s*(\d+)\)", res_msg or "")
            origin = before.get("capture_origin")
            if m and origin and not size_changed:
                px, py = int(m.group(1)), int(m.group(2))
                ox, oy, ow, oh = origin
                rx, ry = px - ox, py - oy
                if 0 <= rx <= ow and 0 <= ry <= oh:
                    crop_box = (
                        max(0, rx - 130),
                        max(0, ry - 80),
                        min(ow, rx + 130),
                        min(oh, ry + 80),
                    )
                    if crop_box[2] - crop_box[0] >= 20 and crop_box[3] - crop_box[1] >= 20:
                        local_rms = _compute_pil_rms(img_b.crop(crop_box), img_a.crop(crop_box))
        except Exception:
            pass

    if url_changed or title_changed:
        details = [f"title='{title_a[:45]}'"]
        if url_changed:
            details.append(f"url='{url_a[:80]}'")
        return f"{res_msg} | [VERIFIED: navigation changed ({', '.join(details)})]"

    if size_changed or global_rms >= 1.5 or max_block_rms >= 4.5 or local_rms >= 3.0:
        peak = max(global_rms, max_block_rms, local_rms)
        return f"{res_msg} | [VERIFIED: screen updated (pixel_delta={peak:.1f}, title='{title_a[:40]}')]"

    return (
        f"{res_msg} | [VERIFICATION WARNING: screen and clicked region showed NO visual or URL change after '{act}'. "
        "Do NOT claim success! Re-scan with screen_awareness or use desktop_goal to find the real element.]"
    )


async def _run_verified_screen_step(
    act: str,
    target: str = "",
    text: str = "",
    coords: str = "",
    press_enter: bool = False,
) -> str:
    """Validates args, executes `_run_screen_step`, and verifies UI state changed afterward."""
    invalid = _validate_screen_step_args(act, target, coords, text)
    if invalid:
        return invalid

    a = (act or "").strip().lower()
    needs_verify = a in _VERIFY_SCREEN_ACTIONS
    before = await asyncio.to_thread(_capture_screen_verify_snapshot) if needs_verify else None

    res_msg = await _run_screen_step(
        act=act,
        target=target,
        text=text,
        coords=coords,
        press_enter=press_enter,
    )
    if not needs_verify or before is None:
        return res_msg

    msg_low = (res_msg or "").lower()
    if any(err in msg_low for err in ("unable to locate", "invalid ", "refused ", "aborted", "cancelled", "unknown screen")):
        return res_msg

    await asyncio.sleep(0.38 if a in ("click_type_enter", "search", "search_and_enter", "hotkey") else 0.30)
    after = await asyncio.to_thread(_capture_screen_verify_snapshot)
    return _verify_screen_action_result(before, after, a, res_msg)


@function_tool()
@trace_tool
async def screen_action(
    context: RunContext,
    action: str,
    target: str = "",
    text: str = "",
    coords: str = "",
    press_enter: bool = False,
    steps: str = "",
) -> str:
    """
    Perform sequential OS mouse/keyboard actions cleanly without parallel race conditions.
    - action:
        * 'click_type': PREFERRED compound action! Clicks target/coords, focuses, types `text`, and optionally presses Enter if `press_enter=True`.
        * 'click_type_enter': Clicks target/coords, types `text`, and presses Enter in one atomic step.
        * 'click', 'double_click', 'right_click': target='button name' or coords='x,y'.
        * 'type': Types `text` cleanly (and if target/coords is supplied, clicks to focus it first!). Set `press_enter=True` to submit.
        * 'hotkey': target='ctrl+s' / 'alt+tab' / 'enter' / 'win+d'.
        * 'glide': Smoothly moves cursor to target or coords.
        * 'sequence': Runs a JSON array of steps (passed in `steps` or `text`) strictly in order: [{"action":"click","target":"..."},{"action":"type","text":"..."},{"action":"hotkey","target":"enter"}].
    """
    act = (action or "").strip().lower()
    blocked = _is_blocked_by_ambient_gate()
    if blocked:
        return blocked
    epoch = get_action_epoch()
    async with _SCREEN_ACTION_LOCK:
        if get_action_epoch() != epoch:
            return "Screen action cancelled because a newer user interruption occurred."
        if act not in ("sequence", "steps", "compound", "wait", "sleep", "scroll", "scroll_up", "scroll_down"):
            from core.guardrails.loop_guard import loop_guard
            win_title = (await asyncio.to_thread(get_active_window_details)).get("title", "")
            lg = loop_guard.check_and_record("screen_action", act, target or coords or text[:40], win_title)
            if not lg["allowed"]:
                return lg["reason"]
        if act in ("sequence", "steps", "compound"):
            raw_steps = steps or text
            try:
                parsed = json.loads(raw_steps) if isinstance(raw_steps, str) else raw_steps
                if not isinstance(parsed, list):
                    return "Invalid sequence: expected JSON array of step objects."
            except Exception as e:
                return f"Invalid sequence JSON: {e}"
            results = []
            for idx, st in enumerate(parsed[:10]):
                if get_action_epoch() != epoch:
                    results.append(f"[{idx+1}] Aborted on interruption")
                    break
                if not isinstance(st, dict):
                    continue
                res_s = await _run_verified_screen_step(
                    act=str(st.get("action", "")),
                    target=str(st.get("target", "")),
                    text=str(st.get("text", "")),
                    coords=str(st.get("coords", "")),
                    press_enter=bool(st.get("press_enter", False)),
                )
                results.append(f"[{idx+1}] {res_s}")
                wait_ms = int(st.get("wait_ms", 80) or 0)
                if wait_ms > 0 and idx < len(parsed) - 1:
                    await asyncio.sleep(min(wait_ms, 3000) / 1000.0)
            return " | ".join(results)

        return await _run_verified_screen_step(
            act=act,
            target=target,
            text=text,
            coords=coords,
            press_enter=press_enter,
        )

@function_tool()
@trace_tool
async def screen_draw(
    context: RunContext,
    action: str,
    target: str = "",
    label: str = "",
    coords: str = "",
    code: str = "",
    duration: float = 8.0,
    color: str = "mint",
    title: str = "",
    board: str = "",
    dock: str = "",
    chips: str = "",
    note: str = "",
    annotations_json: str = "",
    size: str = "auto",
) -> str:
    """
    HeyClicky-identical over-the-screen vector annotation, Teacher Paper Board, and interactive UI walkthrough tool.
    Draws hand-drawn vector graphics & cream whiteboard lessons without blocking mouse clicks.
    - IMPORTANT VOICE SYNC: Calling `screen_draw` renders asynchronously on screen—`say()` lines in `code` ONLY pace pen timing and emit NO audio. Right after `screen_draw` returns, ALWAYS explain each step aloud in your voice as the pen draws (e.g. 'Here is the Sun in the center... and Earth orbiting...').
    - action:
        * 'teach' / 'paper_board': Dynamic Whiteboard Sheet with Patrick Hand captions, live moving stylus cursor, follow-up `chips`, and optional simultaneous on-screen `annotations_json`. Adapt `board` to the situation: `'transparent'` (floating ink right over desktop/PDF without covering screen), `'lined'` (ruled notebook paper for written text/steps/notes), `'grid'` (square engineering grid for graphs/physics/flowcharts), `'plain'` (clean matte cream card for organic sketches).
        * 'board_edit': Add, highlight, recolor, or erase parts incrementally on the currently open Paper Board without wiping it.
        * 'guide' / 'callout': Interactive app/site tutoring! Circles or arrows around a live UI button/element (`target`) AND pins a handwritten Patrick Hand tip bubble (`note` or `label`) right next to it (e.g. 'How do I save this?', 'Where do I split in CapCut?').
        * 'circle': Hand-drawn circle around target element or coordinates (target='Submit Button' or coords='500,300').
        * 'box' or 'highlight': Hand-drawn box or translucent marker highlight sweep around element/coords (coords='400,200,160,50').
        * 'arrow': Hand-drawn animated arrow pointing to target/coords (supports 'x1,y1->x2,y2').
        * 'sketch': Floating direct-on-screen ClickyDraw vector script (transparent backdrop over apps/desktop).
        * 'solar_system': Interactive multi-body orbital solar system diagram directly over desktop.
        * 'bubble': Floating frosted speech bubble with handwritten message pointing to element.
        * 'laser': Animated pulsing beacon pointing to element or cursor position.
        * 'clear': Clear all active boards and annotations immediately.
    - target: Semantic name of button, link, icon, menu, or text snippet on screen (e.g. 'Save Button', 'Export', 'Timeline', 'Split Icon').
    - label: Short label or text note (Patrick Hand font).
    - note: Extended handwritten guidance note for 'guide' callouts (e.g. 'Click Export top-right to render').
    - coords: Screen coordinates 'x,y', 'x,y,r', 'x,y,w,h', or 'x1,y1->x2,y2'.
    - code: ClickyDraw v1.6 script (keep `say('2-4 words')` cues brief so pen stays responsive; combine box(), circle(), ellipse(), rect(), arrow(), graph(), timeline(), text(), chip()). Avoid unlabelled full-canvas boxes.
    - title / board ('grid'|'lined'|'plain'|'transparent') / dock ('center'|'right'|'left') / size ('auto'|'compact'|'medium'|'wide') / chips: Adaptive canvas sizing, background choice, and follow-up pills.
    - annotations_json: Optional JSON array of live UI/PDF targets [{"action":"guide"|"highlight"|"circle"|"arrow","target":"...","note":"...","color":"butter"|"mint"|"coral"|"sky"}] resolved directly onto active apps!
    - duration: Seconds before overlay dissolves (default 8.0; paper boards default >=45.0 unless pinned).
    - color: Tone name ('mint', 'coral', 'sky', 'butter', 'sun', 'lilac', 'violet', 'cyan', 'ink').
    """
    raw_act_in = (action or "circle").strip().lower()
    action = raw_act_in
    if action in ("clear", "reset", "erase"):
        broadcast_screen_clear()
        return "Cleared all screen drawings, annotations, and boards."

    # Clean optional markdown fences, strokeWidth aliases, and accidental Python-style kwargs inside ClickyDraw DSL
    if code:
        code = _normalize_clicky_code(code)
        code = re.sub(r"\bstrokeWidth\s*:", "size:", code)

    if not (board or "").strip():
        if raw_act_in == "plain_board":
            board = "plain"
        elif raw_act_in == "grid_board":
            board = "grid"
        elif raw_act_in == "lined_board":
            board = "lined"
        elif raw_act_in == "transparent_board":
            board = "transparent"
        elif raw_act_in == "blackboard":
            board = "grid"

    action_aliases = {
        "whiteboard": "teach",
        "board": "teach",
        "plain_board": "teach",
        "grid_board": "teach",
        "lined_board": "teach",
        "transparent_board": "teach",
        "blackboard": "teach",
        "chart": "teach",
        "flowchart": "teach",
        "graph": "teach",
        "explain": "teach",
        "lesson": "teach",
        "diagram": "teach" if (board or title or chips or len(code or "") > 120) else "sketch",
        "draw": "sketch" if code else "circle",
        "ring": "circle",
        "oval": "circle",
        "ellipse": "circle",
        "annotate": "circle",
        "rect": "box",
        "rectangle": "box",
        "square": "box",
        "frame": "box",
        "point": "arrow",
        "pointer": "arrow",
        "indicator": "arrow",
        "note": "bubble",
        "caption": "bubble",
        "tooltip": "bubble",
        "underline": "highlight",
        "mark": "highlight",
        "marker": "highlight",
    }
    action = action_aliases.get(action, action)

    # Parse optional follow-up chips list cleanly
    parsed_chips: list[str] = []
    if chips:
        raw_c = chips.strip()
        if raw_c.startswith("["):
            try:
                loaded_c = json.loads(raw_c)
                if isinstance(loaded_c, list):
                    parsed_chips = [str(c).strip() for c in loaded_c if str(c).strip()][:4]
            except Exception:
                pass
        if not parsed_chips:
            parsed_chips = [c.strip() for c in raw_c.split(",") if c.strip()][:4]

    # Resolve any batch on-screen markups (`annotations_json`) concurrently
    resolved_annotations: list[dict] = []
    failed_targets: list[str] = []
    if annotations_json:
        try:
            raw_anns = json.loads(annotations_json)
            if isinstance(raw_anns, list):
                ann_specs = [a for a in raw_anns[:8] if isinstance(a, dict)]

                async def _resolve_ann(spec: dict):
                    a_act_raw = str(spec.get("action") or "circle").strip().lower()
                    a_act = action_aliases.get(a_act_raw, a_act_raw)
                    a_tgt = str(spec.get("target") or "").strip()
                    a_coords = str(spec.get("coords") or "").strip()
                    a_lbl = str(spec.get("label") or "").strip()
                    a_note = str(spec.get("note") or "").strip()
                    a_col = str(spec.get("color") or color or "butter").strip()
                    ax = ay = aw = ah = 0
                    a_fx = a_fy = a_tx = a_ty = None
                    ac_space = "physical"
                    a_anchor = "center"
                    if a_coords and "->" in a_coords:
                        left_s, right_s = a_coords.split("->", 1)
                        p1 = [int(float(n)) for n in re.findall(r"-?\d+(?:\.\d+)?", left_s)]
                        p2 = [int(float(n)) for n in re.findall(r"-?\d+(?:\.\d+)?", right_s)]
                        if len(p1) >= 2 and len(p2) >= 2:
                            a_fx, a_fy, a_tx, a_ty = p1[0], p1[1], p2[0], p2[1]
                            ax, ay = a_tx, a_ty
                    elif a_coords:
                        parts = [int(float(n)) for n in re.findall(r"-?\d+(?:\.\d+)?", a_coords)]
                        if len(parts) >= 4:
                            ax, ay, aw, ah = parts[0], parts[1], parts[2], parts[3]
                            if a_act in ("box", "highlight"):
                                a_anchor = "topleft"
                        elif len(parts) == 3:
                            ax, ay = parts[0], parts[1]
                            r_px = max(16, parts[2])
                            aw, ah = r_px * 2, r_px * 2
                        elif len(parts) >= 2:
                            ax, ay, aw, ah = parts[0], parts[1], 140, 44
                    elif a_tgt:
                        r = await _resolve_target_bounds(a_tgt)
                        if not r.get("found"):
                            return None, a_tgt
                        ax, ay = r["x"], r["y"]
                        aw, ah = r.get("w", 140), r.get("h", 44)
                        ac_space = r.get("coord_space", "physical")
                    else:
                        return None, None
                    return {
                        "action": a_act,
                        "x": ax,
                        "y": ay,
                        "w": aw,
                        "h": ah,
                        "from_x": a_fx,
                        "from_y": a_fy,
                        "to_x": a_tx,
                        "to_y": a_ty,
                        "label": a_lbl,
                        "text": a_note or a_lbl,
                        "note": a_note,
                        "color": a_col,
                        "coord_space": ac_space,
                        "anchor_mode": a_anchor,
                        "duration": max(float(duration), 18.0),
                    }, None

                outcomes = await asyncio.gather(*(_resolve_ann(s) for s in ann_specs))
                for resolved, missed in outcomes:
                    if resolved:
                        resolved_annotations.append(resolved)
                    elif missed:
                        failed_targets.append(missed)
        except Exception as ae:
            log.warning(f"Annotations parse error: {ae}")

    if action in ("teach", "paper_board"):
        if not code and not resolved_annotations:
            if failed_targets:
                return f"Unable to locate on-screen targets ({', '.join(failed_targets)}) to annotate."
            topic_txt = (title or label or note or target or "Visual Breakdown").strip()
            safe_topic = json.dumps(topic_txt[:60])
            safe_sub = json.dumps((note or label or f"Overview: {topic_txt}")[:72])
            code = (
                f"say({json.dumps('Breaking down ' + topic_txt)});\n"
                f"box(70, 44, 540, 68, {{ fill: 'butter', label: {safe_topic} }});\n"
                f"arrow([340, 120], [340, 182], {{ tone: 'sky', label: 'Key Flow' }});\n"
                f"box(95, 190, 490, 82, {{ fill: 'mint', label: {safe_sub} }});"
            )
        eff_board = (board or "").strip().lower()
        if not eff_board:
            code_l = (code or "").lower()
            title_l = f"{title} {label}".lower()
            if re.search(r"\b(?:graph|timeline)\s*\(", code_l) or len(re.findall(r"\b(?:arrow|ellipse)\s*\(", code_l)) >= 2:
                eff_board = "grid"
            elif len(re.findall(r"\btext\s*\(", code_l)) >= 3 or any(k in title_l for k in ("note", "step", "summary", "list", "rule", "formula")):
                eff_board = "lined"
            else:
                eff_board = "plain"
        elif eff_board == "paper":
            eff_board = "plain"
        eff_dock = (dock or ("right" if resolved_annotations else "center")).strip().lower()
        if code and eff_board not in ("transparent", "sky", "overlay", "none"):
            broadcast_sketch_card(code, title=title or label or "Whiteboard Lesson")
        delivered = broadcast_screen_draw(
            action="teach",
            label=label or title or "Whiteboard Lesson",
            text=label or note,
            code=code,
            duration=max(float(duration), 45.0),
            color=color,
            title=title or label or "Friday Whiteboard",
            board=eff_board,
            dock=eff_dock,
            chips=parsed_chips,
            annotations=resolved_annotations,
            size=(size or "auto").strip().lower(),
        )
        if delivered is False:
            return "Unable to draw Teacher Whiteboard: Desktop Overlay UI is not connected on ws://127.0.0.1:8765."
        miss_note = f" (unlocated: {', '.join(failed_targets)})" if failed_targets else ""
        return (
            f"Teacher Whiteboard active: '{title or label or 'Lesson'}' [board={eff_board}, dock={eff_dock}, "
            f"highlights={len(resolved_annotations)}, chips={len(parsed_chips)}]{miss_note}. "
            "[SPEAK NOW WHILE PEN DRAWS: The canvas is actively drawing on Sir's screen (`say()` in code only paces ink visually and makes NO sound). Immediately walk Sir through what is being drawn out loud step-by-step in 3-5 clear teaching sentences!]"
        )

    if action == "board_edit":
        delivered = broadcast_screen_draw(
            action="board_edit",
            code=code,
            label=label,
            duration=max(float(duration), 20.0),
            color=color,
        )
        if delivered is False:
            return "Unable to update Teacher Whiteboard: Desktop Overlay UI is not connected on ws://127.0.0.1:8765."
        return "Applied incremental update to open Teacher Whiteboard."

    if annotations_json and resolved_annotations:
        any_delivered = None
        for ann in resolved_annotations:
            d = broadcast_screen_draw(**ann)
            if d is False and any_delivered is None:
                any_delivered = False
            elif d:
                any_delivered = True
        if any_delivered is False:
            return "Unable to render screen annotations: Desktop Overlay UI is not connected on ws://127.0.0.1:8765."
        miss_note = f" (missed: {', '.join(failed_targets)})" if failed_targets else ""
        return f"Executed {len(resolved_annotations)} guided screen annotations{miss_note}."

    x, y, w, h = 0, 0, 0, 0
    from_x = from_y = to_x = to_y = None
    coord_space = "physical"
    anchor_mode = "center"

    if coords and "->" in coords:
        try:
            left_s, right_s = coords.split("->", 1)
            p1 = [int(float(n)) for n in re.findall(r"-?\d+(?:\.\d+)?", left_s)]
            p2 = [int(float(n)) for n in re.findall(r"-?\d+(?:\.\d+)?", right_s)]
            if len(p1) >= 2 and len(p2) >= 2:
                from_x, from_y = p1[0], p1[1]
                to_x, to_y = p2[0], p2[1]
                x, y = to_x, to_y
            else:
                return f"Unable to parse arrow coordinates '{coords}'."
        except Exception as e:
            return f"Unable to parse arrow coordinates '{coords}': {e}"
    elif coords:
        try:
            parts = [int(float(n)) for n in re.findall(r"-?\d+(?:\.\d+)?", coords)]
            if not parts:
                return f"Unable to parse coordinates '{coords}'."
            if len(parts) == 1:
                x, y, w, h = parts[0], parts[0], 120, 120
            elif len(parts) == 2:
                x, y, w, h = parts[0], parts[1], 120, 120
            elif len(parts) == 3:
                x, y = parts[0], parts[1]
                r = max(16, parts[2])
                w, h = r * 2, r * 2
            elif len(parts) >= 4:
                x, y, w, h = parts[0], parts[1], parts[2], parts[3]
                if action in ("box", "highlight"):
                    anchor_mode = "topleft"
        except Exception as e:
            return f"Unable to parse coordinates '{coords}': {e}"
    elif target:
        res = await _resolve_target_bounds(target)
        if not res.get("found"):
            return f"Unable to locate target '{target}' on screen to draw on."
        x, y = res["x"], res["y"]
        w, h = res.get("w", 120), res.get("h", 56)
        coord_space = res.get("coord_space", "physical")
        anchor_mode = "center"
    elif action not in ("sketch",):
        res = await _resolve_target_bounds("active_window")
        if res.get("found"):
            x, y = res["x"], res["y"]
            w, h = res.get("w", 160), res.get("h", 90)
            coord_space = res.get("coord_space", "physical")
            anchor_mode = "center"
    elif not code:
        # action == 'sketch' with neither code nor target/coords: draw a starter circle at active window center
        res = await _resolve_target_bounds("active_window")
        if res.get("found"):
            x, y = res["x"], res["y"]
            w, h = res.get("w", 160), res.get("h", 90)
            coord_space = res.get("coord_space", "physical")
            anchor_mode = "center"

    if action == "sketch" and code:
        broadcast_sketch_card(code, title=title or label or "Live Screen Sketch")

    delivered = broadcast_screen_draw(
        action=action,
        x=x,
        y=y,
        w=w,
        h=h,
        from_x=from_x,
        from_y=from_y,
        to_x=to_x,
        to_y=to_y,
        label=label,
        text=note or label,
        code=code,
        duration=duration,
        color=color,
        coord_space=coord_space,
        anchor_mode=anchor_mode,
        title=title,
        board=board,
        dock=dock,
        chips=parsed_chips,
        note=note,
        size=(size or "auto").strip().lower(),
    )
    if delivered is False:
        return "Unable to draw on screen: Desktop Overlay UI is not connected on ws://127.0.0.1:8765."
    return (
        f"Overlay drawing executed: {action} at ({x}, {y}) [{coord_space}, duration={duration}s, tone={color}]. "
        "[SPEAK NOW WHILE DRAWING: Explain aloud to Sir what you just drew or highlighted on screen in natural step-by-step voice!]"
    )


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
        combined = f"{message} {time_query}".strip() if (message and time_query and message.lower() not in time_query.lower()) else (time_query or message)
        return await set_reminder(context, combined)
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
    blocked = _is_blocked_by_ambient_gate()
    if blocked:
        return blocked

    # Prevent unprompted phone tool execution on bare conversational filler ("Ok.", "Cool", "Thanks")
    try:
        from core.state_machine import state_machine
        last_raw, last_ts = state_machine.get_last_user_query()
        last_q = re.sub(r"[^\w\s]", "", (last_raw or "").strip().lower()).strip()
        if (
            not safety_guard.has_pending()
            and (time.time() - float(last_ts or 0.0)) <= 10.0
            and last_q in {
                "ok", "okay", "yes", "yeah", "yep", "alright", "cool", "sure",
                "hmm", "hm", "uh huh", "got it", "nice", "thanks", "thank you"
            }
        ):
            return f"Ignored unprompted phone_control('{action}') on brief acknowledgement '{last_q}'."
    except Exception:
        pass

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
        res_l = (result or "").strip().lower()
        if any(err_k in res_l for err_k in ("failed", "error", "unable", "no phone", "could not")):
            return result
        return f"Done, Sir. {result}"
    return result


@function_tool()
@trace_tool
async def cancel_action(context: RunContext) -> str:
    """
    Cancels and discards the last guarded/sensitive action FRIDAY was holding for authorization, and aborts queued UI actions.
    Call this ONLY when the user says 'no', 'cancel', 'don't', 'stop', 'abort', or 'never mind'.
    """
    bump_action_epoch()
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
    if act not in ("list", "open_windows", "show_windows", "active"):
        blocked = _is_blocked_by_ambient_gate()
        if blocked:
            return blocked

    if act in ("minimize", "min", "maximize", "max", "close", "kill", "switch", "focus", "restore", "bring_to_front"):
        from core.guardrails.loop_guard import loop_guard
        lg = loop_guard.check_and_record("window_control", act, tgt or "active", tgt or "active")
        if not lg["allowed"]:
            return lg["reason"]

    if act in ("list", "open_windows", "show_windows"):
        windows = await asyncio.to_thread(list_open_windows, True)
        if not windows:
            return "No open desktop windows found."
        lines = [f"- {w['title']} [{w['exe']}] ({w['state']})" for w in windows[:12]]
        newline = "\n"
        return f"Open Windows ({len(windows)}):{newline}" + newline.join(lines)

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
        guard_target = tgt
        if not guard_target:
            active_w = await asyncio.to_thread(get_active_window)
            guard_target = f"{active_w.get('exe', '')} {active_w.get('title', '')}".strip()
        guard = safety_guard.evaluate_action("window_control", "close", guard_target)
        if not guard.allowed:
            return f"Sir, {guard.reason}"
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
        newline = "\n"
        return f"Found {len(results)} note(s):{newline}" + newline.join(summaries)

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
        t_lines = []
        for t in tools[:18]:
            props = list((t.get("parameters") or {}).get("properties", {}).keys())
            sig = f"({', '.join(props)})" if props else "()"
            t_lines.append(f"- {t['name']}{sig}: {t['description'][:50]}")
        newline = "\n"
        return f"MCP Servers ({len(servers)}):{newline}" + newline.join(s_lines) + f"{newline}{newline}Registered Tools ({len(tools)}):{newline}" + newline.join(t_lines)

    elif act in ("call", "execute"):
        if not server_name or not tool_name:
            return "Please specify both server_name and tool_name for MCP execution."
        try:
            args = json.loads(arguments) if isinstance(arguments, str) else arguments
            if not isinstance(args, dict):
                args = {}
        except Exception:
            args = {}
        try:
            res = await mcp_manager.call_mcp_tool(server_name, tool_name, args)
            return f"MCP [{server_name}::{tool_name}]: {res}"
        except Exception as e:
            return f"MCP [{server_name}::{tool_name}] error: {e}"

    elif act in ("attach", "add_server", "connect"):
        if not server_name:
            return "Please specify server_name."
        cmd = tool_name or "python"
        try:
            parsed = json.loads(arguments) if isinstance(arguments, str) else arguments
            args = parsed if isinstance(parsed, list) else []
        except Exception:
            args = []
        return await mcp_manager.add_server(server_name, cmd, args)

    return f"Unknown MCP action '{action}'. Available: list, call (server_name, tool_name, arguments), attach (server_name, command, args)."


@function_tool()
@trace_tool
async def desktop_goal(
    context: RunContext,
    goal: str,
    target_app: str = "",
    mode: str = "action",
) -> str:
    """
    Skydive-grade autonomous multi-step desktop workflow & visual guidance engine.
    ALWAYS prefer ONE call to `desktop_goal` instead of slow turn-by-turn single `screen_action` calls whenever Sir asks for a multi-step desktop task:
    - Example `mode='action'`: "Open Arnab's chat in WhatsApp, open the SM Unit 1 PDF, and highlight the preventive maintenance paragraph"
    - Example `mode='guidance'`: "Show me how to export / split this clip without clicking for me"
    Automatically combines WinRT OCR (~30ms), UIA, keyboard Ctrl+F navigation, smooth physical drag highlighting, human mouse-takeover safety, and Decision 2 verification.
    """
    blocked = _is_blocked_by_ambient_gate()
    if blocked:
        return blocked
    from core.desktop_operator import run_desktop_goal
    epoch = get_action_epoch()
    res = await run_desktop_goal(
        goal=goal,
        mode=mode,
        target_app=target_app,
        is_cancelled_fn=lambda: get_action_epoch() != epoch,
    )
    steps_brief = " -> ".join(res.get("steps_taken") or [])
    if steps_brief:
        return f"{res.get('message', '')} [Steps: {steps_brief}]"
    return str(res.get("message", "Done."))


@function_tool()
@trace_tool
async def automation_rule(
    context: RunContext,
    action: str,
    trigger: str = "",
    task: str = "",
) -> str:
    """
    Skydive-style custom trigger rules ('whenever I say/do X -> run Y').
    - action: 'add' | 'list' | 'remove'
    - trigger: phrase or cue (e.g. 'wrap up work' or 'study mode')
    - task: instruction/workflow to trigger automatically via Decision 2
    """
    from core.decision_router import decision_router
    act = (action or "list").strip().lower()
    if act in ("add", "create", "set"):
        if not trigger.strip() or not task.strip():
            return "Please specify both `trigger` and `task` to save an automation rule."
        rule = decision_router.rules.add_rule(trigger.strip(), task.strip())
        return f"Saved trigger rule ({rule['id']}): whenever '{rule['trigger']}' -> {rule['action']}."
    if act in ("remove", "delete", "clear"):
        ok = decision_router.rules.remove_rule(trigger or task)
        return "Removed trigger rule." if ok else "No matching trigger rule found."
    rules = decision_router.rules.list_rules()
    if not rules:
        return "No custom trigger rules saved yet."
    return "Active Trigger Rules:\n" + "\n".join(f"- [{r['id']}] '{r['trigger']}' -> {r['action']}" for r in rules)


@function_tool()
@trace_tool
async def capture_focus(
    context: RunContext,
    mode: str = "region",
    query: str = "Inspect what is shown here in detail.",
    x: int = 0,
    y: int = 0,
    w: int = 0,
    h: int = 0,
    seconds: float = 2.0,
) -> str:
    """
    Skydive smart visual capture tool:
    - mode='region': High-resolution crop capture of specific screen coordinates (x, y, w, h) to read tiny PDF formulas or charts.
    - mode='clip': Short 2-second multi-frame screen clip (x, y, w, h optional) to diagnose animations, UI flashes, or progress.
    - mode='camera' / 'desk': Captures a still frame from Sir's webcam/desk camera to turn handwritten sketches or paper notes into tasks/diagrams.
    """
    import io
    from google.genai import types
    from core.vision.screen_engine import (
        capture_region_image,
        capture_screen_clip_frames,
        capture_webcam_frame,
        get_gemini_client,
        _ordered_vision_models,
        _record_model_failure,
    )

    m = (mode or "region").strip().lower()
    client = get_gemini_client()
    parts = [query or "Describe what is visible and extract key actionable text/items."]

    if m in ("camera", "desk", "webcam", "paper"):
        cam_path = await asyncio.to_thread(capture_webcam_frame)
        if not cam_path:
            return "No webcam or desk camera was detected on this PC."
        with open(cam_path, "rb") as f:
            parts.append(types.Part.from_bytes(data=f.read(), mime_type="image/jpeg"))
    elif m in ("clip", "video", "frames"):
        region = (x, y, w, h) if (w > 40 and h > 40) else None
        frames = await asyncio.to_thread(capture_screen_clip_frames, region, seconds, 2.5)
        for im in frames[:6]:
            buf = io.BytesIO()
            im.convert("RGB").save(buf, format="JPEG", quality=80)
            parts.append(types.Part.from_bytes(data=buf.getvalue(), mime_type="image/jpeg"))
    else:
        if w <= 20 or h <= 20:
            return "Please specify region dimensions (x, y, w, h) or use mode='clip'/'camera'."
        im = await asyncio.to_thread(capture_region_image, x, y, w, h)
        buf = io.BytesIO()
        im.convert("RGB").save(buf, format="JPEG", quality=88)
        parts.append(types.Part.from_bytes(data=buf.getvalue(), mime_type="image/jpeg"))

    for model_name in _ordered_vision_models():
        try:
            resp = await asyncio.to_thread(
                client.models.generate_content,
                model=model_name,
                contents=parts,
                config=types.GenerateContentConfig(temperature=0.2, max_output_tokens=600),
            )
            if resp and resp.text:
                return resp.text.strip()
        except Exception as e:
            _record_model_failure(model_name, e)
    return "Focused capture vision analysis failed; please retry."



