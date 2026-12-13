from core.ui_bridge import broadcast_screen_draw, broadcast_screen_clear, broadcast_sketch_card
from core.unified_tools import (
    get_datetime as _lk_get_datetime,
    system_control as _lk_system_control,
    browser_control as _lk_browser_control,
    screen_awareness as _lk_screen_awareness,
    screen_action as _lk_screen_action,
    screen_draw as _lk_screen_draw,
    media_control as _lk_media_control,
    memory_control as _lk_memory_control,
    comms_and_reminders as _lk_comms_and_reminders,
    phone_control as _lk_phone_control,
    confirm_action as _lk_confirm_action,
    cancel_action as _lk_cancel_action,
    window_control as _lk_window_control,
    second_brain as _lk_second_brain,
    mcp_control as _lk_mcp_control,
)
from tools.system_tools import search_web as _lk_search_web
import inspect
import logging
from typing import Optional

log = logging.getLogger(__name__)


def _unwrap_tool(tool_obj):
    """Extracts the raw decorated async function (already wrapped with @trace_tool & guardrails) for Google ADK."""
    if hasattr(tool_obj, "func"):
        return tool_obj.func
    return tool_obj


def _make_adk_wrapper(tool_obj):
    raw_fn = _unwrap_tool(tool_obj)
    sig = inspect.signature(raw_fn)
    if "context" not in sig.parameters:
        return raw_fn

    import functools
    params = [p for name, p in sig.parameters.items() if name != "context"]
    new_sig = sig.replace(parameters=params)

    @functools.wraps(raw_fn)
    async def adk_callable(*args, **kwargs):
        return await raw_fn(None, *args, **kwargs)

    adk_callable.__signature__ = new_sig
    return adk_callable


get_datetime = _make_adk_wrapper(_lk_get_datetime)
system_control = _make_adk_wrapper(_lk_system_control)
browser_control = _make_adk_wrapper(_lk_browser_control)
screen_awareness = _make_adk_wrapper(_lk_screen_awareness)
screen_action = _make_adk_wrapper(_lk_screen_action)
screen_draw = _make_adk_wrapper(_lk_screen_draw)
media_control = _make_adk_wrapper(_lk_media_control)
memory_control = _make_adk_wrapper(_lk_memory_control)
comms_and_reminders = _make_adk_wrapper(_lk_comms_and_reminders)
phone_control = _make_adk_wrapper(_lk_phone_control)
confirm_action = _make_adk_wrapper(_lk_confirm_action)
cancel_action = _make_adk_wrapper(_lk_cancel_action)
window_control = _make_adk_wrapper(_lk_window_control)
second_brain = _make_adk_wrapper(_lk_second_brain)
mcp_control = _make_adk_wrapper(_lk_mcp_control)
search_web = _make_adk_wrapper(_lk_search_web)

# Full parity with LiveKit unified toolset + safety guardrails
ALL_ADK_TOOLS = [
    get_datetime,
    system_control,
    browser_control,
    search_web,
    screen_awareness,
    screen_action,
    screen_draw,
    media_control,
    memory_control,
    comms_and_reminders,
    phone_control,
    confirm_action,
    cancel_action,
    window_control,
    second_brain,
    mcp_control,
]

TOOL_MAP = {func.__name__: func for func in ALL_ADK_TOOLS}
