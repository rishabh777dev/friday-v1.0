import time
from datetime import datetime
import logging
import functools
from core.ui_bridge import broadcast_state
from core.reflexion.reflexion_engine import reflexion_engine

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
        if v:
            parts.append(f"{k}='{v}'" if isinstance(v, str) else f"{k}={v}")
    args_str = ", ".join(parts)
    print(f"{YELLOW}[{ts}] ⚡ TOOL EXEC:{RESET} {BOLD}{tool_name}{RESET}({args_str})", flush=True)

def log_tool_finish(tool_name: str, duration_ms: float, result: str, error: bool = False):
    ts = get_timestamp()
    status_icon = f"{RED}❌ FAILED" if error else f"{GREEN}✅ SUCCESS"
    res_preview = (result[:120] + "...") if len(result) > 120 else result
    print(f"{status_icon} [{duration_ms:.1f}ms]{RESET} ➔ {DIM}{res_preview}{RESET}", flush=True)

def get_friendly_tool_name(tool_name: str, kwargs: dict, args: tuple) -> str:
    args_str = str(kwargs) + str(args)
    if "open_app" in tool_name or "open" in args_str.lower():
        # Check target app
        for a in args:
            if isinstance(a, str) and len(a) > 1 and a not in ["open_app", "open"]:
                return f"Opening {a.title()}"
        return "Opening App"
    if "browser" in tool_name:
        return "Searching Web"
    if "vision" in tool_name or "screen" in tool_name:
        return "Scanning Screen"
    if "spotify" in tool_name:
        return "Media Control"
    if "datetime" in tool_name:
        return "Checking Time"
    return tool_name.replace("_", " ").title()

def trace_tool(tool_func):
    """Decorator for function_tools to automatically log high-precision execution timings, broadcast UI state, and auto-record reflexion logs."""
    @functools.wraps(tool_func)
    async def wrapper(context, *args, **kwargs):
        tool_name = tool_func.__name__
        friendly_label = get_friendly_tool_name(tool_name, kwargs, args)
        state_mode = "searching" if "Search" in friendly_label or "Scan" in friendly_label else "working"
        
        broadcast_state(state_mode, tool=friendly_label)
        log_tool_start(tool_name, kwargs, args)
        
        args_preview = f"args={args}, kwargs={kwargs}"
        t0 = time.perf_counter()
        err = False
        res = ""
        try:
            res = await tool_func(context, *args, **kwargs)
            return res
        except Exception as e:
            err = True
            res = str(e)
            # Auto-record failure lesson into Reflexion Engine
            try:
                reflexion_engine.record_lesson(
                    task_domain=tool_name,
                    problem=f"Failed with error: {str(e)[:150]}",
                    solution="Investigate tool parameters or check service status."
                )
            except Exception:
                pass
            raise
        finally:
            dt = (time.perf_counter() - t0) * 1000.0
            log_tool_finish(tool_name, dt, res, err)
            # Log execution to Reflexion DB
            try:
                status_str = "FAILED" if err else "SUCCESS"
                reflexion_engine.log_execution(tool_name, args_preview, status_str, dt, res if err else None)
            except Exception:
                pass
            # Return to speaking or breathing state
            broadcast_state("speaking")
    return wrapper

