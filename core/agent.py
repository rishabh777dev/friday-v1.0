import sys
import os

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

import asyncio
import logging
import threading
import time
from datetime import datetime
import numpy as np
import websockets
from dotenv import load_dotenv

# Add project root to sys.path
project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

load_dotenv()

from livekit import agents, rtc
from livekit.agents import AgentServer, AgentSession, Agent, room_io
from livekit.plugins import google
try:
    from livekit.plugins import noise_cancellation
except ImportError:
    noise_cancellation = None
from google.genai import types

# Core engines & Prompts
from core.memory.memory_manager import memory_engine
from core.reflexion.reflexion_engine import reflexion_engine
from prompts.instructions import AGENT_INSTRUCTION, SESSION_INSTRUCTION, build_hermes_instruction
from skills.system_control.window_manager import get_window_summary_text
from core.mcp.mcp_client import mcp_manager
from core.diagnostic_logger import log_user_turn, log_agent_turn, BOLD, GREEN, CYAN, MAGENTA, RESET

# 12 Consolidated High-Speed Tool Routers
from core.unified_tools import (
    get_datetime, screen_awareness, screen_action,
    system_control, media_control, browser_control,
    memory_control, comms_and_reminders, phone_control,
    confirm_action, cancel_action,
    window_control, second_brain, mcp_control
)

from core.ui_bridge import ensure_ui_bridge_running, broadcast_state, broadcast_audio_level
from skills.system_control.app_launcher import start_background_indexer
from skills.hardware.phone_bridge import auto_reconnect_saved_wireless_phone, get_phone_call_state
from core.state_machine import state_machine
from core.system_one_reflex import system_one_reflex
from core.proactive.observer import ProactiveObserver
from core.hotkey_manager import hotkey_manager
import re

log = logging.getLogger(__name__)

# Automated phone IVR and ambient recording patterns to filter out
IVR_DISCARD_PATTERNS = [
    "आप जिस व्यक्ति",
    "उत्तर नहीं दे रहे",
    "कॉल पर है",
    "the person you are calling",
    "is currently busy",
    "dialed number is currently",
    "switched off",
    "out of coverage",
    "call waiting",
]

def _is_ambient_ivr(text: str) -> bool:
    """Detects whether user audio transcript is an automated phone IVR or background recording."""
    lower = text.lower()
    return any(p in lower or p in text for p in IVR_DISCARD_PATTERNS)

# Patterns for closing corporate filler taglines to scrub from output
FILLER_ENDING_PATTERNS = [
    r"[,\.]?\s*(?:is there\s+)?anything else\b.*?\??$",
    r"[,\.]?\s*what would you like\b.*?\??$",
    r"[,\.]?\s*how can i (?:assist|help)\b.*?\??$",
    r"[,\.]?\s*is there anything you need\b.*?\??$",
    r"[,\.]?\s*let me know if\b.*?\??$",
    r"[,\.]?\s*what'?s next\b.*?\??$",
    r"[,\.]?\s*what is next\b.*?\??$",
    r"[,\.]?\s*did that\b.*?\??$",
    r"[,\.]?\s*what are we working on\b.*?\??$",
    r"[,\.]?\s*what should we\b.*?\??$",
]

# Patterns for chatty standby promises to scrub from output
STANDBY_CHATTER_PATTERNS = [
    r"(?:i will|i'?ll)\s+(?:be (?:here|on standby|right here)|stay quiet|keep quiet|be quiet)[^.]*\.?",
    r"(?:whenever|when)\s+you\s+(?:need|call)\s+me\b[^.]*\.?",
    r"i am on standby[^.]*\.?",
    r"i will silently log ambient discussion notes[^.]*\.?",
]

def _scrub_agent_text(content: str) -> str:
    """Defense-in-depth: removes raw tool syntax, closing customer-service filler, and chatty standby promises."""
    # 1. Strip raw markdown tool calls
    cleaned = re.sub(r"```[\w]*\s*(?:system_control|window_control|phone_control|browser_control|media_control)[^`]*```", "", content, flags=re.DOTALL)
    cleaned = re.sub(r"`(?:system_control|window_control|phone_control|browser_control|media_control|get_datetime)[^`]*`", "", cleaned)
    # 2. Strip closing filler questions
    for pattern in FILLER_ENDING_PATTERNS:
        cleaned = re.sub(pattern, ".", cleaned, flags=re.IGNORECASE).strip()
    # 3. Strip chatty standby promises
    for pattern in STANDBY_CHATTER_PATTERNS:
        cleaned = re.sub(pattern, "", cleaned, flags=re.IGNORECASE).strip()
    # 4. Clean up residual double spaces or duplicated punctuation
    cleaned = re.sub(r"\s+\.", ".", cleaned)
    cleaned = re.sub(r"\.+", ".", cleaned)
    return cleaned.strip()

