import asyncio
import logging
import threading
import sounddevice as sd
import numpy as np

log = logging.getLogger(__name__)

INPUT_SAMPLE_RATE = 16000
INPUT_CHANNELS = 1
INPUT_BLOCK_SIZE = 1024

OUTPUT_SAMPLE_RATE = 24000
OUTPUT_CHANNELS = 1
OUTPUT_BLOCK_SIZE = 1024

# Mic gain multiplier to ensure quiet laptop mics are clearly heard by Gemini
MIC_GAIN_BOOST = 2.5

class AudioEngine:
    def __init__(self, out_queue: asyncio.Queue, in_queue: asyncio.Queue):
        self.out_queue = out_queue
        self.in_queue = in_queue
        self.running = False
        self.loop = None
        self._input_stream = None
        self._output_stream = None

        self._speaker_buffer = bytearray()
        self._buffer_lock = threading.Lock()

    def _mic_callback(self, indata, frames, time_info, status):
        if status:
            log.debug(f"Input stream status: {status}")
        if self.running and self.loop and not self.loop.is_closed():
            # Apply gain boost & clip to 16-bit range so whisper/quiet speech is clear
            audio_data = indata.astype(np.float32) * MIC_GAIN_BOOST
            audio_data = np.clip(audio_data, -32768, 32767).astype(np.int16)
            
            raw_bytes = audio_data.tobytes()
            self.loop.call_soon_threadsafe(self.out_queue.put_nowait, raw_bytes)

    def _speaker_callback(self, outdata, frames, time_info, status):
        if status:
            log.debug(f"Output stream status: {status}")
        outdata.fill(0)

        bytes_needed = frames * 2

        with self._buffer_lock:
            if len(self._speaker_buffer) > 0:
                if len(self._speaker_buffer) >= bytes_needed:
                    chunk = bytes(self._speaker_buffer[:bytes_needed])
                    del self._speaker_buffer[:bytes_needed]
                else:
                    chunk = bytes(self._speaker_buffer)
                    self._speaker_buffer.clear()

                audio_array = np.frombuffer(chunk, dtype=np.int16)
                outdata[:len(audio_array), 0] = audio_array

    async def _queue_consumer(self):
        while self.running:
            try:
                audio_bytes = await self.in_queue.get()
                if audio_bytes:
                    with self._buffer_lock:
                        self._speaker_buffer.extend(audio_bytes)
            except asyncio.CancelledError:
                break
            except Exception as e:
                log.warning(f"Error buffering audio: {e}")

    async def start(self):
        self.loop = asyncio.get_running_loop()
        self.running = True

        self._input_stream = sd.InputStream(
            samplerate=INPUT_SAMPLE_RATE,
            channels=INPUT_CHANNELS,
            dtype='int16',
            blocksize=INPUT_BLOCK_SIZE,
            callback=self._mic_callback
        )

        self._output_stream = sd.OutputStream(
            samplerate=OUTPUT_SAMPLE_RATE,
            channels=OUTPUT_CHANNELS,
            dtype='int16',
            blocksize=OUTPUT_BLOCK_SIZE,
            callback=self._speaker_callback
        )

        self._input_stream.start()
        self._output_stream.start()
        asyncio.create_task(self._queue_consumer())
        log.info("🔊 Audio Engine started with Automatic Gain Boost (16kHz In / 24kHz Out)")

    async def play_audio_chunk(self, audio_bytes: bytes):
        await self.in_queue.put(audio_bytes)

    def flush_output(self):
        with self._buffer_lock:
            self._speaker_buffer.clear()
        while not self.in_queue.empty():
            try:
                self.in_queue.get_nowait()
            except Exception:
                break

    async def stop(self):
        self.running = False
        self.flush_output()
        if self._input_stream:
            try:
                self._input_stream.stop()
                self._input_stream.close()
            except Exception:
                pass
        if self._output_stream:
            try:
                self._output_stream.stop()
                self._output_stream.close()
            except Exception:
                pass
        log.info("Audio Engine stopped.")
