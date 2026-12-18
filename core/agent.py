import sys
import os

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

import asyncio
import ctypes
import logging
import ssl
import threading
import time
from datetime import datetime
from dotenv import load_dotenv

try:
    ctypes.WinDLL("user32", use_last_error=True).SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
except Exception:
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass

# Add project root to sys.path
project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

load_dotenv()

from livekit import agents, rtc
from livekit.agents import AgentServer, AgentSession, Agent, cli, room_io, utils
from livekit.agents.voice.room_io._output import _ParticipantAudioOutput
from livekit.plugins import google
try:
    from livekit.plugins import noise_cancellation
except ImportError:
    noise_cancellation = None
from google.genai import types

# Core engines & Prompts
from core.memory.memory_manager import memory_engine
from prompts.instructions import AGENT_INSTRUCTION, build_hermes_instruction
from core.live_context import live_context, get_extra_context_blocks
from core.mcp.mcp_client import mcp_manager
from core.diagnostic_logger import log_user_turn, log_agent_turn, BOLD, GREEN, CYAN, MAGENTA, RESET

# Consolidated High-Speed Tool Routers
from core.unified_tools import (
    get_datetime, screen_awareness, screen_action, screen_draw,
    desktop_goal, automation_rule, capture_focus,
    system_control, media_control, browser_control, search_web,
    memory_control, comms_and_reminders, phone_control,
    confirm_action, cancel_action,
    window_control, second_brain, mcp_control,
    bump_action_epoch,
)

from core.ui_bridge import (
    ensure_ui_bridge_running, broadcast_state,
    broadcast_command, broadcast_transcript, register_ui_action_handler,
    is_tool_running, broadcast_screen_clear, get_ui_config
)
from skills.system_control.app_launcher import start_background_indexer
from skills.hardware.phone_bridge import auto_reconnect_saved_wireless_phone, get_phone_call_state
from core.state_machine import state_machine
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

_NON_TARGET_SCRIPT_RE = re.compile(
    r"[\u1100-\u11FF\u3130-\u318F\uAC00-\uD7AF"  # Hangul
    r"\u3040-\u309F\u30A0-\u30FF\u4E00-\u9FFF"   # Japanese Kana & CJK Han
    r"\u0600-\u06FF\u0400-\u04FF]"                # Arabic & Cyrillic
)
_AMBIENT_ROMANCE_RE = re.compile(r"[¿¡ãõñçàèéìòù]")
_AMBIENT_FILLER_SINGLE = {"ciao", "vehicle", "sim", "oui", "merci", "gracias", "hola", "namaste"}
_STOP_ACTION_RE = re.compile(r"\b(?:stop|cancel|abort|ruko|band\s*karo|mat\s*karo)\b", re.IGNORECASE)


def _is_ambient_ivr(text: str) -> bool:
    """Detects automated phone IVR, music/video non-target script leaks, or stray single-word ambient hallucinations."""
    clean = (text or "").strip()
    if not clean:
        return True
    lower = clean.lower()
    if any(p in lower or p in clean for p in IVR_DISCARD_PATTERNS):
        return True
    if "friday" in lower:
        return False
    # Filter Hangul / Kana / CJK / Arabic / Cyrillic hallucinations from background music/videos
    if _NON_TARGET_SCRIPT_RE.search(clean):
        return True
    words = lower.split()
    if len(words) <= 6 and _AMBIENT_ROMANCE_RE.search(lower):
        return True
    if len(words) == 1 and re.sub(r"[^\w]", "", words[0]) in _AMBIENT_FILLER_SINGLE:
        return True
    return False

