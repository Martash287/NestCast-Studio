"""Local & Bluetooth (e.g. Amazon Echo Show 5 Gen 2) WASAPI Audio Output Sink.

Allows routing any Windows playback device (Bluetooth A2DP speaker, Echo Show, USB/AUX
subwoofer) simultaneously alongside Google Cast / Nest speakers with full per-speaker DSP
(4th-order Linkwitz-Riley Subwoofer crossover, 3-band EQ, 0..500 ms sync delay, and volume/mute).
"""

from __future__ import annotations

import collections
import logging
import threading
from typing import Any

import numpy as np
import pyaudiowpatch as pyaudio

from .dsp import SAMPLE_RATE
from .pa_manager import get_pa, pa_call, refresh_pa_if_idle, register_active_stream, unregister_active_stream

logger = logging.getLogger("nestcast.local_out")

BLUETOOTH_HINTS = ("echo", "alexa", "bluetooth", "bth", "a2dp", "jbl", "bose", "sony", "sonos", "soundcore", "marshall", "anker")


def make_local_speaker_id(device_name: str) -> str:
    return f"local:{device_name.strip()}"


def list_local_output_devices(refresh: bool = False) -> list[dict[str, Any]]:
    """List available Windows WASAPI playback (output) devices suitable as local/Bluetooth speakers."""
    def _enumerate() -> list[dict[str, Any]]:
        devices: list[dict[str, Any]] = []
        pa = refresh_pa_if_idle() if refresh else get_pa()
        try:
            wasapi_info = pa.get_host_api_info_by_type(pyaudio.paWASAPI)
            wasapi_idx = wasapi_info["index"]
            default_out = wasapi_info.get("defaultOutputDevice", -1)
        except Exception:
            wasapi_idx = -1
            default_out = -1

        for i in range(pa.get_device_count()):
            try:
                info = pa.get_device_info_by_index(i)
            except Exception:
                continue
            if wasapi_idx >= 0 and info.get("hostApi") != wasapi_idx:
                continue
            if info.get("maxOutputChannels", 0) <= 0:
                continue
            if info.get("isLoopbackDevice", False):
                continue

            name = str(info.get("name", "")).strip()
            low = name.lower()
            is_handsfree = "hands-free" in low or "ag audio" in low
            is_bt = any(h in low for h in BLUETOOTH_HINTS) or is_handsfree
            is_echo = "echo" in low or "alexa" in low

            devices.append({
                "index": i,
                "speaker_id": make_local_speaker_id(name),
                "name": name,
                "channels": int(info.get("maxOutputChannels", 2)),
                "sample_rate": int(info.get("defaultSampleRate", 48000)),
                "is_default": i == default_out,
                "is_bluetooth": is_bt,
                "is_echo": is_echo,
                "is_handsfree": is_handsfree,
            })

        devices.sort(
            key=lambda d: (
                1 if d["is_handsfree"] else 0,
                0 if d["is_echo"] else (1 if d["is_bluetooth"] else 2),
                d["name"].lower(),
            )
        )
        return devices

    return pa_call(_enumerate)


def find_output_device_by_name(device_name: str, refresh: bool = False) -> dict[str, Any] | None:
    """Resolve a persisted local/Bluetooth speaker name to its current PyAudio WASAPI device info."""
    target = device_name.strip().lower()
    devs = list_local_output_devices(refresh=refresh)
    for d in devs:
        if d["name"].lower() == target:
            return d
    for d in devs:
        if not d["is_handsfree"] and (target in d["name"].lower() or d["name"].lower() in target):
            return d
    return None


def _resample_stereo(stereo: np.ndarray, src_rate: int, dst_rate: int) -> np.ndarray:
    if src_rate == dst_rate or stereo.shape[0] == 0:
        return stereo
    src_len = stereo.shape[0]
    dst_len = max(1, int(round(src_len * dst_rate / src_rate)))
    x_old = np.linspace(0.0, 1.0, src_len, endpoint=False, dtype=np.float32)
    x_new = np.linspace(0.0, 1.0, dst_len, endpoint=False, dtype=np.float32)
    left = np.interp(x_new, x_old, stereo[:, 0]).astype(np.float32)
    right = np.interp(x_new, x_old, stereo[:, 1]).astype(np.float32)
    return np.column_stack((left, right))


