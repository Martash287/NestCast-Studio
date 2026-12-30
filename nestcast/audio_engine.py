"""Real-time Windows WASAPI Loopback & Input audio capture + Per-Speaker DSP + 10ms Opus / WAV / MP3 engine.

Key engineering features:
- Zero kernel drivers required: native Windows WASAPI Loopback via PyAudioWPatch.
- Ultra-low-latency 10 ms pacing (480 samples @ 48 kHz) matching Cast Streaming Opus frames.
- Continuous silence-keepalive pacing thread so Google Nest speakers never drop on pause.
- Automatic channel downmixing & resampling to 48 kHz stereo + Windows loopback level compensation.
- Per-speaker DSP pipelines (2.1 Left / Right / Subwoofer Linkwitz-Riley crossover, 3-band EQ,
  fine delay alignment) with dedicated 10 ms libopus encoders (Cast UDP) and per-client WAV/MP3 streams.
"""

from __future__ import annotations

import asyncio
import collections
import logging
import struct
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable

import av
import lameenc
import numpy as np
import pyaudiowpatch as pyaudio

from .dsp import SpeakerDspConfig, SpeakerDspProcessor
from .pa_manager import get_pa, pa_call, refresh_pa_if_idle, register_active_stream, unregister_active_stream

logger = logging.getLogger("nestcast.audio")

TARGET_SAMPLE_RATE = 48000
TARGET_CHANNELS = 2
BLOCK_DURATION_SEC = 0.01  # 10 ms chunks (native Cast Streaming Opus frame duration)
BLOCK_FRAMES = int(TARGET_SAMPLE_RATE * BLOCK_DURATION_SEC)  # 480 frames
NUM_SPECTRUM_BANDS = 24


