import asyncio
from http import HTTPStatus
import json
import logging
import os
import threading
import time
from typing import Callable, Optional, Dict, Any
import websockets

log = logging.getLogger(__name__)

logging.getLogger("websockets").setLevel(logging.WARNING)
logging.getLogger("websockets.server").setLevel(logging.WARNING)
logging.getLogger("websockets.protocol").setLevel(logging.WARNING)

connected_clients = set()
_overlay_clients = set()
_clients_lock = threading.Lock()
_ws_server_started = False
_main_loop = None

# Active UI state tracking to eliminate rapid state-overwrite flashing
_last_state_payload: Dict[str, Any] = {
    "type": "state",
    "state": "connecting",
    "text": "Initializing FRIDAY...",
    "tool": ""
}
_active_tool_depth = 0
_active_tool_label = ""
_active_tool_state = ""

# Runtime UI config & action callbacks pushed from Electron AGUI
_ui_action_handler: Optional[Callable[[Dict[str, Any]], None]] = None
_ui_config_path = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "data",
    "ui_config.json",
)
_ui_config: Dict[str, Any] = {
    "audioDucking": True,
    "cursorGlideSpeed": 700,
    "persistentInjector": True,
    "writingContext": "concise",
    "selectedVoice": "Aoede",
}

def _load_ui_config() -> None:
    try:
        if os.path.exists(_ui_config_path):
            with open(_ui_config_path, "r", encoding="utf-8") as f:
                saved = json.load(f)
            if isinstance(saved, dict):
                _ui_config.update(saved)
    except Exception:
        pass

def _save_ui_config() -> None:
    try:
        os.makedirs(os.path.dirname(_ui_config_path), exist_ok=True)
        with open(_ui_config_path, "w", encoding="utf-8") as f:
            json.dump(_ui_config, f, indent=2)
    except Exception:
        pass

_load_ui_config()
_display_metrics: Dict[str, Any] = {
    "width": 1920,
    "height": 1080,
    "dpr": 1.0,
    "boundsX": 0,
    "boundsY": 0,
}

def register_ui_action_handler(handler: Callable[[Dict[str, Any]], None]) -> None:
    """Registers a callback from the active voice agent to handle bidirectional UI actions."""
    global _ui_action_handler
    _ui_action_handler = handler

def get_ui_config() -> Dict[str, Any]:
    return dict(_ui_config)

def get_display_metrics() -> Dict[str, Any]:
    return dict(_display_metrics)

def begin_tool_state(state: str, tool_label: str) -> None:
    """Marks a tool as actively running so concurrent LiveKit state hooks do not overwrite it."""
    global _active_tool_depth, _active_tool_label, _active_tool_state
    with _clients_lock:
        _active_tool_depth += 1
        _active_tool_label = tool_label
        _active_tool_state = state
    broadcast_state(state, tool=tool_label)

def end_tool_state() -> None:
    """Decrements active tool count when tool execution finishes."""
    global _active_tool_depth, _active_tool_label, _active_tool_state
    with _clients_lock:
        _active_tool_depth = max(0, _active_tool_depth - 1)
        if _active_tool_depth == 0:
            _active_tool_label = ""
            _active_tool_state = ""

def is_tool_running() -> bool:
    with _clients_lock:
        return _active_tool_depth > 0

