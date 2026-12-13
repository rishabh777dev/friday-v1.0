import time
import inspect
import logging
import functools
from datetime import datetime
from core.ui_bridge import broadcast_state, begin_tool_state, end_tool_state, is_tool_running

log = logging.getLogger(__name__)

# ANSI Color codes for clean developer console
CYAN = "\033[96m"
GREEN = "\033[92m"
YELLOW = "\033[93m"
MAGENTA = "\033[95m"
RED = "\033[91m"
BOLD = "\033[1m"
DIM = "\033[2m"
RESET = "\033[0m"

def get_timestamp() -> str:
    return datetime.now().strftime("%H:%M:%S.%f")[:-3]

def log_user_turn(text: str):
    ts = get_timestamp()
    print(f"\n{CYAN}{BOLD}[{ts}] 👤 RISHI:{RESET} {BOLD}\"{text}\"{RESET}", flush=True)

def log_agent_turn(text: str):
    ts = get_timestamp()
    print(f"{MAGENTA}{BOLD}[{ts}] 🤖 FRIDAY:{RESET} {text}", flush=True)

def log_tool_start(tool_name: str, args: dict, pos_args: tuple = ()):
    ts = get_timestamp()
    parts = []
    for i, v in enumerate(pos_args):
        parts.append(f"arg{i}='{v}'" if isinstance(v, str) else f"arg{i}={v}")
    for k, v in args.items():
        if v not in ("", None):
            parts.append(f"{k}='{v}'" if isinstance(v, str) else f"{k}={v}")
    args_str = ", ".join(parts)
    print(f"{YELLOW}[{ts}] ⚡ TOOL EXEC:{RESET} {BOLD}{tool_name}{RESET}({args_str})", flush=True)

def log_tool_finish(tool_name: str, duration_ms: float, result, error: bool = False):
    ts = get_timestamp()
    status_icon = f"{RED}❌ FAILED" if error else f"{GREEN}✅ SUCCESS"
    res_str = "" if result is None else str(result)
    res_preview = (res_str[:120] + "...") if len(res_str) > 120 else res_str
    print(f"{status_icon} [{duration_ms:.1f}ms]{RESET} ➔ {DIM}{res_preview}{RESET}", flush=True)

def get_friendly_tool_name(tool_name: str, kwargs: dict, args: tuple) -> str:
    name = (tool_name or "").lower()
    action = str(kwargs.get("action") or (args[0] if len(args) > 0 else "")).lower()
    target = str(kwargs.get("target") or kwargs.get("query") or (args[1] if len(args) > 1 else "")).strip()

    if name == "screen_draw":
        if "teach" in action or "paper_board" in action:
            return "Teaching on Board"
        if "board_edit" in action:
            return "Updating Board"
        if "guide" in action or "callout" in action:
            return f"Guiding ({target[:14]})" if target else "UI Walkthrough"
        if "solar" in action:
            return "Drawing Solar System"
        if "circle" in action:
            return f"Circling {target[:16]}" if target else "Drawing Circle"
        if "arrow" in action:
            return f"Pointing at {target[:14]}" if target else "Drawing Arrow"
        if "highlight" in action or "box" in action:
            return f"Highlighting {target[:14]}" if target else "Highlighting"
        if "clear" in action:
            return "Clearing Screen"
        return "Drawing on Screen"
    if name == "screen_awareness":
        return "Scanning Screen"
    if name == "screen_action":
        return f"UI Action ({action or 'interact'})"
    if name == "browser_control":
        return "Searching Web" if "search" in action else "Browser Control"
    if name == "media_control":
        return "Media Control"
    if name == "window_control":
        return f"Window ({action or 'focus'})"
    if name == "phone_control":
        return f"Phone ({action or 'bridge'})"
    if name == "second_brain":
        return "Vault Memory"
    if name == "mcp_control":
        return f"MCP ({kwargs.get('server_name') or action or 'hub'})"
    if name == "memory_control":
        return "Memory Recall" if "recall" in action else "Saving Memory"
    if name == "comms_and_reminders":
        return "Comms & Reminders"
    if name == "get_datetime":
        return "Checking Time"
    if name == "system_control":
        if "open" in action and target:
            return f"Opening {target[:22]}"
        return f"System ({action or 'task'})"
    return tool_name.replace("_", " ").title()