# Voice Standby & Wake-Up Command Patterns
def _normalize_speech_text(text: str) -> str:
    """Normalizes speech recognition text by stripping punctuation and normalizing apostrophes."""
    t = text.lower().replace("'", "").replace("’", "")
    t = re.sub(r"[^\w\s]", " ", t)
    return " ".join(t.split())

PRIVACY_PHRASES = [
    "shut up", "privacy mode", "go deaf", "hard privacy",
    "chup", "chup raho", "chup ho jao", "shant raho", "bilkul chup"
]

STANDBY_PHRASES = [
    "stand by", "standby", "observe", "observer mode", "lab mode",
    "take notes", "be quiet", "stop listening", "go to sleep",
    "mute yourself", "mute now"
]

WAKE_PHRASES = [
    "wake up", "hey friday", "ok friday", "okay friday", "friday wake up",
    "im back", "i am back", "resume", "friday resume", "start listening",
    "listen friday", "friday listen", "listen", "sun", "suno", "friday suno",
    "bol", "bolo", "friday bolo"
]

def _is_privacy_command(text: str) -> bool:
    """Checks if the user explicitly ordered Friday to enter hard privacy mode (shut up / chup)."""
    norm = _normalize_speech_text(text)
    return any(p in norm for p in PRIVACY_PHRASES)

def _is_standby_command(text: str) -> bool:
    """Checks if the user explicitly ordered Friday to enter standby / observer mode."""
    norm = _normalize_speech_text(text)
    return any(p in norm for p in STANDBY_PHRASES)

def _is_wake_command(text: str) -> bool:
    """Checks if the user explicitly ordered Friday to wake up / resume."""
    norm = _normalize_speech_text(text)
    return any(p in norm for p in WAKE_PHRASES)

def _learn_user_preference_passively(text: str) -> None:
    """Passively detects and records user preferences, relationships, and contacts into the Cortex Graph."""
    try:
        lower = text.lower().strip()
        # 1. Contact phone number pattern: "[name]'s number/phone is [digits]" or "phone for [name] is [digits]"
        contact_match = re.search(r"(\b[A-Za-z]+(?:\s+[A-Za-z]+)?\b)(?:'s|\s+is)?\s+(?:phone|number|contact|mobile|whatsapp)(?:\s+is|\s*:)?\s*([+\d\s-]{10,15})", lower)
        if contact_match:
            c_name = contact_match.group(1).strip().capitalize()
            raw_digits = re.sub(r"[^\d+]", "", contact_match.group(2))
            if len(raw_digits) >= 10:
                memory_engine.upsert_entity(c_name, "person", attributes={"phone": raw_digits})
                memory_engine.link_entities("Rishi", "KNOWS", c_name, context=f"Phone: {raw_digits}")
                log.info(f"🧠 Passively absorbed contact in Cortex Graph: {c_name} -> {raw_digits}")
                return

        # 2. Relationship pattern: "[name] is my [friend/brother/sister/colleague/partner/mentor]"
        rel_match = re.search(r"(\b[A-Za-z]+)\s+is\s+my\s+(friend|brother|sister|colleague|partner|mentor|roommate|boss|cousin)", lower)
        if rel_match:
            person = rel_match.group(1).strip().capitalize()
            relation = rel_match.group(2).strip().upper()
            memory_engine.upsert_entity(person, "person")
            memory_engine.link_entities("Rishi", f"{relation}_OF", person, context="Identified in conversation")
            log.info(f"🧠 Passively linked relation in Cortex Graph: Rishi ──[{relation}_OF]──► {person}")
            return

        # 3. Direct favorite pattern: "my favourite/favorite <category> is <item>"
        fav_match = re.search(r"my favou?rite\s+([\w\s]+?)\s+(?:is|are)\s+([\w\s'-]+)", lower)
        if fav_match:
            category = fav_match.group(1).strip()
            item = fav_match.group(2).strip()
            memory_engine.remember_fact("preference", f"favorite {category}", item)
            log.info(f"🧠 Passively absorbed preference: favorite {category} -> {item}")
            return

        # 4. Direct correction pattern: "not X, Y is my favourite/favorite" or "not X, Y"
        corr_match = re.search(r"not\s+([\w\s]+?)[,.]\s*([\w\s'-]+?)\s+is my favou?rite", lower)
        if corr_match:
            item = corr_match.group(2).strip()
            memory_engine.remember_fact("preference", "favorite", item)
            log.info(f"🧠 Passively absorbed correction preference -> {item}")
            return
    except Exception as e:
        log.debug(f"Passive memory absorption note: {e}")

