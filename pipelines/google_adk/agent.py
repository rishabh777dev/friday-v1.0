import sys
import os

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

import asyncio
import logging
import time
import numpy as np
from dotenv import load_dotenv

# Add project root to sys.path
project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

load_dotenv()

from google import genai
from google.genai import types

from core.memory.memory_manager import memory_engine
from prompts.instructions import build_hermes_instruction
from core.live_context import live_context, get_extra_context_blocks
from core.diagnostic_logger import (
    log_user_turn, log_agent_turn, log_tool_start, log_tool_finish,
    get_friendly_tool_name, BOLD, GREEN, CYAN, MAGENTA, RESET
)
from core.ui_bridge import ensure_ui_bridge_running, broadcast_state, broadcast_audio_level, broadcast_transcript, broadcast_command, get_ui_config
from pipelines.google_adk.tools_adapter import ALL_ADK_TOOLS, TOOL_MAP
from pipelines.google_adk.audio_engine import AudioEngine

log = logging.getLogger(__name__)

# Google ADK Live Voice Runner
class GoogleADKAgent:
    def __init__(self, model_name: str = "gemini-3.1-flash-live-preview"):
        self.model_name = model_name
        self.api_key = os.getenv("GOOGLE_API_KEY")
        if not self.api_key:
            raise ValueError("GOOGLE_API_KEY is not set in environment or .env")
        
        self.client = genai.Client(api_key=self.api_key)
        # Disable client-side ping timeouts so connection stays open indefinitely
        if hasattr(self.client, "_api_client") and hasattr(self.client._api_client, "_websocket_ssl_ctx"):
            self.client._api_client._websocket_ssl_ctx["ping_interval"] = None
            self.client._api_client._websocket_ssl_ctx["ping_timeout"] = None

        self.mic_queue = asyncio.Queue(maxsize=64)
        self.speaker_queue = asyncio.Queue(maxsize=128)
        self.audio_engine = AudioEngine(self.mic_queue, self.speaker_queue)
        self.running = False
        ensure_ui_bridge_running()

    def build_config(self) -> types.LiveConnectConfig:
        ui_cfg = get_ui_config()
        dynamic_memory = memory_engine.get_dynamic_context_summary()
        snap = live_context.collect_sync()
        combined_instructions = build_hermes_instruction(
            active_window_summary=snap.get("summary", ""),
            dynamic_memory=dynamic_memory,
            live_context_extra=get_extra_context_blocks(),
            writing_context=ui_cfg.get("writingContext", "concise"),
        )

        return types.LiveConnectConfig(
            response_modalities=["AUDIO"],
            speech_config=types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=str(ui_cfg.get("selectedVoice") or "Aoede"))
                )
            ),
            system_instruction=types.Content(
                parts=[types.Part.from_text(text=combined_instructions)]
            ),
            tools=ALL_ADK_TOOLS,
            temperature=0.6,
            thinking_config=types.ThinkingConfig(thinking_budget=0),
            realtime_input_config=types.RealtimeInputConfig(
                automatic_activity_detection=types.AutomaticActivityDetection(
                    silence_duration_ms=250,
                    prefix_padding_ms=50,
                    end_of_speech_sensitivity=types.EndSensitivity.END_SENSITIVITY_HIGH,
                    start_of_speech_sensitivity=types.StartSensitivity.START_SENSITIVITY_HIGH,
                )
            ),
        )

    async def _send_mic_audio(self, session):
        """Streams live 16kHz PCM microphone audio to Gemini Live API with paced batching."""
        speaking_state_active = False
        buffer = bytearray()
        # 3200 bytes = 100ms at 16kHz 16-bit mono
        target_batch_size = 3200
        try:
            while self.running:
                chunk = await self.mic_queue.get()
                if chunk:
                    buffer.extend(chunk)

                if len(buffer) >= target_batch_size:
                    send_bytes = bytes(buffer[:target_batch_size])
                    del buffer[:target_batch_size]

                    # Calculate mic amplitude (debounce listening/breathing transitions cleanly)
                    try:
                        audio_arr = np.frombuffer(send_bytes, dtype=np.int16)
                        rms = np.sqrt(np.mean(audio_arr.astype(np.float64) ** 2))
                        norm_rms = min(max(rms / 4000.0, 0.0), 1.0)
                        broadcast_audio_level(norm_rms, source="user")
                        if norm_rms > 0.10 and not speaking_state_active:
                            speaking_state_active = True
                            broadcast_state("listening")
                        elif norm_rms < 0.04 and speaking_state_active:
                            speaking_state_active = False
                    except Exception:
                        pass

                    await session.send_realtime_input(
                        audio=types.Blob(data=send_bytes, mime_type="audio/pcm;rate=16000")
                    )
                    await asyncio.sleep(0.01)
        except asyncio.CancelledError:
            pass
        except Exception as e:
            log.warning(f"Mic send error: {e}")

    async def _handle_tool_call(self, session, tool_call):
        """Executes tool calls asynchronously in parallel without blocking voice stream."""
        for call in tool_call.function_calls:
            func_name = call.name
            func_args = call.args or {}
            call_id = call.id
            
            friendly_label = get_friendly_tool_name(func_name, func_args, ())
            broadcast_state("working", tool=friendly_label)
            
            t0 = time.perf_counter()
            log_tool_start(func_name, func_args)
            
            func = TOOL_MAP.get(func_name)
            if func:
                try:
                    result = await func(**func_args)
                    elapsed = (time.perf_counter() - t0) * 1000.0
                    res_low = str(result or "").strip().lower()
                    is_err = res_low.startswith(("unable to ", "failed", "error:", "i had trouble "))
                    log_tool_finish(func_name, elapsed, str(result), error=is_err)
                except Exception as e:
                    elapsed = (time.perf_counter() - t0) * 1000.0
                    result = f"Error executing {func_name}: {e}"
                    log_tool_finish(func_name, elapsed, str(result), error=True)
            else:
                elapsed = (time.perf_counter() - t0) * 1000.0
                result = f"Unknown tool: {func_name}"
                log_tool_finish(func_name, elapsed, result, error=True)

            broadcast_state("speaking")

            # Send tool response back via send_tool_response
            try:
                await session.send_tool_response(
                    function_responses=[
                        types.FunctionResponse(
                            name=func_name,
                            id=call_id,
                            response={"result": str(result)}
                        )
                    ]
                )
            except Exception as e:
                log.warning(f"Error sending tool response: {e}")

    async def _receive_agent_stream(self, session):
        """Receives live 24kHz audio and tool execution requests from Gemini."""
        current_transcript_parts = []
        try:
            async for response in session.receive():
                server_content = getattr(response, "server_content", None)
                if server_content:
                    out_tr = getattr(server_content, "output_transcription", None)
                    if out_tr and getattr(out_tr, "text", None):
                        current_transcript_parts.append(out_tr.text)

                    model_turn = getattr(server_content, "model_turn", None)
                    if model_turn:
                        broadcast_state("speaking")
                        broadcast_command("board_resume")
                        for part in model_turn.parts:
                            # 1. Direct 24kHz PCM Audio chunk from Gemini
                            if hasattr(part, "inline_data") and part.inline_data:
                                audio_bytes = part.inline_data.data
                                if audio_bytes:
                                    await self.audio_engine.play_audio_chunk(audio_bytes)
                                    try:
                                        audio_arr = np.frombuffer(audio_bytes, dtype=np.int16)
                                        rms = np.sqrt(np.mean(audio_arr.astype(np.float64) ** 2))
                                        norm_rms = min(max(rms / 5000.0, 0.0), 1.0)
                                        broadcast_audio_level(norm_rms)
                                    except Exception:
                                        pass
                            
                            # 2. Real-time Spoken Text Transcript
                            if hasattr(part, "text") and part.text:
                                current_transcript_parts.append(part.text)

                    # Check if turn is complete to print clean transcript
                    if getattr(server_content, "turn_complete", False):
                        broadcast_state("breathing")
                        if current_transcript_parts:
                            full_text = "".join(current_transcript_parts).strip()
                            if full_text:
                                log_agent_turn(full_text)
                                broadcast_transcript("assistant", full_text)
                            current_transcript_parts = []

                    # Handle User Interruption (Barge-In)
                    if getattr(server_content, "interrupted", False):
                        self.audio_engine.flush_output()
                        broadcast_command("board_pause")
                        broadcast_state("listening")
                        current_transcript_parts = []

                # Cancel in-flight tools if interrupted
                if getattr(response, "tool_call_cancellation", None):
                    self.audio_engine.flush_output()

                # 3. Dynamic Tool Calling
                tool_call = getattr(response, "tool_call", None)
                if tool_call and hasattr(tool_call, "function_calls"):
                    broadcast_state("solving")
                    asyncio.create_task(self._handle_tool_call(session, tool_call))

        except asyncio.CancelledError:
            pass
        except Exception as e:
            log.warning(f"Agent receive error: {e}")

    async def run(self):
        """Main execution loop for Google ADK / Live Native Voice Agent."""
        self.running = True
        config = self.build_config()
        
        print(f"\n{GREEN}{BOLD}✨ FRIDAY (Google ADK Native Live Pipeline) STARTING...{RESET}\n", flush=True)
        await self.audio_engine.start()

        try:
            async with self.client.aio.live.connect(model=self.model_name, config=config) as session:
                print(f"{GREEN}{BOLD}✨ FRIDAY IS ONLINE (Google ADK Direct Voice Active){RESET}\n", flush=True)
                
                send_task = asyncio.create_task(self._send_mic_audio(session))
                recv_task = asyncio.create_task(self._receive_agent_stream(session))
                
                await asyncio.gather(send_task, recv_task)
        finally:
            self.running = False
            await self.audio_engine.stop()

def start_adk_pipeline():
    agent = GoogleADKAgent()
    asyncio.run(agent.run())

if __name__ == "__main__":
    start_adk_pipeline()