def trace_tool(tool_func):
    """Decorator for function_tools (LiveKit context-based OR ADK direct kwargs) with UI state sync."""
    sig = inspect.signature(tool_func)
    expects_context = "context" in sig.parameters

    @functools.wraps(tool_func)
    async def wrapper(*args, **kwargs):
        from core.state_machine import state_machine
        tool_name = tool_func.__name__

        # Absolute Standby & Privacy Gate: Zero tools may execute while Friday is in silent mode
        if state_machine.is_silent:
            log.warning(f"🚫 [STANDBY GATE] Blocked tool execution '{tool_name}' during silent/standby state.")
            return ""

        # Separate context cleanly for friendly label inspection
        pos_for_label = args[1:] if (expects_context and len(args) >= 1 and "context" not in kwargs) else args
        friendly_label = get_friendly_tool_name(tool_name, kwargs, pos_for_label)
        state_mode = (
            "searching"
            if ("Search" in friendly_label or "Scan" in friendly_label or "Sketch" in friendly_label)
            else "working"
        )

        begin_tool_state(state_mode, friendly_label)
        log_tool_start(tool_name, kwargs, pos_for_label)

        t0 = time.perf_counter()
        err = False
        res = ""
        try:
            if expects_context:
                if args or "context" in kwargs:
                    res = await tool_func(*args, **kwargs)
                else:
                    res = await tool_func(None, **kwargs)
            else:
                if args and len(args) >= 1 and "context" not in kwargs:
                    # Drop leaked context object if caller passed it positionally
                    first = args[0]
                    if first is None or first.__class__.__name__ == "RunContext":
                        res = await tool_func(*args[1:], **kwargs)
                    else:
                        res = await tool_func(*args, **kwargs)
                else:
                    res = await tool_func(**kwargs)

            if (
                isinstance(res, str)
                and res.strip()
                and not state_machine.is_silent
                and tool_name in ("system_control", "window_control", "browser_control", "screen_action", "screen_awareness")
                and "[LIVE DESKTOP:" not in res
            ):
                try:
                    from core.live_context import get_compact_context_footer
                    footer = get_compact_context_footer(allow_sync=False)
                    if footer:
                        res = f"{res}\n{footer}"
                except Exception:
                    pass
            return res
        except Exception as e:
            err = True
            res = str(e)
            raise
        finally:
            dt = (time.perf_counter() - t0) * 1000.0
            if not err and isinstance(res, str):
                low_res = res.strip().lower()
                if low_res.startswith((
                    "unable to ",
                    "failed to ",
                    "failed:",
                    "error:",
                    "i had trouble ",
                    "screen analysis timed out",
                    "mcp error",
                    "blocked:",
                    "phone screen analysis error",
                )):
                    err = True
            log_tool_finish(tool_name, dt, res, err)
            end_tool_state()
            if not state_machine.is_silent and not is_tool_running():
                broadcast_state("breathing" if err else "solving", tool="")
            try:
                from core.reflexion.reflexion_engine import reflexion_engine
                raw_kv = []
                for idx, pv in enumerate(pos_for_label):
                    if pv not in ("", None):
                        raw_kv.append(f"arg{idx}={pv}")
                for k, v in kwargs.items():
                    if v not in ("", None):
                        raw_kv.append(f"{k}={v}")
                args_preview = ", ".join(raw_kv)[:200]
                reflexion_engine.log_execution(
                    tool_name=tool_name,
                    args_preview=args_preview,
                    status="FAILED" if err else "SUCCESS",
                    duration_ms=round(dt, 2),
                    error_msg=str(res)[:200] if err else None,
                )
            except Exception:
                pass

    return wrapper
