import sys
import os

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

import asyncio
import logging
import time
from datetime import datetime
import numpy as np
from dotenv import load_dotenv

# Add project root to sys.path
project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

load_dotenv()

from livekit import agents, rtc
from livekit.agents import AgentServer, AgentSession, Agent, room_io
from livekit.plugins import noise_cancellation, google
from google.genai import types

# Core engines & Prompts
from core.memory.memory_manager import memory_engine
from core.reflexion.reflexion_engine import reflexion_engine
from prompts.instructions import AGENT_INSTRUCTION, SESSION_INSTRUCTION
from core.diagnostic_logger import log_user_turn, log_agent_turn, BOLD, GREEN, CYAN, MAGENTA, RED, RESET

# 8 Consolidated High-Speed Tool Routers
from core.unified_tools import (
    get_datetime, screen_awareness, screen_action,
    system_control, media_control, browser_control,
    memory_control, comms_and_reminders
)

from core.ui_bridge import ensure_ui_bridge_running, broadcast_state, broadcast_audio_level, set_wake_callback
from core.wakeword_engine import WakeWordDetector
from core.state_machine import FridayStateMachine
from core.hotkey_manager import HotkeyManager
from core.proactive.observer import ProactiveObserver

# ─── Global State ───────────────────────────────────────────────────────────
friday_state = FridayStateMachine()
hotkey_mgr = HotkeyManager()
wake_detector = WakeWordDetector()
proactive_observer = ProactiveObserver()

# Register UI click-to-wake callback
set_wake_callback(friday_state.unmute)

# Mute keywords that Gemini will transcribe before we suppress audio
MUTE_PHRASES = {"stop", "mute", "go to sleep", "stop listening", "sleep", "shut up"}
UNMUTE_PHRASES = {"start", "wake up", "unmute", "start listening", "i'm back"}

def _on_state_change(new_state: str):
    """Callback: broadcast state changes to Dynamic Island UI."""
    if new_state == "ACTIVE":
        broadcast_state("listening")
        print(f"\n{CYAN}{BOLD}⚡ FRIDAY IS AWAKE & LISTENING!{RESET}\n", flush=True)
    elif new_state == "MUTED":
        broadcast_state("muted")
        print(f"\n{MAGENTA}{BOLD}🔇 FRIDAY IS MUTED — Say 'Hey Friday' or press Ctrl+Shift+Space to wake.{RESET}\n", flush=True)
    elif new_state == "SLEEP":
        broadcast_state("muted")
        print(f"\n{MAGENTA}{BOLD}💤 FRIDAY ENTERED SLEEP MODE — Say 'Hey Friday' or press Ctrl+Shift+Space.{RESET}\n", flush=True)

friday_state.on_state_change(_on_state_change)

def _hotkey_toggle_mute():
    """Global hotkey Ctrl+Shift+Space pressed."""
    if friday_state.is_active:
        friday_state.mute()
    else:
        friday_state.unmute()


class Assistant(Agent):
    def __init__(self) -> None:
        dynamic_memory = memory_engine.get_dynamic_context_summary()
        combined_instructions = f"{AGENT_INSTRUCTION}\n\n# User Profile & Memory:\n{dynamic_memory}"

        # Official Gemini Live API RealtimeModel Configuration for Gemini 3.1:
        model = google.realtime.RealtimeModel(
            model="gemini-3.1-flash-live-preview",
            voice="Aoede",
            temperature=0.6,
            instructions=combined_instructions,
            modalities=[types.Modality.AUDIO],
        )

        super().__init__(
            instructions=combined_instructions,
            llm=model,
            tools=[
                get_datetime,
                screen_awareness,
                screen_action,
                system_control,
                media_control,
                browser_control,
                memory_control,
                comms_and_reminders,
            ],
        )

async def _find_local_audio_track(room: rtc.Room, timeout: float = 3.0):
    deadline = asyncio.get_running_loop().time() + timeout
    while True:
        participant = getattr(room, "local_participant", None)
        if participant is not None:
            tracks = getattr(participant, "tracks", None) or []
            if tracks:
                publication = tracks[0]
                track = getattr(publication, "track", None)
                if track is not None:
                    return track
                if hasattr(publication, "audio_track"):
                    return getattr(publication, "audio_track")
        if asyncio.get_running_loop().time() > deadline:
            return None
        await asyncio.sleep(0.1)