async def websocket_handler(websocket):
    global _ui_config, _display_metrics
    with _clients_lock:
        connected_clients.add(websocket)
        initial_state = dict(_last_state_payload)
    try:
        # Send latest authoritative state and persisted UI config on connect
        await websocket.send(json.dumps(initial_state))
        await websocket.send(json.dumps({"type": "ui_config", "config": get_ui_config()}))
        async for raw_msg in websocket:
            try:
                data = json.loads(raw_msg)
            except Exception:
                continue
            msg_type = data.get("type")
            if msg_type == "display_metrics":
                with _clients_lock:
                    _overlay_clients.add(websocket)
                _display_metrics.update({
                    "width": int(data.get("width", 1920) or 1920),
                    "height": int(data.get("height", 1080) or 1080),
                    "dpr": float(data.get("dpr", 1.0) or 1.0),
                    "boundsX": int(data.get("boundsX", 0) or 0),
                    "boundsY": int(data.get("boundsY", 0) or 0),
                })
            elif msg_type == "ui_config":
                cfg = data.get("config") or {}
                _ui_config.update(cfg)
                _save_ui_config()
                if _ui_action_handler:
                    try:
                        _ui_action_handler({"type": "ui_config", "config": dict(_ui_config)})
                    except Exception as e:
                        log.debug(f"UI config handler notice: {e}")
            elif msg_type == "ui_action":
                act = (data.get("action") or "").lower()
                if act == "project_sketch" and data.get("code"):
                    broadcast_screen_draw(
                        action="sketch",
                        code=data["code"],
                        label=data.get("label", "Friday Sketch"),
                        duration=float(data.get("duration", 20.0)),
                    )
                elif act == "test_bubble":
                    sw = int(_display_metrics.get("width", 1920) * _display_metrics.get("dpr", 1.0))
                    sh = int(_display_metrics.get("height", 1080) * _display_metrics.get("dpr", 1.0))
                    cx = sw // 2
                    cy = sh // 2
                    broadcast_screen_draw(
                        action="circle",
                        x=cx,
                        y=cy,
                        w=160,
                        h=90,
                        label="HUD Calibrated",
                        color="mint",
                        duration=5.0,
                        coord_space="physical",
                    )
                    broadcast_screen_draw(
                        action="bubble",
                        x=cx,
                        y=cy - 40,
                        text="FRIDAY ClickyDraw overlay active & DPI-calibrated.",
                        color="mint",
                        duration=5.5,
                        coord_space="physical",
                    )
                elif act == "clear_drawings":
                    broadcast_screen_clear()
                if _ui_action_handler:
                    try:
                        _ui_action_handler(data)
                    except Exception as e:
                        log.debug(f"UI action handler notice: {e}")
    except websockets.exceptions.ConnectionClosed:
        pass
    finally:
        with _clients_lock:
            connected_clients.discard(websocket)
            _overlay_clients.discard(websocket)

def _process_health_request(connection, request):
    if getattr(request, "path", "") == "/healthz":
        return connection.respond(HTTPStatus.OK, "ok\n")
    return None


async def start_websocket_server(port: int = 8765):
    global _main_loop
    loop = asyncio.get_running_loop()
    server = await websockets.serve(
        websocket_handler,
        "127.0.0.1",
        port,
        reuse_address=True,
        process_request=_process_health_request,
    )
    _main_loop = loop
    log.info(f"⚡ UI WebSocket Server active on ws://127.0.0.1:{port}")
    await server.wait_closed()

def broadcast_state(state: str, text: str = "", tool: str = ""):
    """Thread-safe state broadcast to all connected UI clients."""
    global _last_state_payload
    payload = {
        "type": "state",
        "state": state,
        "text": text,
        "tool": tool
    }
    with _clients_lock:
        _last_state_payload = payload
        clients_exist = bool(connected_clients)
        loop = _main_loop
    if not clients_exist or not loop:
        return
    msg = json.dumps(payload)
    try:
        asyncio.run_coroutine_threadsafe(_send_to_all(msg), loop)
    except Exception:
        pass

def broadcast_transcript(role: str, text: str):
    """Thread-safe live transcript entry broadcast to Electron AGUI feed."""
    if not text or not text.strip():
        return
    with _clients_lock:
        clients_exist = bool(connected_clients)
        loop = _main_loop
    if not clients_exist or not loop:
        return
    msg = json.dumps({
        "type": "transcript",
        "role": role,
        "text": text.strip(),
        "ts": time.strftime("%H:%M:%S"),
    })
    try:
        asyncio.run_coroutine_threadsafe(_send_to_all(msg), loop)
    except Exception:
        pass

def broadcast_audio_level(level: float, source: str = "agent"):
    """Thread-safe audio level broadcast to all connected UI clients."""
    with _clients_lock:
        clients_exist = bool(connected_clients)
        loop = _main_loop
    if not clients_exist or not loop:
        return
    msg = json.dumps({
        "type": "audio_level",
        "level": float(level),
        "source": source,
    })
    try:
        asyncio.run_coroutine_threadsafe(_send_to_all(msg), loop)
    except Exception:
        pass

def broadcast_command(command: str, payload: Optional[Dict[str, Any]] = None):
    """Thread-safe command broadcast to all connected UI clients."""
    with _clients_lock:
        clients_exist = bool(connected_clients)
        loop = _main_loop
    if not clients_exist or not loop:
        return
    data = {
        "type": "command",
        "command": command,
    }
    if payload:
        data.update(payload)
    msg = json.dumps(data)
    try:
        asyncio.run_coroutine_threadsafe(_send_to_all(msg), loop)
    except Exception:
        pass