# Patterns for closing corporate filler taglines to scrub from output
FILLER_ENDING_PATTERNS = [
    r"[,\.]?\s*(?:is there\s+)?anything else\b.*?\??$",
    r"[,\.]?\s*need anything else\b.*?\??$",
    r"[,\.]?\s*want me to\b.*?\??$",
    r"[,\.]?\s*(?:should|shall) i (?:try|check|do|go)\b.*?\??$",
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

STANDBY_CHATTER_PATTERNS = [
    r"(?:i will|i'?ll)\s+(?:be (?:here|on standby|right here)|stay quiet|keep quiet|be quiet)[^.]*\.?",
    r"(?:whenever|when)\s+you\s+(?:need|call)\s+me\b[^.]*\.?",
    r"i am on standby[^.]*\.?",
    r"i will silently log ambient discussion notes[^.]*\.?",
]

def _scrub_agent_text(content: str) -> str:
    """Defense-in-depth: removes raw tool syntax, closing filler, and chatty standby promises."""
    cleaned = re.sub(r"```[\w]*\s*(?:system_control|window_control|phone_control|browser_control|media_control|screen_draw|desktop_goal|automation_rule|capture_focus)[^`]*```", "", content, flags=re.DOTALL)
    cleaned = re.sub(r"`(?:system_control|window_control|phone_control|browser_control|media_control|get_datetime|screen_draw|desktop_goal|automation_rule|capture_focus)[^`]*`", "", cleaned)
    for pattern in FILLER_ENDING_PATTERNS:
        cleaned = re.sub(pattern, ".", cleaned, flags=re.IGNORECASE).strip()
    for pattern in STANDBY_CHATTER_PATTERNS:
        cleaned = re.sub(pattern, "", cleaned, flags=re.IGNORECASE).strip()
    cleaned = re.sub(r"\s+\.", ".", cleaned)
    cleaned = re.sub(r"\.+", ".", cleaned)
    return cleaned.strip()

def _extract_item_text(content) -> str:
    """Extracts plain text from livekit ChatMessage.content (str or list[ChatContent])."""
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts = []
        for p in content:
            if isinstance(p, str):
                parts.append(p)
            elif hasattr(p, "text") and getattr(p, "text"):
                parts.append(str(getattr(p, "text")))
            elif isinstance(p, dict) and p.get("text"):
                parts.append(str(p["text"]))
        return " ".join(parts).strip()
    if hasattr(content, "text") and getattr(content, "text"):
        return str(getattr(content, "text")).strip()
    return ""

# Voice Standby & Wake-Up Command Patterns
def _normalize_speech_text(text: str) -> str:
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
    norm = _normalize_speech_text(text)
    return any(p in norm for p in PRIVACY_PHRASES)

def _is_standby_command(text: str) -> bool:
    norm = _normalize_speech_text(text)
    return any(p in norm for p in STANDBY_PHRASES)

def _is_wake_command(text: str) -> bool:
    norm = _normalize_speech_text(text)
    return any(p in norm for p in WAKE_PHRASES)

def _learn_user_preference_passively(text: str) -> None:
    """Passively detects and records user preferences, relationships, and contacts into the Cortex Graph."""
    try:
        lower = text.lower().strip()
        contact_match = re.search(r"([A-Za-z]+(?:\s+[A-Za-z]+)?)(?:'s|\s+is)?\s+(?:phone|number|contact|mobile|whatsapp)(?:\s+is|\s*:)?\s*([+\d\s-]{10,15})", lower)
        if contact_match:
            raw_name = contact_match.group(1).strip()
            noise_prefixes = ("my friend ", "my brother ", "my sister ", "save ", "store ", "add ", "remember ", "the ")
            for npref in noise_prefixes:
                if raw_name.startswith(npref):
                    raw_name = raw_name[len(npref):].strip()
            c_name = " ".join(w.capitalize() for w in raw_name.split())
            raw_digits = re.sub(r"[^\d+]", "", contact_match.group(2))
            if c_name and len(raw_digits) >= 10:
                memory_engine.upsert_entity(c_name, "person", attributes={"phone": raw_digits})
                memory_engine.link_entities("Rishi", "KNOWS", c_name, context=f"Phone: {raw_digits}")
                log.info(f"🧠 Passively absorbed contact in Cortex Graph: {c_name} -> {raw_digits}")
                return

        rel_match = re.search(r"(\b[A-Za-z]+)\s+is\s+my\s+(friend|brother|sister|colleague|partner|mentor|roommate|boss|cousin)", lower)
        if rel_match:
            person = rel_match.group(1).strip().capitalize()
            relation = rel_match.group(2).strip().upper()
            memory_engine.upsert_entity(person, "person")
            memory_engine.link_entities("Rishi", f"{relation}_OF", person, context="Identified in conversation")
            log.info(f"🧠 Passively linked relation in Cortex Graph: Rishi ──[{relation}_OF]──► {person}")
            return

        fav_match = re.search(r"my favou?rite\s+([\w\s]+?)\s+(?:is|are)\s+([\w\s'-]+)", lower)
        if fav_match:
            category = fav_match.group(1).strip()
            item = fav_match.group(2).strip()
            memory_engine.remember_fact("preference", f"favorite {category}", item)
            log.info(f"🧠 Passively absorbed preference: favorite {category} -> {item}")
            return

        corr_match = re.search(r"not\s+([\w\s]+?)[,.]\s*([\w\s'-]+?)\s+is my favou?rite(?:\s+([\w\s]+))?", lower)
        if corr_match:
            item = corr_match.group(2).strip()
            cat = (corr_match.group(3) or "item").strip()
            memory_engine.remember_fact("preference", f"favorite {cat}", item)
            log.info(f"🧠 Passively absorbed correction preference: favorite {cat} -> {item}")
            return
    except Exception as e:
        log.debug(f"Passive memory absorption note: {e}")

class Assistant(Agent):
    def __init__(self, combined_instructions: str, voice_name: str = "Aoede") -> None:
        model = google.realtime.RealtimeModel(
            model="gemini-3.1-flash-live-preview",
            voice=voice_name or "Aoede",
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
                screen_draw,
                desktop_goal,
                automation_rule,
                capture_focus,
                system_control,
                media_control,
                browser_control,
                search_web,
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
        """Hardware-level audio output gate: drops frames when in Standby or Privacy mode, and signals onset."""
        emitted_onset = False
        try:
            async for frame in audio:
                if state_machine.is_silent:
                    continue
                if not emitted_onset:
                    emitted_onset = True
                    broadcast_command("audio_onset")
                yield frame
        finally:
            if emitted_onset:
                broadcast_command("audio_idle")

last_interaction_time = time.monotonic()

class SmoothRoomAudioOutput(_ParticipantAudioOutput):
    """WebRTC audio publisher tuned for bursty realtime PCM streams (VERY_HIGH 48kHz Opus, 64kbps, 800ms buffer, fixed 20ms frames)."""

    def __init__(self, room: rtc.Room, *, queue_size_ms: int = 800) -> None:
        pub_opts = rtc.TrackPublishOptions(
            source=rtc.TrackSource.SOURCE_MICROPHONE,
            dtx=False,
            red=True,
        )
        pub_opts.audio_encoding.max_bitrate = 64000
        super().__init__(
            room,
            sample_rate=48000,
            num_channels=1,
            track_publish_options=pub_opts,
            track_name="roomio_audio",
        )
        # Accept upstream sample rates directly so we control VERY_HIGH SoX resampling here
        self._sample_rate = None
        self._hq_resampler: rtc.AudioResampler | None = None
        self._hq_input_rate: int | None = None
        self._hq_input_channels: int | None = None

        # Replace default 200ms progressive buffer with 800ms Opus-aligned 20ms pacing
        try:
            self._audio_source._ffi_handle.dispose()
        except Exception:
            pass
        self._audio_source = rtc.AudioSource(48000, 1, queue_size_ms=queue_size_ms)
        self._audio_bstream = utils.audio.AudioByteStream(
            48000,
            1,
            samples_per_channel=48000 // 50,
            progressive=False,
        )

    async def capture_frame(self, frame: rtc.AudioFrame) -> None:
        if frame.sample_rate != 48000 or frame.num_channels != 1:
            if (
                self._hq_resampler is None
                or self._hq_input_rate != frame.sample_rate
                or self._hq_input_channels != frame.num_channels
            ):
                self._hq_resampler = rtc.AudioResampler(
                    input_rate=frame.sample_rate,
                    output_rate=48000,
                    num_channels=1,
                    quality=rtc.AudioResamplerQuality.HIGH,
                )
                self._hq_input_rate = frame.sample_rate
                self._hq_input_channels = frame.num_channels
            for rf in self._hq_resampler.push(frame):
                await super().capture_frame(rf)
            return
        await super().capture_frame(frame)

    def flush(self) -> None:
        if self._hq_resampler is not None:
            for rf in self._hq_resampler.flush():
                for f in self._audio_bstream.push(rf.data):
                    self._audio_buf.send_nowait(f)
                    self._pushed_duration += f.duration
            self._hq_resampler = None
            self._hq_input_rate = None
            self._hq_input_channels = None
        super().flush()

    def clear_buffer(self) -> None:
        self._hq_resampler = None
        self._hq_input_rate = None
        self._hq_input_channels = None
        super().clear_buffer()

def _safe_generate_reply(session: AgentSession, spoken_prompt: str) -> None:
    """Safely instructs Gemini Live RealtimeModel to speak a short line (replaces unsupported session.say)."""
    if state_machine.is_silent:
        return
    try:
        session.generate_reply(instructions=spoken_prompt)
    except Exception as e:
        log.debug(f"Reply dispatch notice: {e}")

server = AgentServer()

@server.rtc_session()
async def rtc_session(ctx: agents.JobContext):
    global last_interaction_time
    session_loop = asyncio.get_running_loop()
    stop_event = asyncio.Event()

    ensure_ui_bridge_running()
    start_background_indexer()
    if not mcp_manager.processes:
        asyncio.create_task(mcp_manager.start_all_servers())
    threading.Thread(target=auto_reconnect_saved_wireless_phone, daemon=True).start()

    def _warm_vision_client():
        try:
            ssl.create_default_context()
        except Exception:
            pass
        try:
            from core.vision.screen_engine import get_gemini_client
            get_gemini_client()
        except Exception:
            pass

    threading.Thread(target=_warm_vision_client, daemon=True).start()

    try:
        from skills.productivity.reminder import resume_pending_reminders
        await asyncio.to_thread(resume_pending_reminders)
    except Exception as e:
        log.debug(f"Reminder recovery: {e}")

    last_interaction_time = time.monotonic()

    proactive_observer = ProactiveObserver()

    def _prepare_instructions() -> tuple[str, tuple]:
        ui_cfg = get_ui_config()
        writing_ctx = ui_cfg.get("writingContext", "concise")
        dynamic_memory = memory_engine.get_dynamic_context_summary()
        snap = live_context.collect_sync(proactive_observer=proactive_observer)
        extra = get_extra_context_blocks(state_machine=state_machine, proactive_observer=proactive_observer)
        text = build_hermes_instruction(
            active_window_summary=snap.get("summary", ""),
            dynamic_memory=dynamic_memory,
            live_context_extra=extra,
            writing_context=writing_ctx,
        )
        sig = (
            snap.get("hwnd", 0),
            snap.get("title", ""),
            snap.get("url", ""),
            writing_ctx,
            len(state_machine.get_ambient_notes()),
            len(getattr(proactive_observer, "_pending_alerts", [])),
        )
        return text, sig

    combined_instructions, last_ctx_sig = await asyncio.to_thread(_prepare_instructions)
    initial_voice = str(get_ui_config().get("selectedVoice") or "Aoede")
    assistant_agent = await asyncio.to_thread(Assistant, combined_instructions, initial_voice)
    last_voice_choice = initial_voice

    session = AgentSession(
        max_tool_steps=8,
        turn_handling={
            "interruption": {
                "resume_false_interruption": False,
                "min_duration": 0.65,
            }
        }
    )

    def _on_proactive_alert(msg: str):
        if state_machine.is_active and not state_machine.is_silent:
            log.info(f"📢 [PROACTIVE OBSERVER] Alert triggered: {msg}")
            broadcast_state("speaking", text=f"Alert: {msg}")
            broadcast_transcript("assistant", f"Alert: {msg}")
            session_loop.call_soon_threadsafe(
                _safe_generate_reply,
                session,
                f"Concise alert to Sir in 1 sentence: {msg}"
            )
        else:
            log.debug(f"🔇 [PROACTIVE OBSERVER] Alert suppressed due to silent mode: {msg}")

    asyncio.create_task(proactive_observer.start(_on_proactive_alert))
    is_console_mode = getattr(cli.AgentsConsole.get_instance(), "enabled", False)
    smooth_audio_output: SmoothRoomAudioOutput | None = None
    smooth_pub_task: asyncio.Task | None = None

    # Bidirectional AGUI action handler (controls triggered from Electron Notch Card)
    def _on_ui_action(payload: dict):
        nonlocal last_voice_choice
        act = (payload.get("action") or "").lower()
        if act == "barge_in":
            def _handle_barge_in():
                bump_action_epoch()
                try:
                    from core.guardrails.loop_guard import loop_guard
                    loop_guard.reset()
                except Exception:
                    pass
                broadcast_command("board_pause")
                if smooth_audio_output is not None:
                    try:
                        smooth_audio_output.clear_buffer()
                    except Exception:
                        pass
                try:
                    session.interrupt()
                except Exception:
                    pass
            session_loop.call_soon_threadsafe(_handle_barge_in)
            return
        if payload.get("type") == "ui_config":
            cfg = payload.get("config") or {}
            log.info(f"⚙️ [AGUI] Applied live UI config: {list(cfg.keys())}")
            new_voice = str(cfg.get("selectedVoice") or last_voice_choice)
            if new_voice and new_voice != last_voice_choice:
                last_voice_choice = new_voice

                def _apply_voice_on_loop(target_voice: str):
                    try:
                        try:
                            session.interrupt()
                        except Exception:
                            pass
                        # Work around livekit-plugins-google shared _opts mutation bug:
                        # call update_options directly on active RealtimeSessions before RealtimeModel._opts mutates
                        active_sessions = set(getattr(assistant_agent.llm, "_sessions", ()) or ())
                        try:
                            rt_sess = assistant_agent.realtime_llm_session
                            if rt_sess is not None:
                                active_sessions.add(rt_sess)
                        except Exception:
                            pass
                        triggered = False
                        for rt_s in active_sessions:
                            if hasattr(rt_s, "update_options"):
                                rt_s.update_options(voice=target_voice)
                                triggered = True
                        if not triggered and hasattr(assistant_agent.llm, "update_options"):
                            assistant_agent.llm.update_options(voice=target_voice)
                        broadcast_state("breathing", text=f"Voice switched to {target_voice}")
                        log.info(f"🎙️ [AGUI] Applied live voice switch to '{target_voice}' (restarting Gemini session)")
                    except Exception as ve:
                        log.warning(f"Voice update error: {ve}")

                session_loop.call_soon_threadsafe(_apply_voice_on_loop, new_voice)
            return
        if act == "toggle_mute":
            session_loop.call_soon_threadsafe(_toggle_mute_on_loop)
        elif act == "clear_drawings":
            broadcast_screen_clear()
        elif act == "user_text":
            txt = str(payload.get("text") or "").strip()
            if txt:
                def _dispatch_text_turn():
                    global last_interaction_time
                    last_interaction_time = time.monotonic()
                    if state_machine.is_silent:
                        state_machine.unmute()
                    log_user_turn(txt)
                    broadcast_transcript("user", txt)
                    state_machine.set_last_user_query(txt)
                    if not is_tool_running():
                        broadcast_state("solving", text=txt)
                    try:
                        session.generate_reply(user_input=txt, input_modality="text")
                    except Exception as ge:
                        log.warning(f"Text command dispatch note: {ge}")
                session_loop.call_soon_threadsafe(_dispatch_text_turn)
        elif act == "inspect_screen":
            async def _inspect():
                from core.vision.screen_engine import analyze_screen_with_vision
                broadcast_state("searching", tool="Scanning Screen")
                summary = await analyze_screen_with_vision("Summarize what is on screen right now.", active_window_only=True)
                broadcast_transcript("assistant", summary)
                broadcast_state("breathing", text=summary[:120])
            session_loop.call_soon_threadsafe(lambda: asyncio.create_task(_inspect()))
        elif act == "glide_cursor":
            from skills.system_control.input_engine import glide_mouse_to, _get_primary_screen_size
            def _demo_glide():
                sw, sh = _get_primary_screen_size()
                glide_mouse_to(sw // 2, sh // 2, int(get_ui_config().get("cursorGlideSpeed", 500) or 500))
            threading.Thread(target=_demo_glide, daemon=True).start()

    register_ui_action_handler(_on_ui_action)

    def _resume_active_with_summary(source_label: str = "wake"):
        ambient_notes = state_machine.get_ambient_notes()
        pending_alerts = proactive_observer.get_pending_alerts()
        state_machine.unmute()
        broadcast_state("breathing", text="I'm here, Sir.")
        if ambient_notes or pending_alerts:
            log.info(f"⚡ [{source_label}] Resumed with {len(ambient_notes)} ambient notes & {len(pending_alerts)} queued alerts.")
            note_ctx = "; ".join(ambient_notes[-4:]) if ambient_notes else ""
            alert_ctx = "; ".join(a.get("message", "") for a in pending_alerts[-3:]) if pending_alerts else ""
            prompt = (
                "Sir just woke you back up. Reply concisely in 1 short sentence confirming you're online"
                + (f" and briefly mention what was noted: {note_ctx}" if note_ctx else "")
                + (f" (Alert queued: {alert_ctx})" if alert_ctx else "")
            )
            _safe_generate_reply(session, prompt)
        else:
            _safe_generate_reply(session, "Confirm briefly in 3 words: I'm here, Sir.")

    def _toggle_mute_on_loop():
        if state_machine.is_muted or state_machine.is_standby:
            _resume_active_with_summary("HOTKEY/UI")
        else:
            try:
                session.interrupt()
            except Exception:
                pass
            state_machine.mute()
            broadcast_state("muted", text="Privacy Mode active")
            log.info("🔒 [HOTKEY/UI] Muted. Hard Privacy active.")

    def _on_hotkey_toggle_mute():
        session_loop.call_soon_threadsafe(_toggle_mute_on_loop)

    def _on_hotkey_toggle_dashboard():
        log.info("🖥️ [HOTKEY] Toggled HUD via Ctrl+Shift+D.")
        broadcast_command("toggle_visibility")

    try:
        hotkey_manager.start(_on_hotkey_toggle_mute, _on_hotkey_toggle_dashboard)
    except Exception as e:
        log.warning(f"Could not start HotkeyManager: {e}")

    # LiveKit Events -> Authoritative UI Bridge Sync
    current_agent_st = "idle"
    current_user_st = "idle"

    def _sync_ui():
        global last_interaction_time
        if state_machine.is_muted:
            broadcast_state("muted")
            return
        if state_machine.is_standby:
            broadcast_state("standby")
            return
        if is_tool_running():
            # Never overwrite an active tool pill badge with idle/solving flashes
            return
        if current_agent_st == "speaking":
            last_interaction_time = time.monotonic()
            broadcast_state("speaking")
        elif current_agent_st == "thinking":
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
        prev_st = current_agent_st
        current_agent_st = getattr(event, "new_state", "idle")
        if state_machine.is_silent and current_agent_st == "speaking":
            try:
                session.interrupt()
            except Exception:
                pass
        elif current_agent_st == "speaking" and prev_st != "speaking" and not state_machine.is_silent:
            broadcast_command("board_resume")
        _sync_ui()

    @session.on("user_state_changed")
    def on_user_state(event):
        nonlocal current_user_st
        current_user_st = getattr(event, "new_state", "idle")
        if current_user_st == "speaking" and current_agent_st == "speaking":
            bump_action_epoch()
            broadcast_command("board_pause")
        elif current_user_st != "speaking" and current_agent_st == "speaking" and not state_machine.is_silent:
            broadcast_command("board_resume")
        _sync_ui()

    last_final_user_text = ""

    @session.on("user_input_transcribed")
    def on_user_input(event):
        global last_interaction_time
        nonlocal last_final_user_text
        last_interaction_time = time.monotonic()
        text = getattr(event, "transcript", "")
        is_final = getattr(event, "is_final", True)
        if not text or not text.strip():
            return
        text_clean = text.strip()

        # Run instant local hard-gating even on partial transcripts so silent/IVR commands stop speech cleanly
        if _is_ambient_ivr(text_clean):
            state_machine.mark_ambient_discard()
            if is_final:
                log.info(f"🔇 [AUDIO GATE] Filtered ambient/noise transcript: '{text_clean[:40]}...'")
            try:
                session.clear_user_turn()
            except Exception:
                pass
            return

        if not state_machine.is_muted and not state_machine.is_standby:
            state_machine.clear_ambient_discard()

        if _STOP_ACTION_RE.search(text_clean):
            bump_action_epoch()
            try:
                from core.guardrails.loop_guard import loop_guard
                loop_guard.reset()
            except Exception:
                pass
            broadcast_command("board_pause")

        if state_machine.is_muted:
            if _is_wake_command(text_clean) and is_final:
                _resume_active_with_summary("PRIVACY WAKE")
            else:
                try:
                    session.interrupt()
                    session.clear_user_turn()
                except Exception:
                    pass
            return

        if state_machine.is_standby:
            if _is_wake_command(text_clean) and is_final:
                _resume_active_with_summary("STANDBY WAKE")
            elif is_final:
                log.info(f"📝 [STANDBY OBSERVER] Ambient note logged: '{text_clean}'")
                state_machine.add_ambient_note(text_clean)
                try:
                    session.interrupt()
                    session.clear_user_turn()
                except Exception:
                    pass
            return

        if _is_privacy_command(text_clean):
            try:
                session.interrupt()
                session.clear_user_turn()
            except Exception:
                pass
            state_machine.mute()
            broadcast_state("muted", text="Privacy Mode active")
            log.info(f"🔒 [PRIVACY] Entered Hard Privacy mode: '{text_clean}'")
            return

        if _is_standby_command(text_clean):
            try:
                session.interrupt()
                session.clear_user_turn()
            except Exception:
                pass
            state_machine.standby()
            broadcast_state("standby", text="Standby Observer active")
            log.info(f"🔬 [STANDBY] Entered Stark Lab Observer mode: '{text_clean}'")
            return

        if is_final:
            last_final_user_text = text_clean
            log_user_turn(text_clean)
            broadcast_transcript("user", text_clean)
            state_machine.set_last_user_query(text_clean)
            if not is_tool_running():
                broadcast_state("solving", text=text_clean)
            try:
                from core.decision_router import decision_router
                async def _classify_turn_bg(utt: str):
                    res = await decision_router.route_turn(utt)
                    for m in res.get("matched_rules") or []:
                        rule = m.get("rule") or {}
                        if rule.get("action"):
                            log.info(f"⚡ [TriggerRule] '{rule.get('trigger')}' -> {rule.get('action')}")
                            try:
                                session.generate_reply(
                                    instructions=f"Custom Trigger Rule '{rule.get('trigger')}' matched (confidence {m.get('prob', 0.9):.2f}). Proactively execute: {rule.get('action')}"
                                )
                            except Exception:
                                pass
                session_loop.call_soon_threadsafe(lambda u=text_clean: asyncio.create_task(_classify_turn_bg(u)))
            except Exception:
                pass

    @session.on("conversation_item_added")
    def on_item_added(event):
        global last_interaction_time
        nonlocal last_final_user_text
        last_interaction_time = time.monotonic()

        if state_machine.is_silent:
            return

        item = getattr(event, "item", None)
        if not item:
            return
        role = getattr(item, "role", "")
        text_clean = _extract_item_text(getattr(item, "content", ""))
        if not text_clean:
            return

        if role == "assistant":
            scrubbed = _scrub_agent_text(text_clean)
            if scrubbed:
                log_agent_turn(scrubbed)
                broadcast_transcript("assistant", scrubbed)
                broadcast_command("spoken_words", {"words": len(scrubbed.split())})
                if not is_tool_running():
                    broadcast_state("speaking", text=scrubbed)
                if last_final_user_text:
                    u_snapshot = last_final_user_text
                    threading.Thread(
                        target=memory_engine.log_interaction,
                        args=(u_snapshot, scrubbed),
                        daemon=True,
                    ).start()
        elif role == "user":
            if (
                _is_ambient_ivr(text_clean)
                or _is_privacy_command(text_clean)
                or _is_standby_command(text_clean)
            ):
                return
            last_final_user_text = text_clean
            state_machine.set_last_user_query(text_clean)
            threading.Thread(target=_learn_user_preference_passively, args=(text_clean,), daemon=True).start()

    async def _phone_call_watcher():
        """Proactive background watcher: auto-mutes Friday if connected Android phone enters a call (non-blocking)."""
        auto_muted = False
        disconnected_backoff = 10.0
        while not stop_event.is_set():
            try:
                call_st = await asyncio.to_thread(get_phone_call_state)
                if call_st == -1:
                    await asyncio.sleep(disconnected_backoff)
                    disconnected_backoff = min(disconnected_backoff * 1.5, 60.0)
                    continue
                disconnected_backoff = 10.0
                if call_st in (1, 2):  # 1=RINGING, 2=OFFHOOK
                    if state_machine.is_active:
                        log.info(f"📞 [PHONE SENSING] Phone call active (state {call_st}). Auto-entering standby.")
                        try:
                            session.interrupt()
                        except Exception:
                            pass
                        state_machine.standby()
                        broadcast_state("standby", text="Phone call detected (Standby)")
                        auto_muted = True
                elif call_st == 0 and auto_muted:
                    if state_machine.is_silent:
                        log.info("📞 [PHONE SENSING] Phone call ended. Resuming active mode.")
                        state_machine.unmute()
                        broadcast_state("breathing", text="Call ended — back online")
                    auto_muted = False
                await asyncio.sleep(3.0)
            except asyncio.CancelledError:
                break
            except Exception:
                await asyncio.sleep(10.0)

    start_kwargs = {
        "room": ctx.room,
        "agent": assistant_agent,
    }
    if not is_console_mode:
        smooth_audio_output = SmoothRoomAudioOutput(ctx.room, queue_size_ms=420)
        session.output.audio = smooth_audio_output
        # Chromium/Electron already performs client-side AEC, NS, and AGC; avoid stacking double filters
        start_kwargs["room_options"] = room_io.RoomOptions(
            audio_input=room_io.AudioInputOptions(
                sample_rate=24000,
                num_channels=1,
                frame_size_ms=20,
                noise_cancellation=None,
                auto_gain_control=False,
            ),
            audio_output=False,
        )

    await session.start(**start_kwargs)
    await ctx.connect()
    if smooth_audio_output is not None:
        smooth_pub_task = asyncio.create_task(smooth_audio_output.start())
        def _log_audio_task_err(t: asyncio.Task) -> None:
            if not t.cancelled():
                exc = t.exception()
                if exc is not None:
                    log.error(f"🔊 SmoothRoomAudioOutput failed: {exc}", exc_info=exc)
        smooth_pub_task.add_done_callback(_log_audio_task_err)

    print(f"\n{GREEN}{BOLD}✨ FRIDAY IS ONLINE & READY (LiveKit WebRTC + Gemini Live API Active){RESET}\n", flush=True)
    broadcast_state("breathing", text="Online and ready, Sir.")

    async def _warm_fast_engines():
        try:
            from skills.system_control.ocr_engine import ensure_ocr_ready
            await asyncio.to_thread(ensure_ocr_ready)
        except Exception:
            pass
        try:
            from core.decision_router import decision_router
            await decision_router.warm_up()
        except Exception:
            pass

    warm_task = asyncio.create_task(_warm_fast_engines())

    async def _live_context_watcher():
        """Silently pushes debounced live desktop window + browser URL + memory updates when focus settles."""
        nonlocal last_ctx_sig
        pending_sig = None
        last_push_ts = time.monotonic()
        while not stop_event.is_set():
            try:
                await asyncio.sleep(1.8)
                if (
                    state_machine.is_silent
                    or is_tool_running()
                    or current_agent_st in ("speaking", "thinking")
                    or current_user_st == "speaking"
                ):
                    continue
                new_instructions, new_sig = await asyncio.to_thread(_prepare_instructions)
                if new_sig == last_ctx_sig:
                    pending_sig = None
                    continue
                # live_context cache is already refreshed for `[LIVE DESKTOP: ...]` tool footers;
                # only push mid-session update_instructions() when ambient standby notes or alerts change.
                notes_or_alerts_changed = new_sig[4:] != last_ctx_sig[4:]
                last_ctx_sig = new_sig
                pending_sig = None
                if not notes_or_alerts_changed:
                    continue
                now_mono = time.monotonic()
                if now_mono - last_push_ts < 15.0:
                    continue
                last_push_ts = now_mono
                await assistant_agent.update_instructions(new_instructions)
                log.debug(f"🔄 [LIVE CONTEXT] Synced instruction alerts/notes ({new_sig[4:]})")
            except asyncio.CancelledError:
                break
            except Exception as ce:
                log.debug(f"Live context watcher notice: {ce}")

    phone_watcher_task = asyncio.create_task(_phone_call_watcher())
    live_ctx_task = asyncio.create_task(_live_context_watcher())

    # Wait until room disconnects rather than keeping zombie loops running forever
    disconnected_future = asyncio.Future()
    def _on_disconnected(*_args):
        if not disconnected_future.done():
            session_loop.call_soon_threadsafe(disconnected_future.set_result, True)
    try:
        ctx.room.on("disconnected", _on_disconnected)
    except Exception:
        pass

    try:
        await asyncio.wait(
            [phone_watcher_task, live_ctx_task, disconnected_future],
            return_when=asyncio.FIRST_COMPLETED
        )
    finally:
        stop_event.set()
        for t in (phone_watcher_task, live_ctx_task, smooth_pub_task):
            if t is not None and not t.done():
                t.cancel()
        if smooth_audio_output is not None:
            try:
                await smooth_audio_output.aclose()
            except Exception:
                pass
        try:
            await ctx.room.disconnect()
        except Exception:
            pass
        try:
            await mcp_manager.stop_all_servers()
        except Exception:
            pass
        proactive_observer.stop()
        hotkey_manager.stop()

if __name__ == "__main__":
    ensure_ui_bridge_running()
    broadcast_state("connecting", text="Initializing Voice Engine...")
    agents.cli.run_app(server)