async def audio_level_monitor(room: rtc.Room):
    """Throttled audio monitor with wake-word detection & inactivity auto-sleep."""
    track = await _find_local_audio_track(room)
    if track is None:
        return

    try:
        audio_stream = rtc.AudioStream(track)
        last_broadcast_time = 0.0
        min_interval = 0.033  # ~30 FPS throttle
        audio_buffer = []

        async for audio_frame in audio_stream:
            try:
                now = time.monotonic()
                audio_data = np.frombuffer(audio_frame.data, dtype=np.int16)
                if audio_data.size == 0:
                    continue

                # ─── Inactivity Auto-Sleep Check ───
                if friday_state.is_active and friday_state.check_inactivity(60):
                    friday_state.sleep()

                # ─── MUTED / SLEEP: Run Local Wake Word Engine ───
                if not friday_state.is_active:
                    pcm_16k = audio_data[::3] if len(audio_data) > 0 else audio_data
                    audio_buffer.extend(pcm_16k)
                    if len(audio_buffer) >= 1280:
                        chunk = np.array(audio_buffer[:1280], dtype=np.int16)
                        audio_buffer = audio_buffer[1280:]
                        if wake_detector.process_frame(chunk):
                            friday_state.unmute()
                    continue

                # ─── ACTIVE: Throttled UI Audio Level & Speech Activity ───
                if now - last_broadcast_time < min_interval:
                    continue
                last_broadcast_time = now

                rms = np.sqrt(np.mean(audio_data.astype(np.float64) ** 2))
                normalized_rms = min(max(rms / 5000.0, 0.0), 1.0)
                broadcast_audio_level(normalized_rms)
                if normalized_rms > 0.06:
                    friday_state.update_interaction_time()
                    broadcast_state("listening")
            except Exception:
                continue
    except asyncio.CancelledError:
        raise
    except Exception:
        pass

server = AgentServer()

@server.rtc_session()
async def rtc_session(ctx: agents.JobContext):
    ensure_ui_bridge_running()
    friday_state.unmute()  # Start in ACTIVE state

    # Start global hotkey listener
    hotkey_mgr.start(on_toggle_mute_callback=_hotkey_toggle_mute)

    session = AgentSession()

    # ─── LiveKit Events for Terminal Transcripts & Dynamic Island ───
    current_agent_st = "idle"
    current_user_st = "idle"

    def _sync_ui():
        if not friday_state.is_active:
            return  # Don't update UI while muted/sleeping
        if current_agent_st == "speaking":
            friday_state.update_interaction_time()
            broadcast_state("speaking")
        elif current_agent_st == "thinking":
            friday_state.update_interaction_time()
            broadcast_state("solving")
        elif current_user_st == "speaking":
            friday_state.update_interaction_time()
            broadcast_state("listening")
        else:
            broadcast_state("breathing")

    @session.on("agent_state_changed")
    def on_agent_state(event):
        nonlocal current_agent_st
        current_agent_st = getattr(event, "new_state", "idle")
        _sync_ui()

    @session.on("user_state_changed")
    def on_user_state(event):
        nonlocal current_user_st
        current_user_st = getattr(event, "new_state", "idle")
        _sync_ui()

    @session.on("user_input_transcribed")
    def on_user_input(event):
        friday_state.update_interaction_time()
        text = getattr(event, "transcript", "")
        is_final = getattr(event, "is_final", True)
        if is_final and text and text.strip():
            clean = text.strip().lower()

            # Check for mute commands
            if any(phrase in clean for phrase in MUTE_PHRASES) and friday_state.is_active:
                friday_state.mute()

            log_user_turn(text.strip())
            broadcast_state("solving")

    @session.on("conversation_item_added")
    def on_item_added(event):
        friday_state.update_interaction_time()
        item = getattr(event, "item", None)
        if item:
            role = getattr(item, "role", "")
            content = getattr(item, "content", "")
            if role == "assistant" and content and isinstance(content, str):
                log_agent_turn(content.strip())
                broadcast_state("speaking")
            elif role == "user" and content and isinstance(content, str):
                log_user_turn(content.strip())
                broadcast_state("solving")

    await session.start(
        room=ctx.room,
        agent=Assistant(),
        room_options=room_io.RoomOptions(
            audio_input=room_io.AudioInputOptions(
                noise_cancellation=noise_cancellation.BVC(),
            ),
        ),
    )

    # Start background monitors
    audio_monitor_task = asyncio.create_task(audio_level_monitor(ctx.room))

    # Start proactive observer (system health monitoring)
    async def _proactive_speak(message: str):
        """Callback for proactive observer to make Friday speak."""
        print(f"{MAGENTA}{BOLD}[PROACTIVE] 🧠 {message}{RESET}", flush=True)

    await proactive_observer.start(_proactive_speak)

    await ctx.connect()
    print(f"\n{GREEN}{BOLD}✨ FRIDAY IS ONLINE & READY (LiveKit WebRTC + Gemini Live API Active){RESET}", flush=True)
    print(f"{CYAN}   Hotkeys: Ctrl+Shift+Space = Toggle Mute | Ctrl+Shift+D = Dashboard{RESET}\n", flush=True)
    broadcast_state("breathing")

    await audio_monitor_task

if __name__ == "__main__":
    ensure_ui_bridge_running()
    agents.cli.run_app(server)