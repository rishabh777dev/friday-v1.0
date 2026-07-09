import sys
import os
# Add the project root to the Python path
project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, project_root)

from dotenv import load_dotenv
from datetime import datetime, timedelta
from livekit import agents, rtc
from livekit.agents import AgentServer, AgentSession, Agent, room_io, function_tool, llm
import asyncio
import numpy as np
import websockets
from livekit.plugins import (
    noise_cancellation,
)
from livekit.plugins import google
from prompts.instructions import AGENT_INSTRUCTION, SESSION_INSTRUCTION
from tools.system_tools import get_weather, search_web, send_email
from skills.system_control.open_app import open_app, close_app
from skills.system_control.folder_file import folder_file
from skills.system_control.scroll import scroll
from skills.productivity.spotify_interact import (
    spotify_play_pause, spotify_next, spotify_previous,
    spotify_volume, spotify_search_play, spotify_get_current,
    spotify_create_playlist
)
from skills.productivity.browser_interact import (
    browser_open_url, browser_search_google, browser_navigate,
    browser_click_element, browser_fill_form, browser_extract_text,
    browser_take_screenshot, browser_close_tab, browser_search_youtube,
    browser_play_youtube_video, browser_open_youtube
)

# WebSocket server state
connected_clients = set()

async def websocket_handler(websocket):
    """Handles WebSocket connections."""
    connected_clients.add(websocket)
    try:
        await websocket.wait_closed()
    finally:
        connected_clients.remove(websocket)

async def start_websocket_server(port: int = 8765):
    """Starts the WebSocket server on the given port."""
    server = await websockets.serve(websocket_handler, "localhost", port)
    print(f"🔊 WebSocket server started on ws://localhost:{port}")
    await server.wait_closed()

async def broadcast_amplitude(amplitude: float):
    """Broadcasts amplitude to all connected WebSocket clients."""
    if connected_clients:
        message = str(amplitude)
        # Use asyncio.gather to send to all clients concurrently
        await asyncio.gather(*(client.send(message) for client in connected_clients))


@function_tool()
async def get_datetime(context: agents.RunContext) -> str:
    """Get the current date and time"""
    current = datetime.now()
    date_str = current.strftime("%B %d, %Y")
    time_str = current.strftime("%I:%M %p")
    return f"The current date is {date_str} and the time is {time_str}"


load_dotenv()


class Assistant(Agent):
    def __init__(self) -> None:
        # Configure the LLM model with reasonable settings
        model = google.beta.realtime.RealtimeModel(
            model="gemini-2.5-flash-native-audio-preview-09-2025",
            voice="Aoede",
            temperature=0.7,
        )

        # Load user data text and append to instructions so LLM can access it directly
        user_data_text = ""
        try:
            base_dir = os.path.dirname(os.path.dirname(__file__))
            user_data_path = os.path.join(base_dir, "prompts", "user_data.txt")
            if os.path.exists(user_data_path):
                with open(user_data_path, "r", encoding="utf-8") as f:
                    user_data_text = f.read().strip()
        except Exception:
            user_data_text = ""

        combined_instructions = AGENT_INSTRUCTION
        if user_data_text:
            combined_instructions = f"{AGENT_INSTRUCTION}\n\n# User Data (read-only for context)\n{user_data_text}"

        super().__init__(
            instructions=combined_instructions,
            llm=model,
            tools=[
                get_weather,
                send_email,
                # search_web,  # Replaced with browser_search_google
                # Automation tools
                close_app,
                open_app,
                folder_file,
                get_datetime,
                scroll,
                # Spotify interaction tools
                spotify_play_pause,
                spotify_next,
                spotify_previous,
                spotify_volume,
                spotify_search_play,
                spotify_get_current,
                spotify_create_playlist,
                # Browser interaction tools
                browser_open_url,
                browser_search_google,
                browser_navigate,
                browser_click_element,
                browser_fill_form,
                browser_extract_text,
                browser_take_screenshot,
                browser_close_tab,
                browser_search_youtube,
                browser_play_youtube_video,
                browser_open_youtube,
            ],
        )

async def audio_level_monitor(room: rtc.Room):
    """Monitors the audio level of the local participant and broadcasts it."""
    audio_stream = rtc.AudioStream(room.local_participant.tracks[0].track)
    async for audio_frame in audio_stream:
        # Simple RMS calculation for amplitude
        audio_data = np.frombuffer(audio_frame.data, dtype=np.int16)
        rms = np.sqrt(np.mean(audio_data**2))
        
        # Normalize to a 0.0 - 1.0 scale
        # This may need tuning based on microphone sensitivity
        normalized_rms = min(rms / 5000.0, 1.0)
        
        await broadcast_amplitude(normalized_rms)

server = AgentServer()

# Start WebSocket server in a background thread when module loads
def run_websocket_server():
    """Run the WebSocket server in a separate thread with its own event loop."""
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    # Try default port, and fall back to nearby ports if address is in use
    for port in range(8765, 8775):
        try:
            loop.run_until_complete(start_websocket_server(port))
            return
        except OSError as e:
            # Address already in use -> try next port
            if getattr(e, 'errno', None) in (98, 10048):
                print(f"⚠️ WebSocket port {port} unavailable, trying next port...")
                continue
            else:
                raise

import threading
websocket_thread = threading.Thread(target=run_websocket_server, daemon=True)
websocket_thread.start()

@server.rtc_session()
async def rtc_session(ctx: agents.JobContext):
    session = AgentSession()

    await session.start(
        room=ctx.room,
        agent=Assistant(),
        room_options=room_io.RoomOptions(
            audio_input=room_io.AudioInputOptions(
                noise_cancellation=noise_cancellation.BVC(),
            ),
        ),
    )
    
    # Start audio level monitor after session is started
    audio_monitor_task = asyncio.create_task(audio_level_monitor(ctx.room))

    await ctx.connect()

    await session.generate_reply(
        instructions=SESSION_INSTRUCTION,
    )
    
    # Keep the audio monitor running
    await audio_monitor_task

if __name__ == "__main__":
    agents.cli.run_app(server)