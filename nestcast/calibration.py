"""Acoustic Room Calibration, Test Signals, ICMP Ping, and HTTPS Smartphone Microphone Bridge.

Allows calibrating 2.1 or 4.0 Google Nest setups using EITHER:
1. A Smartphone positioned at the user's head (via local HTTPS + QR Code + raw WebSocket PCM — zero app install!)
2. Any local Windows Microphone (e.g., headset mic placed at the listening position).

Measures per speaker:
- Network Ping RTT (ms)
- Acoustic Arrival Latency (ms) via matched-filter cross-correlation of 3 log-chirp pulses
- Listening-position SPL Loudness (dBFS)
- 3-band Room + Speaker Frequency Response (Low 70-220 Hz, Mid 350-2500 Hz, High 3-10 kHz)
And automatically computes optimal Sync-Delay Trim, Volume Trim, and Room-Correction EQ!
"""

from __future__ import annotations

import datetime
import io
import ipaddress
import logging
import math
import re
import ssl
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

import numpy as np
import pyaudiowpatch as pyaudio
import segno
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from scipy import signal

from .config import get_config_dir
from .dsp import SAMPLE_RATE
from .pa_manager import get_pa, pa_call, register_active_stream, unregister_active_stream

logger = logging.getLogger("nestcast.calibration")


# ---------- Local Self-Signed HTTPS Cert (required by Mobile Safari/Chrome for getUserMedia) ----------

def ensure_local_tls_cert(lan_ip: str) -> tuple[Path, Path]:
    """Generate or reuse a local self-signed certificate with the current LAN IP SAN."""
    cfg_dir = get_config_dir()
    cert_path = cfg_dir / "cal_cert.pem"
    key_path = cfg_dir / "cal_key.pem"
    ip_marker = cfg_dir / "cal_cert_ip.txt"

    if cert_path.exists() and key_path.exists() and ip_marker.exists():
        if ip_marker.read_text(encoding="utf-8").strip() == lan_ip:
            return cert_path, key_path

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = issuer = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "NestCast Studio Calibration")])

    san_entries: list[x509.GeneralName] = [
        x509.DNSName("localhost"),
        x509.IPAddress(ipaddress.ip_address("127.0.0.1")),
    ]
    try:
        san_entries.append(x509.IPAddress(ipaddress.ip_address(lan_ip)))
    except ValueError:
        pass

    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=825))
        .add_extension(x509.SubjectAlternativeName(san_entries), critical=False)
        .sign(key, hashes.SHA256())
    )

    key_path.write_bytes(
        key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.TraditionalOpenSSL,
            encryption_algorithm=serialization.NoEncryption(),
        )
    )
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    ip_marker.write_text(lan_ip, encoding="utf-8")
    return cert_path, key_path


def create_ssl_context(lan_ip: str) -> ssl.SSLContext:
    cert_path, key_path = ensure_local_tls_cert(lan_ip)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(certfile=str(cert_path), keyfile=str(key_path))
    return ctx


def make_qr_svg(url: str) -> str:
    qr = segno.make(url, error="m")
    buf = io.BytesIO()
    qr.save(buf, kind="svg", scale=5, border=2, dark="#10b981", light="#090c11")
    return buf.getvalue().decode("utf-8")


# ---------- Network Ping ----------

def ping_host_rtt(host: str, count: int = 3) -> dict[str, Any]:
    """Measure ICMP ping RTT (ms) to a Cast speaker on the local LAN."""
    try:
        proc = subprocess.run(
            ["ping", "-n", str(count), "-w", "800", host],
            capture_output=True,
            text=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            timeout=5,
        )
        out = proc.stdout or ""
        # Match both German ("Zeit=4ms" / "Mittelwert = 5ms") and English ("time=4ms" / "Average = 5ms")
        times = [int(m) for m in re.findall(r"(?:Zeit|time)[=<](\d+)\s*ms", out, re.I)]
        if times:
            return {
                "ok": True,
                "host": host,
                "min_ms": min(times),
                "max_ms": max(times),
                "avg_ms": round(sum(times) / len(times), 1),
                "samples": times,
            }
        return {"ok": False, "host": host, "error": "Keine Ping-Antwort"}
    except Exception as exc:
        return {"ok": False, "host": host, "error": str(exc)}