def build_streaming_wav_header(sample_rate: int = TARGET_SAMPLE_RATE, channels: int = TARGET_CHANNELS) -> bytes:
    """Create a 44-byte RIFF/WAVE header with max signed-32-bit length for endless live streaming."""
    bits_per_sample = 16
    byte_rate = sample_rate * channels * (bits_per_sample // 8)
    block_align = channels * (bits_per_sample // 8)
    riff_size = 0x7FFFFFFF
    data_size = 0x7FFFFFDB
    return struct.pack(
        "<4sI4s4sIHHIIHH4sI",
        b"RIFF",
        riff_size,
        b"WAVE",
        b"fmt ",
        16,
        1,
        channels,
        sample_rate,
        byte_rate,
        block_align,
        bits_per_sample,
        b"data",
        data_size,
    )


@dataclass
class StreamClient:
    client_id: str
    fmt: str  # "wav" | "mp3"
    loop: asyncio.AbstractEventLoop
    queue: asyncio.Queue[bytes]
    speaker_id: str = ""
    remote_ip: str = ""
    dsp: SpeakerDspProcessor | None = None
    mp3_encoder: lameenc.Encoder | None = None
    connected_at: float = field(default_factory=time.time)
    bytes_sent: int = 0
    dropped_chunks: int = 0


@dataclass
class SpeakerOpusSink:
    sink_id: str
    on_frame: Callable[[bytes], None]
    stats_fn: Callable[[], dict[str, Any]]
    dsp: SpeakerDspProcessor
    encoder: Any
    pts: int = 0


@dataclass
class LocalPcmSink:
    sink_id: str
    on_pcm: Callable[[np.ndarray], None]
    stats_fn: Callable[[], dict[str, Any]]
    dsp: SpeakerDspProcessor


def _split_front_and_rear(samples: np.ndarray, channels: int) -> tuple[np.ndarray, np.ndarray | None]:
    """Extract (front_stereo (N,2), optional rear_stereo (N,2)) from float32 (N, channels)."""
    if channels == 2:
        return samples, None
    if channels == 1:
        return np.repeat(samples, 2, axis=1), None
    fl = samples[:, 0].copy()
    fr = samples[:, 1].copy()
    if channels >= 3:
        center = samples[:, 2] * 0.7071
        fl += center
        fr += center
    if channels >= 6:
        # Preserve true discrete Surround/Rear Left & Right (channels 4 & 5 in Windows 5.1/7.1)
        rl = samples[:, 4].copy()
        rr = samples[:, 5].copy()
        if channels >= 8:
            rl = np.clip(rl + samples[:, 6] * 0.7, -1.0, 1.0)
            rr = np.clip(rr + samples[:, 7] * 0.7, -1.0, 1.0)
        return np.clip(np.column_stack((fl, fr)), -1.0, 1.0), np.clip(np.column_stack((rl, rr)), -1.0, 1.0)
    return np.clip(np.column_stack((fl, fr)), -1.0, 1.0), None


def _resample_stereo(stereo: np.ndarray, src_rate: int, dst_rate: int) -> np.ndarray:
    """Fast linear resampler for stereo float32 arrays (N, 2)."""
    if src_rate == dst_rate or len(stereo) == 0:
        return stereo
    src_len = stereo.shape[0]
    dst_len = max(1, int(round(src_len * dst_rate / src_rate)))
    x_old = np.linspace(0.0, 1.0, src_len, endpoint=False, dtype=np.float32)
    x_new = np.linspace(0.0, 1.0, dst_len, endpoint=False, dtype=np.float32)
    left = np.interp(x_new, x_old, stereo[:, 0]).astype(np.float32)
    right = np.interp(x_new, x_old, stereo[:, 1]).astype(np.float32)
    return np.column_stack((left, right))


class AudioEngine:
    """Captures Windows audio via WASAPI Loopback or Capture device and encodes per-speaker streams."""

    def __init__(self, on_log: Callable[[str, str], None] | None = None) -> None:
        self._on_log = on_log
        self._lock = threading.RLock()
        self._running = False
        self._pa: pyaudio.PyAudio | None = None
        self._stream: Any = None
        self._pacer_thread: threading.Thread | None = None

        # Active capture metadata
        self._device_info: dict[str, Any] | None = None
        self._capturing_is_loopback = True
        self._src_rate = TARGET_SAMPLE_RATE
        self._src_channels = TARGET_CHANNELS
        self._is_float_input = False

        # Audio settings
        self._stream_format = "cast_udp"
        self._opus_bitrate = 128000
        self._mp3_bitrate = 320
        self._gain = 1.0
        self._loopback_comp_gain = 1.0
        self._preroll_ms = 80

        # Tight PCM ring from WASAPI callback -> 10 ms pacer thread (front, optional discrete rear)
        self._pcm_queue: collections.deque[tuple[np.ndarray, np.ndarray | None]] = collections.deque(maxlen=24)
        self._pcm_lock = threading.Lock()
        self._residual_front = np.zeros((0, 2), dtype=np.float32)
        self._residual_rear: np.ndarray | None = None

        # Per-speaker test-tone / calibration sweep injection state
        self._test_lock = threading.Lock()
        self._test_speaker_id: str | None = None
        self._test_samples: np.ndarray | None = None  # mono float32 48 kHz
        self._test_pos: int = 0
        self._test_mute_others: bool = True
        self._test_bypass_dsp: bool = True
        self._test_started_monotonic: float = 0.0
        self._test_done_event = threading.Event()
        self._test_done_event.set()

        # Streaming HTTP clients, per-speaker UDP Opus sinks, local/Bluetooth PCM sinks & pre-roll buffers
        self._clients: dict[str, StreamClient] = {}
        self._opus_sinks: dict[str, SpeakerOpusSink] = {}
        self._local_sinks: dict[str, LocalPcmSink] = {}
        self._wav_preroll: collections.deque[bytes] = collections.deque(maxlen=50)
        self._mp3_preroll: collections.deque[bytes] = collections.deque(maxlen=50)
        self._shared_mp3_encoder: lameenc.Encoder | None = None
        self._shared_opus_encoder: Any = None
        self._shared_opus_pts: int = 0

        # Telemetry & live visualizer state
        self._started_at: float = 0.0
        self._total_bytes_encoded: int = 0
        self._bytes_window: collections.deque[tuple[float, int]] = collections.deque(maxlen=150)
        self._is_silence = True
        self._level_left = 0.0
        self._level_right = 0.0
        self._peak_left = 0.0
        self._peak_right = 0.0
        self._spectrum: list[float] = [0.0] * NUM_SPECTRUM_BANDS
        self._fft_buffer = np.zeros(2048, dtype=np.float32)
        self._fft_window = np.hanning(2048).astype(np.float32)
        self._band_edges = self._compute_band_edges(2048, TARGET_SAMPLE_RATE, NUM_SPECTRUM_BANDS)
        self._vis_tick = 0
        self._visualizer_enabled: bool = True

    def set_visualizer_enabled(self, enabled: bool) -> None:
        """Enable/disable heavy 2048-pt FFT spectrum computation when UI is hidden/unfocused."""
        self._visualizer_enabled = bool(enabled)

    @staticmethod
    def _compute_band_edges(fft_size: int, sample_rate: int, num_bands: int) -> list[tuple[int, int]]:
        freqs = np.fft.rfftfreq(fft_size, 1.0 / sample_rate)
        edges_hz = np.geomspace(40.0, 16000.0, num_bands + 1)
        bands: list[tuple[int, int]] = []
        for i in range(num_bands):
            lo = int(np.searchsorted(freqs, edges_hz[i]))
            hi = int(np.searchsorted(freqs, edges_hz[i + 1]))
            if hi <= lo:
                hi = min(len(freqs), lo + 1)
            bands.append((lo, hi))
        return bands

    def _log(self, msg: str, level: str = "info") -> None:
        logger.info(msg)
        if self._on_log:
            try:
                self._on_log(msg, level)
            except Exception:
                pass

    def list_audio_devices(self, refresh: bool = False) -> list[dict[str, Any]]:
        """List all Windows WASAPI loopback (system audio) devices and input devices."""
        def _enumerate() -> list[dict[str, Any]]:
            devices: list[dict[str, Any]] = []
            pa = refresh_pa_if_idle() if refresh else get_pa()
            try:
                wasapi_info = pa.get_host_api_info_by_type(pyaudio.paWASAPI)
                wasapi_idx = wasapi_info["index"]
                default_out_idx = wasapi_info.get("defaultOutputDevice", -1)
                default_out_name = ""
                if default_out_idx >= 0:
                    try:
                        default_out_name = pa.get_device_info_by_index(default_out_idx)["name"]
                    except Exception:
                        pass
            except Exception:
                wasapi_idx = -1
                default_out_name = ""

            default_loopback_idx = None
            try:
                default_lb = pa.get_default_wasapi_loopback()
                default_loopback_idx = default_lb["index"]
            except Exception:
                pass

            seen_indices: set[int] = set()
            if wasapi_idx >= 0:
                for lb in pa.get_loopback_device_info_generator():
                    idx = lb["index"]
                    seen_indices.add(idx)
                    name = lb["name"]
                    is_default = (idx == default_loopback_idx) or (
                        bool(default_out_name) and default_out_name in name
                    )
                    clean_name = name.replace(" [Loopback]", "").strip()
                    devices.append({
                        "id": idx,
                        "name": clean_name,
                        "raw_name": name,
                        "kind": "loopback",
                        "is_default": is_default,
                        "channels": int(lb.get("maxInputChannels", 2)),
                        "sample_rate": int(lb.get("defaultSampleRate", 48000)),
                    })

            for i in range(pa.get_device_count()):
                if i in seen_indices:
                    continue
                try:
                    info = pa.get_device_info_by_index(i)
                except Exception:
                    continue
                if wasapi_idx >= 0 and info.get("hostApi") != wasapi_idx:
                    continue
                if info.get("maxInputChannels", 0) <= 0:
                    continue
                if info.get("isLoopbackDevice", False):
                    continue
                devices.append({
                    "id": i,
                    "name": info["name"],
                    "raw_name": info["name"],
                    "kind": "input",
                    "is_default": False,
                    "channels": int(info.get("maxInputChannels", 2)),
                    "sample_rate": int(info.get("defaultSampleRate", 48000)),
                })

            devices.sort(key=lambda d: (0 if d["kind"] == "loopback" else 1, 0 if d["is_default"] else 1, d["name"].lower()))
            return devices

        return pa_call(_enumerate)

    def set_gain_percent(self, percent: int) -> None:
        clamped = max(0, min(200, int(percent)))
        self._gain = clamped / 100.0

    def set_loopback_compensation(self, factor: float) -> None:
        self._loopback_comp_gain = max(1.0, min(20.0, float(factor)))

    @property
    def is_capturing_loopback(self) -> bool:
        return self._capturing_is_loopback

    def configure(
        self,
        stream_format: str = "cast_udp",
        mp3_bitrate: int = 320,
        preroll_ms: int = 80,
        gain_percent: int = 100,
        opus_bitrate: int = 128000,
    ) -> None:
        with self._lock:
            self._stream_format = stream_format if stream_format in ("cast_udp", "wav", "mp3") else "cast_udp"
            self._mp3_bitrate = int(mp3_bitrate) if int(mp3_bitrate) in (128, 192, 256, 320) else 320
            self._opus_bitrate = int(opus_bitrate) if int(opus_bitrate) in (96000, 128000, 192000, 256000) else 128000
            self._preroll_ms = max(0, min(400, int(preroll_ms)))
            self.set_gain_percent(gain_percent)

    def _create_mp3_encoder(self) -> lameenc.Encoder:
        enc = lameenc.Encoder()
        enc.set_bit_rate(self._mp3_bitrate)
        enc.set_in_sample_rate(TARGET_SAMPLE_RATE)
        enc.set_channels(TARGET_CHANNELS)
        enc.set_quality(2)
        return enc

    def _create_opus_encoder(self) -> Any:
        codec = av.CodecContext.create("libopus", "w")
        codec.sample_rate = TARGET_SAMPLE_RATE
        codec.layout = "stereo"
        codec.format = "s16"
        codec.bit_rate = self._opus_bitrate
        codec.options = {"application": "lowdelay", "frame_duration": "10"}
        codec.open()
        return codec

    def register_opus_sink(
        self,
        sink_id: str,
        on_frame: Callable[[bytes], None],
        stats_fn: Callable[[], dict[str, Any]],
        dsp_config: SpeakerDspConfig | None = None,
    ) -> None:
        dsp = SpeakerDspProcessor(dsp_config or SpeakerDspConfig())
        enc = self._create_opus_encoder()
        with self._lock:
            self._opus_sinks[sink_id] = SpeakerOpusSink(
                sink_id=sink_id,
                on_frame=on_frame,
                stats_fn=stats_fn,
                dsp=dsp,
                encoder=enc,
                pts=0,
            )

    def register_local_sink(
        self,
        sink_id: str,
        on_pcm: Callable[[np.ndarray], None],
        stats_fn: Callable[[], dict[str, Any]],
        dsp_config: SpeakerDspConfig | None = None,
    ) -> None:
        dsp = SpeakerDspProcessor(dsp_config or SpeakerDspConfig())
        with self._lock:
            self._local_sinks[sink_id] = LocalPcmSink(
                sink_id=sink_id,
                on_pcm=on_pcm,
                stats_fn=stats_fn,
                dsp=dsp,
            )

    def unregister_local_sink(self, sink_id: str) -> None:
        with self._lock:
            self._local_sinks.pop(sink_id, None)

    def clear_local_sinks(self) -> None:
        with self._lock:
            self._local_sinks.clear()

    def update_speaker_dsp(self, speaker_id: str, dsp_config: SpeakerDspConfig) -> None:
        """Apply live EQ, channel role, crossover, or delay-trim updates without interrupting audio."""
        with self._lock:
            sink = self._opus_sinks.get(speaker_id)
            if sink is not None:
                sink.dsp.update_config(dsp_config)
            local_sink = self._local_sinks.get(speaker_id)
            if local_sink is not None:
                local_sink.dsp.update_config(dsp_config)
            for client in self._clients.values():
                if client.speaker_id == speaker_id:
                    if client.dsp is None:
                        client.dsp = SpeakerDspProcessor(dsp_config)
                    else:
                        client.dsp.update_config(dsp_config)

    def unregister_opus_sink(self, sink_id: str) -> None:
        with self._lock:
            self._opus_sinks.pop(sink_id, None)

    def clear_opus_sinks(self) -> None:
        with self._lock:
            self._opus_sinks.clear()

    def inject_test_signal(
        self,
        speaker_id: str,
        mono_samples: np.ndarray,
        mute_others: bool = True,
        bypass_dsp: bool = True,
    ) -> tuple[threading.Event, Callable[[], float]]:
        """Inject a 48 kHz mono float32 signal directly into one speaker's pipeline.

        Returns (done_event, get_start_monotonic_fn).
        """
        arr = np.asarray(mono_samples, dtype=np.float32).reshape(-1)
        with self._test_lock:
            self._test_speaker_id = speaker_id
            self._test_samples = arr
            self._test_pos = 0
            self._test_mute_others = bool(mute_others)
            self._test_bypass_dsp = bool(bypass_dsp)
            self._test_started_monotonic = 0.0
            self._test_done_event = threading.Event()
            ev = self._test_done_event

        def _get_start() -> float:
            with self._test_lock:
                return self._test_started_monotonic

        return ev, _get_start

    def cancel_test_signal(self) -> None:
        with self._test_lock:
            self._test_speaker_id = None
            self._test_samples = None
            self._test_pos = 0
            self._test_done_event.set()

    def start(self, device_id: int | None = None, device_name: str | None = None) -> dict[str, Any]:
        """Start capturing audio from the selected device (name-stable or default Windows loopback)."""
        with self._lock:
            if self._running:
                return self.get_status()

            def _open_capture() -> dict[str, Any]:
                pa = get_pa()
                dev_info = None
                target_name = str(device_name or "").strip().lower()
                if target_name:
                    try:
                        wasapi_idx = pa.get_host_api_info_by_type(pyaudio.paWASAPI)["index"]
                    except Exception:
                        wasapi_idx = -1
                    for i in range(pa.get_device_count()):
                        try:
                            cand = pa.get_device_info_by_index(i)
                        except Exception:
                            continue
                        if wasapi_idx >= 0 and cand.get("hostApi") != wasapi_idx:
                            continue
                        if cand.get("maxInputChannels", 0) <= 0:
                            continue
                        cname = str(cand.get("name", "")).strip().lower()
                        if cname == target_name or cname.replace(" [loopback]", "").strip() == target_name:
                            dev_info = cand
                            break
                if dev_info is None and device_id is not None:
                    try:
                        cand = pa.get_device_info_by_index(int(device_id))
                        if cand.get("maxInputChannels", 0) > 0:
                            dev_info = cand
                    except Exception:
                        dev_info = None
                if dev_info is None:
                    try:
                        dev_info = pa.get_default_wasapi_loopback()
                    except Exception as exc:
                        raise RuntimeError(f"Audiogerät konnte nicht geöffnet werden: {exc}") from exc

                self._device_info = dev_info
                self._capturing_is_loopback = bool(dev_info.get("isLoopbackDevice", False)) or "[Loopback]" in str(dev_info.get("name", ""))
                self._src_rate = int(dev_info.get("defaultSampleRate", 48000))
                self._src_channels = max(1, int(dev_info.get("maxInputChannels", 2)))

                with self._pcm_lock:
                    self._pcm_queue.clear()
                self._residual_front = np.zeros((0, 2), dtype=np.float32)
                self._residual_rear = None
                self._wav_preroll.clear()
                self._mp3_preroll.clear()
                self._shared_mp3_encoder = self._create_mp3_encoder()
                self._shared_opus_encoder = self._create_opus_encoder()
                self._shared_opus_pts = 0
                self._total_bytes_encoded = 0
                self._bytes_window.clear()
                self._fft_buffer.fill(0.0)
                self._started_at = time.time()

                frames_per_buf = max(128, int(self._src_rate * BLOCK_DURATION_SEC))
                opened = False
                last_err: Exception | None = None
                for fmt, is_flt in ((pyaudio.paInt16, False), (pyaudio.paFloat32, True)):
                    try:
                        self._is_float_input = is_flt
                        self._stream = pa.open(
                            format=fmt,
                            channels=self._src_channels,
                            rate=self._src_rate,
                            input=True,
                            input_device_index=dev_info["index"],
                            frames_per_buffer=frames_per_buf,
                            stream_callback=self._audio_callback,
                        )
                        opened = True
                        break
                    except Exception as exc:
                        last_err = exc

                if not opened or self._stream is None:
                    raise RuntimeError(f"WASAPI-Audiostream konnte nicht gestartet werden: {last_err}")

                register_active_stream()
                self._running = True
                self._stream.start_stream()
                return dev_info

            dev_info = pa_call(_open_capture)

            self._pacer_thread = threading.Thread(
                target=self._pacer_loop,
                name="NestCast-AudioPacer",
                daemon=True,
            )
            self._pacer_thread.start()

            clean_name = dev_info["name"].replace(" [Loopback]", "").strip()
            self._log(
                f"Audio-Aufnahme gestartet (10 ms Takt): {clean_name} ({self._src_rate} Hz, {self._src_channels} ch -> 48 kHz Stereo)",
                "success",
            )
            return self.get_status()

    def stop(self) -> None:
        """Stop capturing and notify all connected HTTP/UDP stream clients."""
        with self._lock:
            if not self._running:
                return
            self._running = False
            stream = self._stream
            self._stream = None

        if stream is not None:
            def _close_capture() -> None:
                try:
                    stream.stop_stream()
                    stream.close()
                except Exception:
                    pass
                unregister_active_stream()
            pa_call(_close_capture)

        if self._pacer_thread and self._pacer_thread.is_alive():
            self._pacer_thread.join(timeout=1.5)
        self._pacer_thread = None

        with self._lock:
            for client in list(self._clients.values()):
                try:
                    client.loop.call_soon_threadsafe(client.queue.put_nowait, b"")
                except Exception:
                    pass
            self._clients.clear()
            self._opus_sinks.clear()
            self._local_sinks.clear()
            self._shared_opus_encoder = None

        self._level_left = 0.0
        self._level_right = 0.0
        self._peak_left = 0.0
        self._peak_right = 0.0
        self._spectrum = [0.0] * NUM_SPECTRUM_BANDS
        self._log("Audio-Aufnahme gestoppt.", "info")

    def _audio_callback(self, in_data: bytes, frame_count: int, time_info: Any, status_flags: int) -> tuple[None, int]:
        if not self._running:
            return (None, pyaudio.paComplete)
        try:
            if self._is_float_input:
                arr = np.frombuffer(in_data, dtype=np.float32)
            else:
                arr = np.frombuffer(in_data, dtype=np.int16).astype(np.float32) / 32768.0

            if arr.size == 0:
                return (None, pyaudio.paContinue)

            frames = arr.size // self._src_channels
            if frames <= 0:
                return (None, pyaudio.paContinue)

            arr = arr[: frames * self._src_channels].reshape((frames, self._src_channels))
            front, rear = _split_front_and_rear(arr, self._src_channels)
            if self._src_rate != TARGET_SAMPLE_RATE:
                front = _resample_stereo(front, self._src_rate, TARGET_SAMPLE_RATE)
                if rear is not None:
                    rear = _resample_stereo(rear, self._src_rate, TARGET_SAMPLE_RATE)

            with self._pcm_lock:
                self._pcm_queue.append((front, rear))
        except Exception:
            pass
        return (None, pyaudio.paContinue)

    def _pull_block(self) -> tuple[np.ndarray, np.ndarray | None, bool]:
        front_chunks: list[np.ndarray] = []
        rear_chunks: list[np.ndarray] = []
        has_rear = self._residual_rear is not None
        if self._residual_front.shape[0] > 0:
            front_chunks.append(self._residual_front)
            self._residual_front = np.zeros((0, 2), dtype=np.float32)
            if self._residual_rear is not None:
                rear_chunks.append(self._residual_rear)
                self._residual_rear = None

        total = sum(c.shape[0] for c in front_chunks)
        with self._pcm_lock:
            while total < BLOCK_FRAMES and self._pcm_queue:
                f, r = self._pcm_queue.popleft()
                front_chunks.append(f)
                if r is not None:
                    has_rear = True
                    rear_chunks.append(r)
                elif has_rear:
                    rear_chunks.append(np.zeros_like(f))
                total += f.shape[0]
            while len(self._pcm_queue) > 3:
                self._pcm_queue.popleft()

        if total == 0:
            return np.zeros((BLOCK_FRAMES, 2), dtype=np.float32), None, True

        comb_f = np.concatenate(front_chunks, axis=0) if len(front_chunks) > 1 else front_chunks[0]
        comb_r = None
        if has_rear and rear_chunks:
            # Align length if rear appeared mid-stream
            comb_r = np.concatenate(rear_chunks, axis=0) if len(rear_chunks) > 1 else rear_chunks[0]
            if comb_r.shape[0] < comb_f.shape[0]:
                comb_r = np.vstack((np.zeros((comb_f.shape[0] - comb_r.shape[0], 2), dtype=np.float32), comb_r))

        if comb_f.shape[0] >= BLOCK_FRAMES:
            blk_f = comb_f[:BLOCK_FRAMES]
            blk_r = comb_r[:BLOCK_FRAMES] if comb_r is not None else None
            if comb_f.shape[0] > BLOCK_FRAMES:
                self._residual_front = comb_f[BLOCK_FRAMES:]
                self._residual_rear = comb_r[BLOCK_FRAMES:] if comb_r is not None else None
            return blk_f, blk_r, False

        pad = np.zeros((BLOCK_FRAMES - comb_f.shape[0], 2), dtype=np.float32)
        blk_f = np.concatenate((comb_f, pad), axis=0)
        blk_r = np.concatenate((comb_r, pad), axis=0) if comb_r is not None else None
        return blk_f, blk_r, False

    def _update_visualizer(self, stereo: np.ndarray) -> None:
        self._vis_tick += 1
        if not self._visualizer_enabled:
            # Low-overhead background mode while UI is minimized/unfocused (e.g., gaming):
            # only sample cheap RMS/peak every 10th block (~10 Hz), skip 2048-pt FFT completely.
            if self._vis_tick % 10 != 0:
                return
            left = stereo[:, 0]
            right = stereo[:, 1]
            pk_l = float(np.max(np.abs(left)))
            pk_r = float(np.max(np.abs(right)))
            self._is_silence = max(pk_l, pk_r) < 0.0008
            self._level_left = min(1.0, (float(np.sqrt(np.mean(left * left))) * 2.4) ** 0.72)
            self._level_right = min(1.0, (float(np.sqrt(np.mean(right * right))) * 2.4) ** 0.72)
            self._peak_left = min(1.0, pk_l)
            self._peak_right = min(1.0, pk_r)
            return

        left = stereo[:, 0]
        right = stereo[:, 1]
        rms_l = float(np.sqrt(np.mean(left * left)))
        rms_r = float(np.sqrt(np.mean(right * right)))
        pk_l = float(np.max(np.abs(left)))
        pk_r = float(np.max(np.abs(right)))

        lvl_l = min(1.0, (rms_l * 2.4) ** 0.72)
        lvl_r = min(1.0, (rms_r * 2.4) ** 0.72)

        self._level_left = max(lvl_l, self._level_left * 0.86)
        self._level_right = max(lvl_r, self._level_right * 0.86)
        self._peak_left = max(min(1.0, pk_l), self._peak_left * 0.95)
        self._peak_right = max(min(1.0, pk_r), self._peak_right * 0.95)
        self._is_silence = max(pk_l, pk_r) < 0.0008

        mono = (left + right) * 0.5
        n = len(mono)
        # Zero-allocation in-place shift instead of np.roll() allocating a new array every 10 ms
        self._fft_buffer[:-n] = self._fft_buffer[n:]
        self._fft_buffer[-n:] = mono

        # Run 2048-pt FFT at ~25 Hz (every 4th 10 ms block) instead of 50 Hz
        if self._vis_tick % 4 != 0:
            return

        mag = np.abs(np.fft.rfft(self._fft_buffer * self._fft_window)) / (2048.0 * 0.25)
        new_spec: list[float] = []
        for idx, (lo, hi) in enumerate(self._band_edges):
            band_val = float(np.max(mag[lo:hi])) if hi > lo else 0.0
            db = 20.0 * np.log10(band_val + 1e-6)
            norm = max(0.0, min(1.0, (db + 58.0) / 52.0))
            smoothed = max(norm, self._spectrum[idx] * 0.72)
            new_spec.append(round(smoothed, 4))
        self._spectrum = new_spec

    def _pacer_loop(self) -> None:
        next_tick = time.monotonic()
        preroll_chunks = max(0, int(self._preroll_ms / (BLOCK_DURATION_SEC * 1000)))

        while self._running:
            now = time.monotonic()
            sleep_for = next_tick - now
            if sleep_for > 0:
                time.sleep(sleep_for)
            elif sleep_for < -0.15:
                next_tick = now
            next_tick += BLOCK_DURATION_SEC

            block, rear_block, _ = self._pull_block()

            # Combine user software gain + Windows loopback attenuation compensation
            eff_gain = self._gain * (self._loopback_comp_gain if self._capturing_is_loopback else 1.0)
            if abs(eff_gain - 1.0) > 0.005:
                block = block * eff_gain
                if rear_block is not None:
                    rear_block = rear_block * eff_gain
                if eff_gain > 1.0:
                    block = np.tanh(block)
                    if rear_block is not None:
                        rear_block = np.tanh(rear_block)
                else:
                    block = np.clip(block, -1.0, 1.0)
                    if rear_block is not None:
                        rear_block = np.clip(rear_block, -1.0, 1.0)
            else:
                block = np.clip(block, -1.0, 1.0)
                if rear_block is not None:
                    rear_block = np.clip(rear_block, -1.0, 1.0)

            # Pull active test/calibration tone chunk if an acoustic test is running
            test_target_id: str | None = None
            test_chunk_stereo: np.ndarray | None = None
            test_mute_others = False
            test_bypass_dsp = True
            with self._test_lock:
                if self._test_speaker_id is not None and self._test_samples is not None:
                    if self._test_pos == 0:
                        self._test_started_monotonic = time.monotonic()
                    end_pos = self._test_pos + BLOCK_FRAMES
                    seg = self._test_samples[self._test_pos:end_pos]
                    if seg.shape[0] < BLOCK_FRAMES:
                        seg = np.pad(seg, (0, BLOCK_FRAMES - seg.shape[0]))
                    test_target_id = self._test_speaker_id
                    test_chunk_stereo = np.column_stack((seg, seg)).astype(np.float32)
                    test_mute_others = self._test_mute_others
                    test_bypass_dsp = self._test_bypass_dsp
                    self._test_pos = end_pos
                    if self._test_pos >= self._test_samples.shape[0]:
                        self._test_speaker_id = None
                        self._test_samples = None
                        self._test_done_event.set()

            vis_block = test_chunk_stereo if test_chunk_stereo is not None else block
            self._update_visualizer(vis_block)

            pcm_i16 = (block * 32767.0).astype(np.int16)
            pcm_s16 = pcm_i16.tobytes()

            with self._lock:
                opus_sinks_snapshot = list(self._opus_sinks.values())
                local_sinks_snapshot = list(self._local_sinks.values())
                http_clients_snapshot = list(self._clients.values())
                need_shared_mp3 = self._stream_format == "mp3" or any(
                    c.fmt == "mp3" and (c.dsp is None or c.dsp.is_identity()) for c in http_clients_snapshot
                )

            # 0. Per-Speaker DSP -> Local / Bluetooth Audio Output Sinks (e.g. Echo Show 5 Subwoofer)
            if local_sinks_snapshot:
                silence_f32 = np.zeros((BLOCK_FRAMES, 2), dtype=np.float32)
                for lsink in local_sinks_snapshot:
                    try:
                        if test_target_id is not None:
                            if lsink.sink_id == test_target_id and test_chunk_stereo is not None:
                                out_blk = test_chunk_stereo if test_bypass_dsp else lsink.dsp.process(test_chunk_stereo)
                            elif test_mute_others:
                                out_blk = silence_f32
                            else:
                                out_blk = block if lsink.dsp.is_identity() else lsink.dsp.process(block, rear_discrete=rear_block)
                        elif lsink.dsp.is_identity():
                            out_blk = block
                        else:
                            out_blk = lsink.dsp.process(block, rear_discrete=rear_block)
                        lsink.on_pcm(out_blk)
                    except Exception:
                        pass

            # 1. Per-Speaker DSP + Dedicated 10ms Opus Encoding for Cast UDP Sinks
            opus_bytes_total = 0
            if opus_sinks_snapshot:
                silence_i16 = np.zeros((BLOCK_FRAMES, 2), dtype=np.int16)
                for sink in opus_sinks_snapshot:
                    try:
                        if test_target_id is not None:
                            if sink.sink_id == test_target_id and test_chunk_stereo is not None:
                                sp_blk = test_chunk_stereo if test_bypass_dsp else sink.dsp.process(test_chunk_stereo)
                                sp_i16 = (np.clip(sp_blk, -1.0, 1.0) * 32767.0).astype(np.int16)
                            elif test_mute_others:
                                sp_i16 = silence_i16
                            else:
                                sp_blk = block if sink.dsp.is_identity() else sink.dsp.process(block, rear_discrete=rear_block)
                                sp_i16 = (np.clip(sp_blk, -1.0, 1.0) * 32767.0).astype(np.int16)
                        elif sink.dsp.is_identity():
                            sp_i16 = pcm_i16
                        else:
                            processed = sink.dsp.process(block, rear_discrete=rear_block)
                            sp_i16 = (np.clip(processed, -1.0, 1.0) * 32767.0).astype(np.int16)
                        frame = av.AudioFrame.from_ndarray(
                            sp_i16.reshape(1, -1),
                            format="s16",
                            layout="stereo",
                        )
                        frame.sample_rate = TARGET_SAMPLE_RATE
                        frame.pts = sink.pts
                        sink.pts += BLOCK_FRAMES
                        for pkt in sink.encoder.encode(frame):
                            raw = bytes(pkt)
                            opus_bytes_total += len(raw)
                            sink.on_frame(raw)
                    except Exception:
                        pass
            elif self._stream_format == "cast_udp" and self._shared_opus_encoder is not None and self._visualizer_enabled:
                # Preview/idle telemetry bitrate measurement
                try:
                    frame = av.AudioFrame.from_ndarray(
                        pcm_i16.reshape(1, -1),
                        format="s16",
                        layout="stereo",
                    )
                    frame.sample_rate = TARGET_SAMPLE_RATE
                    frame.pts = self._shared_opus_pts
                    self._shared_opus_pts += BLOCK_FRAMES
                    for pkt in self._shared_opus_encoder.encode(frame):
                        opus_bytes_total += len(bytes(pkt))
                except Exception:
                    pass

            # 2. Shared MP3 encoding (when no per-speaker DSP is needed)
            shared_mp3_bytes = b""
            if need_shared_mp3 and self._shared_mp3_encoder is not None:
                try:
                    shared_mp3_bytes = bytes(self._shared_mp3_encoder.encode(pcm_s16))
                except Exception:
                    shared_mp3_bytes = b""

            # 3. Update pre-roll ring buffers & bitrate stats
            with self._lock:
                if preroll_chunks > 0:
                    while len(self._wav_preroll) >= preroll_chunks:
                        self._wav_preroll.popleft()
                    self._wav_preroll.append(pcm_s16)
                    if shared_mp3_bytes:
                        while len(self._mp3_preroll) >= preroll_chunks:
                            self._mp3_preroll.popleft()
                        self._mp3_preroll.append(shared_mp3_bytes)

                if self._stream_format == "cast_udp":
                    active_bytes = opus_bytes_total
                elif self._stream_format == "mp3":
                    active_bytes = len(shared_mp3_bytes)
                else:
                    active_bytes = len(pcm_s16)

                self._total_bytes_encoded += active_bytes
                self._bytes_window.append((time.monotonic(), active_bytes))

            # 4. Fan out to HTTP clients (applying per-speaker DSP if configured!)
            for client in http_clients_snapshot:
                if test_target_id is not None:
                    if client.speaker_id == test_target_id and test_chunk_stereo is not None:
                        c_blk = test_chunk_stereo if (test_bypass_dsp or client.dsp is None) else client.dsp.process(test_chunk_stereo)
                        c_pcm = (np.clip(c_blk, -1.0, 1.0) * 32767.0).astype(np.int16).tobytes()
                    elif test_mute_others:
                        c_pcm = bytes(BLOCK_FRAMES * 4)
                    else:
                        c_blk = block if (client.dsp is None or client.dsp.is_identity()) else client.dsp.process(block, rear_discrete=rear_block)
                        c_pcm = (np.clip(c_blk, -1.0, 1.0) * 32767.0).astype(np.int16).tobytes()
                    if client.fmt == "mp3":
                        if client.mp3_encoder is None:
                            client.mp3_encoder = self._create_mp3_encoder()
                        try:
                            payload = bytes(client.mp3_encoder.encode(c_pcm))
                        except Exception:
                            payload = b""
                    else:
                        payload = c_pcm
                elif client.dsp is not None and not client.dsp.is_identity():
                    processed = client.dsp.process(block, rear_discrete=rear_block)
                    c_pcm = (np.clip(processed, -1.0, 1.0) * 32767.0).astype(np.int16).tobytes()
                    if client.fmt == "mp3":
                        if client.mp3_encoder is None:
                            client.mp3_encoder = self._create_mp3_encoder()
                        try:
                            payload = bytes(client.mp3_encoder.encode(c_pcm))
                        except Exception:
                            payload = b""
                    else:
                        payload = c_pcm
                else:
                    payload = shared_mp3_bytes if client.fmt == "mp3" else pcm_s16

                if payload:
                    self._push_to_client(client, payload)

    @staticmethod
    def _push_to_client(client: StreamClient, data: bytes) -> None:
        def _enqueue() -> None:
            if client.queue.full():
                try:
                    client.queue.get_nowait()
                    client.dropped_chunks += 1
                except asyncio.QueueEmpty:
                    pass
            try:
                client.queue.put_nowait(data)
            except asyncio.QueueFull:
                client.dropped_chunks += 1

        try:
            client.loop.call_soon_threadsafe(_enqueue)
        except RuntimeError:
            pass

    def register_client(
        self,
        client_id: str,
        fmt: str,
        loop: asyncio.AbstractEventLoop,
        remote_ip: str = "",
        speaker_id: str = "",
        dsp_config: SpeakerDspConfig | None = None,
    ) -> tuple[StreamClient, list[bytes]]:
        q: asyncio.Queue[bytes] = asyncio.Queue(maxsize=48)
        dsp = SpeakerDspProcessor(dsp_config) if dsp_config is not None else None
        client = StreamClient(
            client_id=client_id,
            fmt=fmt,
            loop=loop,
            queue=q,
            speaker_id=speaker_id,
            remote_ip=remote_ip,
            dsp=dsp,
        )
        with self._lock:
            self._clients[client_id] = client
            # Skip raw shared pre-roll if speaker has custom DSP (e.g. Subwoofer shouldn't get unfiltered burst)
            if dsp is not None and not dsp.is_identity():
                preroll: list[bytes] = []
            else:
                preroll = list(self._mp3_preroll if fmt == "mp3" else self._wav_preroll)
        self._log(f"HTTP Cast-Client verbunden ({fmt.upper()}) von {remote_ip or 'LAN'}", "info")
        return client, preroll

    def unregister_client(self, client_id: str) -> None:
        with self._lock:
            client = self._clients.pop(client_id, None)
        if client:
            self._log(f"HTTP Cast-Client getrennt ({client.remote_ip or 'LAN'})", "info")

    def get_live_metrics(self) -> dict[str, Any]:
        now_m = time.monotonic()
        cutoff = now_m - 1.0
        bytes_last_sec = sum(b for ts, b in self._bytes_window if ts >= cutoff)
        kbps = round((bytes_last_sec * 8) / 1000.0, 1) if self._running else 0.0

        clients_info: list[dict[str, Any]] = []
        engine_gr_db = 0.0
        engine_vb = 0.0
        engine_loud_db = 0.0
        engine_coupling_db = 0.0
        engine_active = False
        with self._lock:
            for c in self._clients.values():
                clients_info.append({
                    "id": c.client_id,
                    "format": c.fmt,
                    "ip": c.remote_ip,
                    "bytes_sent": c.bytes_sent,
                    "dropped": c.dropped_chunks,
                })
                if c.dsp is not None:
                    t = c.dsp.get_telemetry()
                    engine_active = engine_active or bool(t.get("enabled"))
                    engine_gr_db = min(engine_gr_db, float(t.get("limiter_gr_db", 0.0)))
                    engine_vb = max(engine_vb, float(t.get("vb_activity", 0.0)))
                    engine_loud_db = max(engine_loud_db, float(t.get("loudness_db", 0.0)))
                    engine_coupling_db = min(engine_coupling_db, float(t.get("coupling_db", 0.0)))
            for sink in self._opus_sinks.values():
                try:
                    clients_info.append(sink.stats_fn())
                except Exception:
                    pass
                t = sink.dsp.get_telemetry()
                engine_active = engine_active or bool(t.get("enabled"))
                engine_gr_db = min(engine_gr_db, float(t.get("limiter_gr_db", 0.0)))
                engine_vb = max(engine_vb, float(t.get("vb_activity", 0.0)))
                engine_loud_db = max(engine_loud_db, float(t.get("loudness_db", 0.0)))
                engine_coupling_db = min(engine_coupling_db, float(t.get("coupling_db", 0.0)))
            for lsink in self._local_sinks.values():
                try:
                    clients_info.append(lsink.stats_fn())
                except Exception:
                    pass
                t = lsink.dsp.get_telemetry()
                engine_active = engine_active or bool(t.get("enabled"))
                engine_gr_db = min(engine_gr_db, float(t.get("limiter_gr_db", 0.0)))
                engine_vb = max(engine_vb, float(t.get("vb_activity", 0.0)))
                engine_loud_db = max(engine_loud_db, float(t.get("loudness_db", 0.0)))
                engine_coupling_db = min(engine_coupling_db, float(t.get("coupling_db", 0.0)))

        return {
            "running": self._running,
            "is_silence": self._is_silence,
            "level_left": round(self._level_left, 4),
            "level_right": round(self._level_right, 4),
            "engine_live": {
                "active": engine_active,
                "limiter_gr_db": round(engine_gr_db, 1),
                "vb_activity": round(engine_vb, 3),
                "loudness_db": round(engine_loud_db, 1),
                "coupling_db": round(engine_coupling_db, 1),
            },
            "peak_left": round(self._peak_left, 4),
            "peak_right": round(self._peak_right, 4),
            "spectrum": self._spectrum,
            "bitrate_kbps": kbps,
            "elapsed_seconds": int(time.time() - self._started_at) if self._running else 0,
            "client_count": len(clients_info),
            "clients": clients_info,
        }

    def get_status(self) -> dict[str, Any]:
        dev_name = ""
        if self._device_info:
            dev_name = self._device_info["name"].replace(" [Loopback]", "").strip()
        return {
            "running": self._running,
            "device_name": dev_name,
            "device_id": self._device_info["index"] if self._device_info else None,
            "is_loopback": self._capturing_is_loopback,
            "src_rate": self._src_rate,
            "src_channels": self._src_channels,
            "stream_format": self._stream_format,
            "opus_bitrate": self._opus_bitrate,
            "mp3_bitrate": self._mp3_bitrate,
            "gain_percent": int(round(self._gain * 100)),
        }