def broadcast_sketch_card(code: str, title: str = "Live Sketch"):
    """Broadcasts ClickyDraw code to the expanded Notch Sketch Studio card."""
    with _clients_lock:
        clients_exist = bool(connected_clients)
        loop = _main_loop
    if not clients_exist or not loop:
        return
    msg = json.dumps({
        "type": "sketch_card",
        "code": code,
        "title": title,
    })
    try:
        asyncio.run_coroutine_threadsafe(_send_to_all(msg), loop)
    except Exception:
        pass

def broadcast_screen_draw(
    action: str,
    x: int = 0,
    y: int = 0,
    w: int = 0,
    h: int = 0,
    from_x: Optional[int] = None,
    from_y: Optional[int] = None,
    to_x: Optional[int] = None,
    to_y: Optional[int] = None,
    label: str = "",
    text: str = "",
    code: str = "",
    duration: float = 6.0,
    color: str = "mint",
    coord_space: str = "physical",
    anchor_mode: str = "center",
    title: str = "",
    board: str = "",
    dock: str = "",
    chips: Optional[list] = None,
    pinned: bool = False,
    annotations: Optional[list] = None,
    note: str = "",
    edit_op: Optional[Dict[str, Any]] = None,
    size: str = "",
) -> bool:
    """Thread-safe HeyClicky over-the-screen vector drawing, Teacher Paper Board & walkthrough broadcast."""
    with _clients_lock:
        clients_exist = bool(connected_clients)
        overlay_count = len(_overlay_clients)
        loop = _main_loop
    if not clients_exist or not loop:
        log.warning(f"⚠️ broadcast_screen_draw('{action}') skipped: no UI clients connected on ws://127.0.0.1:8765.")
        return False
    if overlay_count == 0:
        log.warning(f"⚠️ broadcast_screen_draw('{action}') sent to HUD, but 0 overlay windows have registered display_metrics yet.")
    payload = {
        "type": "overlay_draw",
        "action": action,
        "x": x,
        "y": y,
        "w": w,
        "h": h,
        "from_x": from_x,
        "from_y": from_y,
        "to_x": to_x,
        "to_y": to_y,
        "label": label,
        "text": text,
        "code": code,
        "duration": duration,
        "color": color,
        "coord_space": coord_space,
        "anchor_mode": anchor_mode,
    }
    if title:
        payload["title"] = title
    if board:
        payload["board"] = board
    if dock:
        payload["dock"] = dock
    if chips:
        payload["chips"] = chips
    if pinned:
        payload["pinned"] = True
    if annotations:
        payload["annotations"] = annotations
    if note:
        payload["note"] = note
    if edit_op:
        payload["edit_op"] = edit_op
    if size:
        payload["size"] = size
    msg = json.dumps(payload)
    try:
        asyncio.run_coroutine_threadsafe(_send_to_all(msg), loop)
        return overlay_count > 0 or clients_exist
    except Exception:
        return False

def broadcast_screen_clear():
    """Thread-safe clear all screen annotations broadcast."""
    with _clients_lock:
        clients_exist = bool(connected_clients)
        loop = _main_loop
    if not clients_exist or not loop:
        return
    msg = json.dumps({"type": "overlay_clear"})
    try:
        asyncio.run_coroutine_threadsafe(_send_to_all(msg), loop)
    except Exception:
        pass

async def _send_to_all(msg: str):
    with _clients_lock:
        targets = list(connected_clients)
    if targets:
        await asyncio.gather(
            *(client.send(msg) for client in targets),
            return_exceptions=True
        )

def ensure_ui_bridge_running():
    global _ws_server_started
    if _ws_server_started:
        return
    _ws_server_started = True

    def _run_server():
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        for attempt in range(8):
            try:
                loop.run_until_complete(start_websocket_server(8765))
                return
            except OSError as e:
                log.warning(f"⚠️ UI WebSocket Server bind attempt {attempt + 1}/8 on 127.0.0.1:8765 failed ({e}).")
                time.sleep(1.25)
        _ws_server_started_reset()

    def _ws_server_started_reset():
        global _ws_server_started
        _ws_server_started = False

    thread = threading.Thread(target=_run_server, daemon=True, name="UIBridgeServer")
    thread.start()