# ---------- Test & Calibration Signal Generators ----------

def generate_identify_chime(role: str = "stereo") -> np.ndarray:
    """Pleasant 0.65 s acoustic ping chime with role-distinct musical intervals."""
    role_notes = {
        "left": (523.25, 659.25),       # C5 -> E5 (Front Left)
        "right": (587.33, 783.99),      # D5 -> G5 (Front Right)
        "rear_left": (392.00, 523.25),  # G4 -> C5 (Rear Left)
        "rear_right": (440.00, 587.33), # A4 -> D5 (Rear Right)
        "sub": (82.41, 110.00),         # E2 -> A2 (Subwoofer warm pulse)
        "stereo": (523.25, 783.99),     # C5 -> G5
        "mono": (493.88, 659.25),
    }
    f1, f2 = role_notes.get(role, (523.25, 783.99))

    def _note(freq: float, dur: float, amp: float = 0.42) -> np.ndarray:
        n = int(SAMPLE_RATE * dur)
        t = np.arange(n, dtype=np.float32) / SAMPLE_RATE
        env = np.exp(-t * 7.5) * np.minimum(1.0, t / 0.008)
        # Fundamental + gentle 2nd harmonic warmth
        sig = np.sin(2.0 * np.pi * freq * t) + 0.25 * np.sin(4.0 * np.pi * freq * t)
        return (sig * env * amp).astype(np.float32)

    pad = np.zeros(int(SAMPLE_RATE * 0.04), dtype=np.float32)
    return np.concatenate((pad, _note(f1, 0.26), _note(f2, 0.36), pad))


def generate_calibration_probe() -> tuple[np.ndarray, np.ndarray, np.ndarray, dict[str, int]]:
    """Build precision acoustic probe: 3 sync chirps (for timing) + 1.4s log sweep (for FR & SPL).

    Returns (full_probe, sync_chirp_template, sweep_template, offsets_dict).
    """
    pre_pad = np.zeros(int(SAMPLE_RATE * 0.12), dtype=np.float32)

    # 1. Single 80 ms sync chirp (500 Hz -> 4500 Hz)
    n_chirp = int(SAMPLE_RATE * 0.08)
    t_c = np.arange(n_chirp, dtype=np.float64) / SAMPLE_RATE
    chirp = signal.chirp(t_c, f0=500.0, f1=4500.0, t1=0.08, method="logarithmic")
    chirp = (chirp * np.hanning(n_chirp) * 0.55).astype(np.float32)

    gap_c = np.zeros(int(SAMPLE_RATE * 0.14), dtype=np.float32)
    chirp_train = np.concatenate((chirp, gap_c, chirp, gap_c, chirp))

    # 2. 1.40 s Logarithmic Sine Sweep (70 Hz -> 11,500 Hz)
    mid_gap = np.zeros(int(SAMPLE_RATE * 0.16), dtype=np.float32)
    n_sweep = int(SAMPLE_RATE * 1.40)
    t_s = np.arange(n_sweep, dtype=np.float64) / SAMPLE_RATE
    sweep = signal.chirp(t_s, f0=70.0, f1=11500.0, t1=1.40, method="logarithmic")
    win = signal.windows.tukey(n_sweep, alpha=0.06)
    sweep = (sweep * win * 0.50).astype(np.float32)

    post_pad = np.zeros(int(SAMPLE_RATE * 0.12), dtype=np.float32)

    chirp_start = len(pre_pad)
    sweep_start = chirp_start + len(chirp_train) + len(mid_gap)
    full = np.concatenate((pre_pad, chirp_train, mid_gap, sweep, post_pad))

    offsets = {
        "chirp_start": chirp_start,
        "chirp_len": len(chirp_train),
        "sweep_start": sweep_start,
        "sweep_len": len(sweep),
        "total_len": len(full),
    }
    return full, chirp_train, sweep, offsets


# ---------- Smartphone / Local Mic Receiver ----------

