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

# Gentle mic boost to avoid clipping/echo feedback
MIC_GAIN_BOOST = 1.4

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
        self._consumer_task = None

    def _enqueue_mic_safe(self, raw_bytes: bytes):
        if self.out_queue.full():
            try:
                self.out_queue.get_nowait()
            except Exception:
                pass
        try:
            self.out_queue.put_nowait(raw_bytes)
        except Exception:
            pass

    def _mic_callback(self, indata, frames, time_info, status):
        if status:
            log.debug(f"Input stream status: {status}")
        if self.running and self.loop and not self.loop.is_closed():
            audio_data = indata.astype(np.float32) * MIC_GAIN_BOOST
            audio_data = np.clip(audio_data, -32768, 32767).astype(np.int16)

            raw_bytes = audio_data.tobytes()
            self.loop.call_soon_threadsafe(self._enqueue_mic_safe, raw_bytes)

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
        self._consumer_task = asyncio.create_task(self._queue_consumer())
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
        if self._consumer_task and not self._consumer_task.done():
            self._consumer_task.cancel()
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