class LocalAudioOutputSink:
    """Streams real-time 48 kHz processed PCM directly to a Windows/Bluetooth playback device."""

    def __init__(
        self,
        speaker_id: str,
        device_name: str,
        volume: float = 0.75,
        muted: bool = False,
    ) -> None:
        self.speaker_id = speaker_id
        self.device_name = device_name
        self._lock = threading.Lock()
        self._volume = max(0.0, min(1.0, float(volume)))
        self._muted = bool(muted)

        self._pa: pyaudio.PyAudio | None = None
        self._stream: Any = None
        self._running = False
        self._dst_rate = SAMPLE_RATE
        self._dst_channels = 2
        self._use_float = False

        self._queue: collections.deque[np.ndarray] = collections.deque(maxlen=20)
        self._residual = np.zeros((0, 2), dtype=np.float32)
        self._frames_written = 0
        self._bytes_sent = 0
        self._underruns = 0

    def set_volume(self, volume: float) -> None:
        with self._lock:
            self._volume = max(0.0, min(1.0, float(volume)))

    def set_muted(self, muted: bool) -> None:
        with self._lock:
            self._muted = bool(muted)

    def start(self) -> dict[str, Any]:
        def _open_stream() -> dict[str, Any]:
            dev = find_output_device_by_name(self.device_name, refresh=False)
            if dev is None:
                dev = find_output_device_by_name(self.device_name, refresh=True)
            if dev is None:
                raise RuntimeError(
                    f"Ausgabegerät '{self.device_name}' nicht gefunden – ist Bluetooth verbunden?"
                )

            pa = get_pa()
            self._dst_rate = int(dev["sample_rate"])
            self._dst_channels = 1 if int(dev["channels"]) == 1 else 2
            frames_per_buf = max(256, int(self._dst_rate * 0.02))  # 20 ms smooth Bluetooth output buffer

            opened = False
            last_err: Exception | None = None
            for fmt, is_flt in ((pyaudio.paInt16, False), (pyaudio.paFloat32, True)):
                try:
                    self._use_float = is_flt
                    self._stream = pa.open(
                        format=fmt,
                        channels=self._dst_channels,
                        rate=self._dst_rate,
                        output=True,
                        output_device_index=int(dev["index"]),
                        frames_per_buffer=frames_per_buf,
                        stream_callback=self._callback,
                    )
                    opened = True
                    break
                except Exception as exc:
                    last_err = exc

            if not opened or self._stream is None:
                raise RuntimeError(f"Konnte '{self.device_name}' nicht öffnen: {last_err}")

            register_active_stream()
            self._running = True
            self._stream.start_stream()
            return dev

        dev = pa_call(_open_stream)
        logger.info(
            "LocalAudioOutputSink started: %s (%d Hz, %d ch)",
            dev["name"],
            self._dst_rate,
            self._dst_channels,
        )
        return dev

    def push_stereo_block(self, stereo_48k: np.ndarray) -> None:
        """Accept a (N, 2) float32 48 kHz processed audio block from AudioEngine."""
        if not self._running:
            return
        with self._lock:
            vol = 0.0 if self._muted else self._volume

        if vol <= 0.0001:
            scaled = np.zeros_like(stereo_48k)
        elif abs(vol - 1.0) > 0.002:
            scaled = stereo_48k * vol
        else:
            scaled = stereo_48k

        if self._dst_rate != SAMPLE_RATE:
            scaled = _resample_stereo(scaled, SAMPLE_RATE, self._dst_rate)

        with self._lock:
            # Keep Bluetooth output queue tight (max ~60-80ms) so latency never drifts
            while len(self._queue) > 6:
                self._queue.popleft()
            self._queue.append(scaled)

    def _callback(self, _in_data: Any, frame_count: int, _time_info: Any, _status: int) -> tuple[bytes, int]:
        n_bytes = frame_count * self._dst_channels * (4 if self._use_float else 2)
        if not self._running:
            return (bytes(n_bytes), pyaudio.paComplete)
        try:
            chunks: list[np.ndarray] = []
            with self._lock:
                if self._residual.shape[0] > 0:
                    chunks.append(self._residual)
                    self._residual = np.zeros((0, 2), dtype=np.float32)
                total = sum(c.shape[0] for c in chunks)
                while total < frame_count and self._queue:
                    c = self._queue.popleft()
                    chunks.append(c)
                    total += c.shape[0]

                if total == 0:
                    self._underruns += 1
                    out_stereo = np.zeros((frame_count, 2), dtype=np.float32)
                else:
                    comb = np.concatenate(chunks, axis=0) if len(chunks) > 1 else chunks[0]
                    if comb.shape[0] >= frame_count:
                        out_stereo = comb[:frame_count]
                        if comb.shape[0] > frame_count:
                            self._residual = comb[frame_count:]
                    else:
                        pad = np.zeros((frame_count - comb.shape[0], 2), dtype=np.float32)
                        out_stereo = np.concatenate((comb, pad), axis=0)

            out_stereo = np.clip(out_stereo, -1.0, 1.0)
            if self._dst_channels == 1:
                out_arr = out_stereo.mean(axis=1)
            else:
                out_arr = out_stereo

            if self._use_float:
                raw = out_arr.astype(np.float32).tobytes()
            else:
                raw = (out_arr * 32767.0).astype(np.int16).tobytes()

            self._frames_written += frame_count
            self._bytes_sent += len(raw)
            return (raw, pyaudio.paContinue)
        except Exception:
            return (bytes(n_bytes), pyaudio.paContinue)

    def get_stats(self) -> dict[str, Any]:
        return {
            "id": self.speaker_id,
            "format": "bluetooth-wasapi",
            "ip": "Bluetooth / Lokal",
            "sample_rate": self._dst_rate,
            "bytes_sent": self._bytes_sent,
            "dropped": self._underruns,
        }

    def stop(self) -> None:
        was_running = self._running
        self._running = False
        def _close_stream() -> None:
            stream = self._stream
            self._stream = None
            if stream is not None:
                try:
                    stream.stop_stream()
                    stream.close()
                except Exception:
                    pass
                if was_running:
                    unregister_active_stream()
        pa_call(_close_stream)
        with self._lock:
            self._queue.clear()
            self._residual = np.zeros((0, 2), dtype=np.float32)