class Assistant(Agent):
    def __init__(self) -> None:
        dynamic_memory = memory_engine.get_dynamic_context_summary()
        win_summary = get_window_summary_text()
        combined_instructions = build_hermes_instruction(
            active_window_summary=win_summary,
            dynamic_memory=dynamic_memory
        )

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
                phone_control,
                confirm_action,
                cancel_action,
                window_control,
                second_brain,
                mcp_control,
            ],
        )

    async def realtime_audio_output_node(self, audio, model_settings):
        """Hardware-level audio output gate: physically drops all frames from Gemini when in Standby or Privacy mode."""
        async for frame in audio:
            if state_machine.is_silent:
                continue
            yield frame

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

# Audio Activity & UI State Monitor
last_interaction_time = time.monotonic()

async def audio_level_monitor(room: rtc.Room):
    """Throttled audio monitor for real-time waveform & speech state visualization."""
    global last_interaction_time
    track = await _find_local_audio_track(room)
    if track is None:
        return

    try:
        audio_stream = rtc.AudioStream(track)
        last_broadcast_time = 0.0
        min_interval = 0.033  # ~30 FPS throttle

        async for audio_frame in audio_stream:
            try:
                now = time.monotonic()
                audio_data = np.frombuffer(audio_frame.data, dtype=np.int16)
                if audio_data.size == 0:
                    continue

                # Throttled UI Audio Level & Speech Activity Monitor
                if now - last_broadcast_time < min_interval:
                    continue
                last_broadcast_time = now

                rms = np.sqrt(np.mean(audio_data.astype(np.float64) ** 2))
                normalized_rms = min(max(rms / 5000.0, 0.0), 1.0)
                broadcast_audio_level(normalized_rms)
                if normalized_rms > 0.06:
                    last_interaction_time = now
            except Exception:
                continue
    except asyncio.CancelledError:
        raise
    except Exception:
        pass

server = AgentServer()