class CalibrationMicHub:
    """Receives live 48 kHz mono PCM from either a Smartphone Browser (WSS) or a Windows Mic."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._phone_connected = False
        self._phone_ip = ""
        self._phone_sample_rate = SAMPLE_RATE
        self._phone_level_db = -90.0
        self._last_phone_frame_ts = 0.0

        # Active recording buffer when capturing a calibration measurement
        self._recording = False
        self._rec_chunks: list[np.ndarray] = []
        self._rec_start_mono = 0.0

    def on_phone_connected(self, remote_ip: str, sample_rate: int = SAMPLE_RATE) -> None:
        with self._lock:
            self._phone_connected = True
            self._phone_ip = remote_ip
            self._phone_sample_rate = max(8000, int(sample_rate or SAMPLE_RATE))
            self._last_phone_frame_ts = time.monotonic()

    def on_phone_disconnected(self) -> None:
        with self._lock:
            self._phone_connected = False
            self._phone_ip = ""
            self._phone_level_db = -90.0

    def push_phone_pcm_int16(self, raw_bytes: bytes, src_rate: int | None = None) -> None:
        if not raw_bytes:
            return
        arr = np.frombuffer(raw_bytes, dtype=np.int16).astype(np.float32) / 32768.0
        if arr.size == 0:
            return

        rate = int(src_rate or self._phone_sample_rate or SAMPLE_RATE)
        if rate != SAMPLE_RATE and arr.size > 4:
            dst_len = max(1, int(round(arr.size * SAMPLE_RATE / rate)))
            x_old = np.linspace(0.0, 1.0, arr.size, endpoint=False, dtype=np.float32)
            x_new = np.linspace(0.0, 1.0, dst_len, endpoint=False, dtype=np.float32)
            arr = np.interp(x_new, x_old, arr).astype(np.float32)

        rms = float(np.sqrt(np.mean(arr * arr))) + 1e-9
        db = max(-90.0, 20.0 * math.log10(rms))

        with self._lock:
            self._phone_level_db = round(db, 1)
            self._last_phone_frame_ts = time.monotonic()
            if self._recording:
                self._rec_chunks.append(arr)

    def get_phone_status(self) -> dict[str, Any]:
        with self._lock:
            alive = self._phone_connected and (time.monotonic() - self._last_phone_frame_ts) < 5.0
            return {
                "connected": alive,
                "ip": self._phone_ip if alive else "",
                "sample_rate": self._phone_sample_rate,
                "level_db": self._phone_level_db if alive else -90.0,
            }

    def start_phone_recording(self) -> float:
        with self._lock:
            self._rec_chunks = []
            self._rec_start_mono = time.monotonic()
            self._recording = True
            return self._rec_start_mono

    def stop_phone_recording(self) -> tuple[np.ndarray, float]:
        with self._lock:
            self._recording = False
            chunks = self._rec_chunks
            self._rec_chunks = []
            start_ts = self._rec_start_mono
        if not chunks:
            return np.zeros(0, dtype=np.float32), start_ts
        return np.concatenate(chunks), start_ts

    @staticmethod
    def record_windows_mic(device_id: int | None, duration_s: float) -> tuple[np.ndarray, float]:
        """Record mono 48 kHz float32 audio synchronously from a local Windows microphone."""
        chunks: list[np.ndarray] = []
        done_ev = threading.Event()
        state_box: dict[str, Any] = {"captured": 0, "total_needed": 0, "channels": 1, "src_rate": SAMPLE_RATE}

        def _mic_cb(in_data: bytes, _frame_count: int, _time_info: Any, _status: int) -> tuple[None, int]:
            try:
                arr = np.frombuffer(in_data, dtype=np.int16).astype(np.float32) / 32768.0
                ch = state_box["channels"]
                if ch == 2 and arr.size >= 2:
                    arr = arr[: (arr.size // 2) * 2].reshape((-1, 2)).mean(axis=1)
                chunks.append(arr)
                state_box["captured"] += arr.size
                if state_box["captured"] >= state_box["total_needed"]:
                    done_ev.set()
                    return (None, pyaudio.paComplete)
            except Exception:
                pass
            return (None, pyaudio.paContinue)

        def _open_mic() -> Any:
            pa = get_pa()
            if device_id is None:
                info = pa.get_default_input_device_info()
            else:
                info = pa.get_device_info_by_index(int(device_id))
            src_rate = int(info.get("defaultSampleRate", SAMPLE_RATE))
            channels = max(1, min(2, int(info.get("maxInputChannels", 1))))
            frames_per_buf = max(256, int(src_rate * 0.02))
            state_box["src_rate"] = src_rate
            state_box["channels"] = channels
            state_box["total_needed"] = int(src_rate * duration_s)
            stream = pa.open(
                format=pyaudio.paInt16,
                channels=channels,
                rate=src_rate,
                input=True,
                input_device_index=info["index"],
                frames_per_buffer=frames_per_buf,
                stream_callback=_mic_cb,
            )
            register_active_stream()
            stream.start_stream()
            return stream

        stream = pa_call(_open_mic)
        start_ts = time.monotonic()
        try:
            done_ev.wait(timeout=duration_s + 1.5)
        finally:
            def _close_mic() -> None:
                try:
                    stream.stop_stream()
                    stream.close()
                except Exception:
                    pass
                unregister_active_stream()
            pa_call(_close_mic)

        src_rate = state_box["src_rate"]
        mono = np.concatenate(chunks) if chunks else np.zeros(0, dtype=np.float32)
        if src_rate != SAMPLE_RATE and mono.size > 4:
            dst_len = max(1, int(round(mono.size * SAMPLE_RATE / src_rate)))
            x_old = np.linspace(0.0, 1.0, mono.size, endpoint=False, dtype=np.float32)
            x_new = np.linspace(0.0, 1.0, dst_len, endpoint=False, dtype=np.float32)
            mono = np.interp(x_new, x_old, mono).astype(np.float32)
        return mono, start_ts


# ---------- Acoustic Analysis & Auto-Calibration Optimizer ----------

def analyze_recorded_probe(
    recorded: np.ndarray,
    rec_start_mono: float,
    send_start_mono: float,
    chirp_template: np.ndarray,
    sweep_template: np.ndarray,
    offsets: dict[str, int],
    noise_floor_db: float = -65.0,
) -> dict[str, Any]:
    """Analyze recorded room mic audio against the known calibration probe."""
    if recorded.size < int(SAMPLE_RATE * 1.5):
        return {"ok": False, "error": "Aufnahme zu kurz – Mikrofon prüfen."}

    # Bandpass around chirp range (450..4800 Hz) for ultra-clean cross-correlation timing
    bp = signal.butter(3, [450.0, 4800.0], btype="bandpass", fs=SAMPLE_RATE, output="sos")
    rec_bp = signal.sosfilt(bp, recorded.astype(np.float64))
    tpl_bp = signal.sosfilt(bp, chirp_template.astype(np.float64))

    corr = signal.correlate(rec_bp, tpl_bp, mode="valid", method="fft")
    abs_corr = np.abs(corr)
    peak_idx = int(np.argmax(abs_corr))
    peak_val = float(abs_corr[peak_idx])
    median_val = float(np.median(abs_corr)) + 1e-12
    corr_snr_db = 20.0 * math.log10(peak_val / median_val)

    # Acoustic arrival latency relative to when AudioEngine transmitted sample 0
    # chirp_start samples elapsed after send_start_mono before chirp began
    expected_chirp_rec_sample = (send_start_mono - rec_start_mono) * SAMPLE_RATE + offsets["chirp_start"]
    arrival_latency_ms = (peak_idx - expected_chirp_rec_sample) * 1000.0 / SAMPLE_RATE

    # Extract the aligned recorded sweep segment
    sweep_delta = offsets["sweep_start"] - offsets["chirp_start"]
    rec_sweep_start = peak_idx + sweep_delta
    rec_sweep_end = rec_sweep_start + offsets["sweep_len"]

    if rec_sweep_start < 0 or rec_sweep_end > recorded.size:
        # Fallback: take slice around peak
        rec_sweep_start = max(0, min(recorded.size - offsets["sweep_len"], rec_sweep_start))
        rec_sweep_end = min(recorded.size, rec_sweep_start + offsets["sweep_len"])

    rec_sweep = recorded[rec_sweep_start:rec_sweep_end].astype(np.float64)
    ref_sweep = sweep_template[: len(rec_sweep)].astype(np.float64)

    rms_sig = float(np.sqrt(np.mean(rec_sweep ** 2))) + 1e-9
    spl_dbfs = 20.0 * math.log10(rms_sig)
    snr_db = spl_dbfs - noise_floor_db

    # 3-Band Transfer Response relative to reference sweep
    n_fft = 1 << (len(rec_sweep) - 1).bit_length()
    spec_rec = np.abs(np.fft.rfft(rec_sweep, n=n_fft)) + 1e-12
    spec_ref = np.abs(np.fft.rfft(ref_sweep, n=n_fft)) + 1e-12
    ratio = spec_rec / spec_ref
    freqs = np.fft.rfftfreq(n_fft, 1.0 / SAMPLE_RATE)

    def band_db(f_lo: float, f_hi: float) -> float:
        m = (freqs >= f_lo) & (freqs <= f_hi)
        if not np.any(m):
            return 0.0
        # Energy-weighted RMS magnitude in band
        return float(20.0 * math.log10(np.sqrt(np.mean(ratio[m] ** 2)) + 1e-12))

    raw_low = band_db(75.0, 220.0)
    raw_mid = band_db(350.0, 2500.0)
    raw_high = band_db(3000.0, 10000.0)
    # Normalize response relative to Mid band (0 dB reference)
    rel_low = round(raw_low - raw_mid, 1)
    rel_mid = 0.0
    rel_high = round(raw_high - raw_mid, 1)

    detected = corr_snr_db >= 10.0 and snr_db >= 5.0
    return {
        "ok": detected,
        "arrival_ms": round(arrival_latency_ms, 1),
        "spl_dbfs": round(spl_dbfs, 1),
        "snr_db": round(snr_db, 1),
        "corr_snr_db": round(corr_snr_db, 1),
        "bands_rel_db": {
            "low": rel_low,
            "mid": rel_mid,
            "high": rel_high,
        },
        "error": "" if detected else "Signal zu leise oder verrauscht (Lautstärke etwas erhöhen / näher ans Mikro).",
    }


def compute_room_correction(
    measurements: list[dict[str, Any]],
    role_map: dict[str, str] | None = None,
) -> dict[str, dict[str, Any]]:
    """Compute optimal per-speaker Acoustic Sync Delay, 5.0 Role-Aware Level Trim, and gentle Room Tilt Overlay."""
    valid = [m for m in measurements if m.get("ok")]
    if not valid:
        return {}

    roles = role_map or {}

    def _norm_role(sid: str) -> str:
        r = str(roles.get(sid, "")).lower()
        if r == "left":
            return "front_left"
        if r == "right":
            return "front_right"
        return r

    # 1. Delay alignment with gentle 4 ms Haas front-precedence lead when Front + Rear are both present:
    #    Front (FL/FC/FR) arrives ~4 ms before Rear (RL/RR) -> fuses seamlessly with zero echo while
    #    locking vocals firmly onto the front desk/monitor.
    has_front = any(_norm_role(m["speaker_id"]) in ("front_left", "front_right", "center") for m in valid)
    has_rear = any(_norm_role(m["speaker_id"]) in ("rear_left", "rear_right") for m in valid)
    haas_lead_ms = 4 if (has_front and has_rear) else 0

    arrivals = [float(m["arrival_ms"]) for m in valid]
    max_arrival = max(arrivals)

    # 2. Role-aware target SPL offsets (nearfield 5.0 Music & Video standard):
    #    Front L/R = 0.0 dB reference, Center = -1.0 dB vocal anchor, Rear L/R = -2.5 dB surround fill.
    role_offset_db = {
        "front_left": 0.0,
        "front_right": 0.0,
        "center": -1.0,
        "rear_left": -2.5,
        "rear_right": -2.5,
    }
    # Find reference ceiling so trims fit cleanly in 0.55..1.0 without pushing Rear louder than Front
    adj_spls = [
        float(m["spl_dbfs"]) - role_offset_db.get(_norm_role(m["speaker_id"]), 0.0)
        for m in valid
    ]
    ref_spl = min(adj_spls)

    recommendations: dict[str, dict[str, Any]] = {}
    for m in valid:
        sid = m["speaker_id"]
        role = _norm_role(sid)

        # Sync delay trim (clamped 0..900 ms so slow OR fast Bluetooth speakers like Echo Show 5 align cleanly with Cast!)
        raw_delta = max_arrival - float(m["arrival_ms"])
        if haas_lead_ms > 0 and role in ("front_left", "front_right", "center"):
            raw_delta = max(0.0, raw_delta - haas_lead_ms)
        delta_ms = max(0, min(900, int(round(raw_delta))))

        # Volume trim (0.55..1.0) preserving Front > Center > Rear balance at the listening position
        target_spl = ref_spl + role_offset_db.get(role, 0.0)
        gain_diff_db = target_spl - float(m["spl_dbfs"])
        trim = round(max(0.55, min(1.0, 10.0 ** (min(0.0, gain_diff_db) / 20.0))), 3)

        # Gentle room-acoustic overlay on top of the Hardware Auto-PEQ (clamped ±3.5 dB)
        bands = m.get("bands_rel_db") or {}
        meas_low = float(bands.get("low", 0.0))
        meas_high = float(bands.get("high", 0.0))

        target_low = 0.0 if role == "center" else 1.0
        target_high = 0.5 if role == "center" else (-1.0 if role in ("rear_left", "rear_right") else -0.5)

        room_low = round(max(-3.5, min(3.5, (target_low - meas_low) * 0.40)), 1)
        room_high = round(max(-3.5, min(3.5, (target_high - meas_high) * 0.40)), 1)

        recommendations[sid] = {
            "delay_ms": delta_ms,
            "trim": trim,
            "room_low_db": room_low,
            "room_high_db": room_high,
            "calibrated": True,
        }

    return recommendations


# ---------- Mobile Browser HTML Page for Smartphone Calibration Microphone ----------

SMARTPHONE_MIC_HTML = """<!DOCTYPE html>
<html lang="de">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no" />
  <title>NestCast Studio · Messmikrofon</title>
  <style>
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      min-height: 100vh;
      background: radial-gradient(circle at 50% 0%, #102a24, #0b0e13 55%);
      color: #f1f5f9;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      display: flex;
      align-items: center;
      justify-content: center;
      padding: 20px;
    }
    .card {
      width: 100%;
      max-width: 400px;
      background: rgba(18, 23, 33, 0.92);
      border: 1px solid rgba(255,255,255,0.1);
      border-radius: 18px;
      padding: 24px 20px;
      text-align: center;
      box-shadow: 0 20px 50px rgba(0,0,0,0.5);
    }
    h1 { font-size: 20px; margin-bottom: 6px; }
    .sub { font-size: 13px; color: #94a3b8; margin-bottom: 20px; line-height: 1.45; }
    .status {
      display: inline-flex; align-items: center; gap: 8px;
      padding: 6px 14px; border-radius: 999px;
      background: rgba(148,163,184,0.14); color: #cbd5e1;
      font-size: 12.5px; font-weight: 600; margin-bottom: 18px;
    }
    .status.live { background: rgba(16,185,129,0.18); color: #34d399; }
    .dot { width: 8px; height: 8px; border-radius: 50%; background: currentColor; }
    .meter-wrap {
      height: 16px; background: #090c10; border-radius: 999px;
      overflow: hidden; border: 1px solid rgba(255,255,255,0.08);
      margin: 14px 0 6px;
    }
    .meter-fill {
      height: 100%; width: 0%;
      background: linear-gradient(90deg, #10b981, #34d399 70%, #f59e0b 90%, #ef4444);
      transition: width 0.05s linear;
    }
    .db { font-family: monospace; font-size: 13px; color: #94a3b8; margin-bottom: 20px; }
    button {
      width: 100%; padding: 14px; border: none; border-radius: 12px;
      background: linear-gradient(135deg, #10b981, #059669);
      color: #03150f; font-size: 15px; font-weight: 700; cursor: pointer;
    }
    button.stop { background: linear-gradient(135deg, #ef4444, #dc2626); color: #fff; }
    .hint { margin-top: 16px; font-size: 12px; color: #64748b; line-height: 1.45; }
  </style>
</head>
<body>
  <div class="card">
    <h1>NestCast Messmikrofon</h1>
    <p class="sub">Lege das Smartphone genau auf deine Kopfposition. Alle Effekte (Echo-/Rauschunterdrückung) werden für präzise Akustik-Messung deaktiviert.</p>
    <div class="status" id="st"><span class="dot"></span><span id="stText">Bereit</span></div>
    <div class="meter-wrap"><div class="meter-fill" id="meter"></div></div>
    <div class="db" id="dbText">-90.0 dBFS</div>
    <button id="toggleBtn">Mikrofon verbinden</button>
    <p class="hint" id="hint">Während der Kalibrierung das Display eingeschaltet lassen.</p>
  </div>
  <script>
    let active = false, ws = null, ctx = null, stream = null, proc = null;
    const btn = document.getElementById("toggleBtn");
    const st = document.getElementById("st");
    const stText = document.getElementById("stText");
    const meter = document.getElementById("meter");
    const dbText = document.getElementById("dbText");

    function stopAll() {
      active = false;
      if (proc) { try { proc.disconnect(); } catch {} proc = null; }
      if (ctx) { try { ctx.close(); } catch {} ctx = null; }
      if (stream) { stream.getTracks().forEach(t => t.stop()); stream = null; }
      if (ws) { try { ws.close(); } catch {} ws = null; }
      btn.textContent = "Mikrofon verbinden";
      btn.classList.remove("stop");
      st.classList.remove("live");
      stText.textContent = "Getrennt";
      meter.style.width = "0%";
      dbText.textContent = "-90.0 dBFS";
    }

    btn.addEventListener("click", async () => {
      if (active) { stopAll(); return; }
      try {
        stream = await navigator.mediaDevices.getUserMedia({
          audio: {
            echoCancellation: false,
            noiseSuppression: false,
            autoGainControl: false,
            channelCount: 1,
            sampleRate: 48000,
          }
        });
        ctx = new (window.AudioContext || window.webkitAudioContext)({ sampleRate: 48000 });
        const sr = ctx.sampleRate;
        const proto = location.protocol === "https:" ? "wss:" : "ws:";
        ws = new WebSocket(`${proto}//${location.host}/cal-ws?sr=${sr}`);
        ws.binaryType = "arraybuffer";

        ws.onopen = () => {
          active = true;
          btn.textContent = "Mikrofon trennen";
          btn.classList.add("stop");
          st.classList.add("live");
          stText.textContent = `Verbunden (${Math.round(sr/1000)} kHz)`;

          const src = ctx.createMediaStreamSource(stream);
          proc = ctx.createScriptProcessor(2048, 1, 1);
          const zeroGain = ctx.createGain();
          zeroGain.gain.value = 0.0;
          proc.onaudioprocess = (ev) => {
            const out = ev.outputBuffer.getChannelData(0);
            out.fill(0);
            if (!active || !ws || ws.readyState !== 1) return;
            const ch = ev.inputBuffer.getChannelData(0);
            const i16 = new Int16Array(ch.length);
            let sum = 0;
            for (let i = 0; i < ch.length; i++) {
              const s = Math.max(-1, Math.min(1, ch[i]));
              sum += s * s;
              i16[i] = s < 0 ? s * 32768 : s * 32767;
            }
            ws.send(i16.buffer);
            const rms = Math.sqrt(sum / ch.length) + 1e-9;
            const db = Math.max(-90, 20 * Math.log10(rms));
            dbText.textContent = `${db.toFixed(1)} dBFS`;
            meter.style.width = `${Math.max(0, Math.min(100, ((db + 70) / 65) * 100))}%`;
          };
          src.connect(proc);
          proc.connect(zeroGain);
          zeroGain.connect(ctx.destination);
        };
        ws.onerror = () => { stText.textContent = "WebSocket-Fehler"; };
        ws.onclose = () => { if (active) stopAll(); };
      } catch (err) {
        stText.textContent = "Mikrofon abgelehnt: " + err.message;
        stopAll();
      }
    });
  </script>
</body>
</html>
"""
