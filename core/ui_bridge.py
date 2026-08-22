import json
import logging
import asyncio
import threading
import websockets

log = logging.getLogger(__name__)

logging.getLogger("websockets").setLevel(logging.WARNING)
logging.getLogger("websockets.server").setLevel(logging.WARNING)
logging.getLogger("websockets.protocol").setLevel(logging.WARNING)

connected_clients = set()
_ws_server_started = False
_main_loop = None
_wake_callback = None

def set_wake_callback(callback):
    """Register a callback to be called when the UI sends a wake event."""
    global _wake_callback
    _wake_callback = callback

async def websocket_handler(websocket):
    connected_clients.add(websocket)
    try:
        # Send initial online state
        await websocket.send(json.dumps({
            "type": "state",
            "state": "breathing",
            "text": "FRIDAY",
            "tool": ""
        }))
        # Listen for incoming messages (wake events, dashboard toggle)
        async for message in websocket:
            try:
                data = json.loads(message)
                msg_type = data.get("type", "")
                if msg_type == "wake" and _wake_callback:
                    _wake_callback()
                    log.info("Wake event received from Dynamic Island click.")
            except json.JSONDecodeError:
                pass
    except websockets.ConnectionClosed:
        pass
    finally:
        connected_clients.discard(websocket)

async def start_websocket_server(port: int = 8765):
    global _main_loop
    _main_loop = asyncio.get_running_loop()
    server = await websockets.serve(websocket_handler, "127.0.0.1", port)
    log.info(f"⚡ UI WebSocket Server active on ws://127.0.0.1:{port}")
    await server.wait_closed()

def broadcast_state(state: str, text: str = "", tool: str = ""):
    """Thread-safe state broadcast to all connected UI clients."""
    if not connected_clients or not _main_loop:
        return
    msg = json.dumps({
        "type": "state",
        "state": state,
        "text": text,
        "tool": tool
    })
    asyncio.run_coroutine_threadsafe(_send_to_all(msg), _main_loop)

def broadcast_audio_level(level: float):
    """Thread-safe audio level broadcast to all connected UI clients."""
    if not connected_clients or not _main_loop:
        return
    msg = json.dumps({
        "type": "audio_level",
        "level": float(level)
    })
    asyncio.run_coroutine_threadsafe(_send_to_all(msg), _main_loop)

async def _send_to_all(msg: str):
    if connected_clients:
        await asyncio.gather(
            *(client.send(msg) for client in list(connected_clients)),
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
        try:
            loop.run_until_complete(start_websocket_server(8765))
        except OSError:
            pass

    thread = threading.Thread(target=_run_server, daemon=True)
    thread.start()