@server.rtc_session()
async def rtc_session(ctx: agents.JobContext):
    global last_interaction_time
    ensure_ui_bridge_running()
    start_background_indexer()
    asyncio.create_task(mcp_manager.start_all_servers())
    threading.Thread(target=auto_reconnect_saved_wireless_phone, daemon=True).start()
    last_interaction_time = time.monotonic()

    session = AgentSession()

    # Proactive Health & Hardware Observer (CPU, RAM, Battery, Context-Aware Alerts)
    proactive_observer = ProactiveObserver()
    def _on_proactive_alert(msg: str):
        if state_machine.is_active and not state_machine.is_silent:
            log.info(f"📢 [PROACTIVE OBSERVER] Alert triggered: {msg}")
            try:
                session.say(f"Sir, {msg}")
                broadcast_state("speaking")
            except Exception as e:
                log.warning(f"Could not announce proactive alert: {e}")
        else:
            log.debug(f"🔇 [PROACTIVE OBSERVER] Alert suppressed due to silent mode: {msg}")

    asyncio.create_task(proactive_observer.start(_on_proactive_alert))

    # Global System Hotkeys (Ctrl+Shift+Space for Privacy Mute, Ctrl+Shift+D for HUD toggle)
    def _on_hotkey_toggle_mute():
        if state_machine.is_muted:
            state_machine.unmute()
            log.info("⚡ [HOTKEY] Unmuted via Ctrl+Shift+Space. Resuming active mode.")
            broadcast_state("breathing")
            try:
                session.say("I'm back online, Sir.")
            except Exception:
                pass
        else:
            try:
                session.interrupt()
            except Exception:
                pass
            state_machine.mute()
            broadcast_state("muted")
            log.info("🔒 [HOTKEY] Muted via Ctrl+Shift+Space. Hard Privacy active.")

    def _on_hotkey_toggle_dashboard():
        from core.ui_bridge import broadcast_command
        log.info("🖥️ [HOTKEY] Toggled HUD via Ctrl+Shift+D.")
        broadcast_command("toggle_visibility")

    try:
        hotkey_manager.start(_on_hotkey_toggle_mute, _on_hotkey_toggle_dashboard)
    except Exception as e:
        log.warning(f"Could not start HotkeyManager: {e}")

    # Attach LiveKit Events for Real-Time Terminal Transcripts & Dynamic Island
    current_agent_st = "idle"
    current_user_st = "idle"

    def _sync_ui():
        global last_interaction_time
        # 1. Speaking takes absolute priority so user gets visual feedback when Friday acknowledges
        if current_agent_st == "speaking":
            last_interaction_time = time.monotonic()
            broadcast_state("speaking")
            return
        if state_machine.is_muted:
            broadcast_state("muted")
            return
        if state_machine.is_standby:
            broadcast_state("standby")
            return
        if current_agent_st == "thinking":
            last_interaction_time = time.monotonic()
            broadcast_state("solving")
        elif current_user_st == "speaking":
            last_interaction_time = time.monotonic()
            broadcast_state("listening")
        else:
            broadcast_state("breathing")

    @session.on("agent_state_changed")
    def on_agent_state(event):
        nonlocal current_agent_st
        current_agent_st = getattr(event, "new_state", "idle")
        if state_machine.is_silent and current_agent_st == "speaking":
            # Safety Interceptor: If model attempts rogue speech while in silent mode, force interrupt immediately
            try:
                session.interrupt()
            except Exception:
                pass
        _sync_ui()

    @session.on("user_state_changed")
    def on_user_state(event):
        nonlocal current_user_st
        current_user_st = getattr(event, "new_state", "idle")
        _sync_ui()

    @session.on("user_input_transcribed")
    def on_user_input(event):
        global last_interaction_time
        last_interaction_time = time.monotonic()
        text = getattr(event, "transcript", "")
        is_final = getattr(event, "is_final", True)
        if is_final and text and text.strip():
            text_clean = text.strip()

            # 1. Ambient IVR filter (automated phone messages like 'आप जिस व्यक्ति')
            if _is_ambient_ivr(text_clean):
                log.info(f"🔇 [AUDIO GATE] Filtered ambient phone IVR announcement: '{text_clean[:40]}...'")
                try:
                    session.clear_user_turn()
                except Exception:
                    pass
                return

            # 2. Check if currently in Hard Privacy (MUTED) mode
            if state_machine.is_muted:
                if _is_wake_command(text_clean):
                    state_machine.unmute()
                    log.info(f"⚡ [PRIVACY] Wake command detected: '{text_clean}'. Resuming active mode.")
                    broadcast_state("breathing")
                    session.say("I'm here, Sir.")
                    return
                else:
                    # User is talking on a confidential phone call or speaking to someone in the room
                    log.debug(f"🔇 [PRIVACY] Dropped background speech during privacy mode: '{text_clean[:40]}...'")
                    try:
                        session.interrupt()
                    except Exception:
                        pass
                    try:
                        session.clear_user_turn()
                    except Exception:
                        pass
                    return

            # 3. Check if currently in Stark Lab Observer (STANDBY) mode
            if state_machine.is_standby:
                if _is_wake_command(text_clean):
                    ambient_count = len(state_machine.get_ambient_notes())
                    state_machine.unmute()
                    log.info(f"⚡ [STANDBY] Wake command detected: '{text_clean}'. Resuming active mode with {ambient_count} ambient notes.")
                    broadcast_state("breathing")
                    session.say("I'm here, Sir.")
                    return
                else:
                    # User is conversing in the room; silently log note to daily vault, ZERO speech output
                    log.info(f"📝 [STANDBY OBSERVER] Ambient note logged: '{text_clean}'")
                    state_machine.add_ambient_note(text_clean)
                    try:
                        session.interrupt()
                    except Exception:
                        pass
                    try:
                        session.clear_user_turn()
                    except Exception:
                        pass
                    return

            # 4. Check for Hard Privacy ("shut up", "privacy mode", "go deaf", "chup")
            if _is_privacy_command(text_clean):
                try:
                    session.interrupt()
                except Exception:
                    pass
                state_machine.mute()
                broadcast_state("muted")
                log.info(f"🔒 [PRIVACY] Entered Hard Privacy mode: '{text_clean}' - ZERO spoken reply")
                try:
                    session.clear_user_turn()
                except Exception:
                    pass
                return

            # 5. Check for Stark Lab Observer / Standby ("stand by", "observe", "take notes")
            if _is_standby_command(text_clean):
                try:
                    session.interrupt()
                except Exception:
                    pass
                state_machine.standby()
                broadcast_state("standby")
                log.info(f"🔬 [STANDBY] Entered Stark Lab Observer mode: '{text_clean}' - Silent transition (zero speech)")
                try:
                    session.clear_user_turn()
                except Exception:
                    pass
                return

            log_user_turn(text_clean)
            state_machine.set_last_user_query(text_clean)
            broadcast_state("solving")

            # Concurrent Millisecond Reflex Dispatch (JEV System 1)
            async def _run_reflex_fast_path(turn_text: str):
                try:
                    reflex = await system_one_reflex.evaluate_turn(turn_text)
                    if reflex:
                        executed, ack = await system_one_reflex.dispatch_fast_path(reflex, turn_text)
                        if executed and ack:
                            log.info(f"⚡ [FAST-PATH EXECUTED] {ack}")
                            try:
                                session.interrupt()
                            except Exception:
                                pass
                            session.say(ack)
                except Exception as e:
                    log.debug(f"Reflex fast-path note: {e}")

            asyncio.create_task(_run_reflex_fast_path(text_clean))

    @session.on("conversation_item_added")
    def on_item_added(event):
        global last_interaction_time
        last_interaction_time = time.monotonic()
        
        # In standby or muted mode, drop all conversation events to protect private calls
        if state_machine.is_silent:
            return

        item = getattr(event, "item", None)
        if item:
            role = getattr(item, "role", "")
            content = getattr(item, "content", "")
            if role == "assistant" and content and isinstance(content, str):
                scrubbed = _scrub_agent_text(content.strip())
                if scrubbed:
                    log_agent_turn(scrubbed)
                broadcast_state("speaking")
            elif role == "user" and content and isinstance(content, str):
                text_clean = content.strip()
                if (
                    _is_ambient_ivr(text_clean)
                    or _is_privacy_command(text_clean)
                    or _is_standby_command(text_clean)
                ):
                    return
                log_user_turn(text_clean)
                state_machine.set_last_user_query(text_clean)
                broadcast_state("solving")
                _learn_user_preference_passively(text_clean)

    async def _phone_call_watcher():
        """Proactive background watcher: auto-mutes Friday if connected Android phone receives or enters a call."""
        auto_muted = False
        while True:
            try:
                call_st = get_phone_call_state()
                if call_st == -1:
                    await asyncio.sleep(5.0)
                    continue
                if call_st in (1, 2):  # 1=RINGING, 2=OFFHOOK (active call)
                    if state_machine.is_active:
                        log.info(f"📞 [PHONE SENSING] Phone call active (state {call_st}). Auto-entering standby.")
                        try:
                            session.interrupt()
                        except Exception:
                            pass
                        state_machine.standby()
                        broadcast_state("standby")
                        auto_muted = True
                elif call_st == 0 and auto_muted:
                    if state_machine.is_silent:
                        log.info("📞 [PHONE SENSING] Phone call ended. Resuming active mode.")
                        state_machine.unmute()
                        broadcast_state("breathing")
                    auto_muted = False
                await asyncio.sleep(2.0)
            except Exception:
                await asyncio.sleep(5.0)

    start_kwargs = {
        "room": ctx.room,
        "agent": Assistant(),
    }
    if noise_cancellation is not None:
        try:
            start_kwargs["room_options"] = room_io.RoomOptions(
                audio_input=room_io.AudioInputOptions(
                    noise_cancellation=noise_cancellation.BVC(),
                ),
            )
        except Exception as e:
            log.debug(f"Noise cancellation initialization skipped: {e}")

    await session.start(**start_kwargs)

    audio_monitor_task = asyncio.create_task(audio_level_monitor(ctx.room))
    phone_watcher_task = asyncio.create_task(_phone_call_watcher())
    await ctx.connect()
    print(f"\n{GREEN}{BOLD}✨ FRIDAY IS ONLINE & READY (LiveKit WebRTC + Gemini Live API Active){RESET}\n", flush=True)
    broadcast_state("breathing")

    try:
        await asyncio.gather(audio_monitor_task, phone_watcher_task)
    finally:
        proactive_observer.stop()
        hotkey_manager.stop()

if __name__ == "__main__":
    ensure_ui_bridge_running()
    agents.cli.run_app(server)