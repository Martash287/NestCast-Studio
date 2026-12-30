"""Hardware-Driven Real-Time Auto Acoustic DSP Engine for NestCast Studio.

Replaces manual 2.1 / 4.0 / 4.1 / Surround / 3-band EQ controls with an automated,
physics-based DSP pipeline tailored to the exact measured transducer & enclosure specs
of every connected speaker (Google Home Mini, Nest Mini, Nest Audio, Echo Show 5, etc.):

1. Phase-Coherent Multi-Driver Bass Coupling + Natural Stereo Matrix (LR4 @ 160 Hz):
   - All active speakers sum mono bass coherently in phase below 160 Hz, combining their
     radiating piston area (e.g. 4× 40 mm + 42 mm = ~64 cm² ≈ 90 mm woofer equivalent).
   - Above 160 Hz, natural stereo distribution (82%/18% crossfed L/R + Center) preserves
     wide imaging without hollow single-channel gaps or phasey Hafler cancellation.
2. ATSR Psychoacoustic Virtual Bass (Oo, Gan & Lim, IEEE ICASSP 2010; Larsen & Aarts):
   - Extracts inaudible sub-bass (34–96 Hz) BEFORE the excursion HPF, synthesizes musical
     2nd & 3rd harmonics via smooth Arc-Tangent Square Root (ATSR) waveshaping gated by
     signal RMS envelope (zero noise-floor hiss), and blends strictly into the driver's
     clean high-efficiency mid-bass band (100–255 Hz).
3. 4th-Order Butterworth Subsonic Excursion Protection HPF (24 dB/oct):
   - Strips sub-F3 frequencies that waste voice-coil Xmax, cause vocal intermodulation
     distortion (IMD), and trigger internal hardware brickwall limiters.
4. Hardware-Matched Multi-Band Parametric Auto-PEQ + Multi-Driver Coupling Compensation
   + ISO 226:2003 Dynamic Equal-Loudness + Optional Smartphone Room Calibration Overlay:
   - Single float64 SOS biquad cascade with click-free 10 ms crossfade on parameter changes.
   - Automatically compensates for multi-speaker room coupling (-1.15 * log2(N) dB @ 260 Hz)
     and adapts tonal balance dynamically to Master Volume (fuller at low volume, protected at high).
5. Transparent Anti-Limiter Soft-Knee Dynamics & Peak Ceiling:
   - Holds output strictly below each speaker's built-in Class-D DRC threshold (-1.6 dBFS)
     so vocals never duck or pump on heavy bass hits.
6. Automatic Millisecond Time-Alignment (Bluetooth <-> Wi-Fi Cast Sync + Room Calibration).
"""

from __future__ import annotations

import math
import threading
from dataclasses import dataclass
from typing import Any

import numpy as np
from scipy import signal

from .speaker_db import PeqBand, SpeakerHardwareProfile, get_hardware_profile

SAMPLE_RATE = 48000
MAX_DELAY_MS = 950
MAX_USER_DELAY_MS = 900
MAX_DELAY_SAMPLES = int(SAMPLE_RATE * MAX_DELAY_MS / 1000) + 64
BASS_COUPLING_HZ = 160.0


VALID_CHANNEL_ROLES = ("front_left", "front_right", "center", "rear_left", "rear_right")


def normalize_channel_role(pan: str) -> str:
    p = str(pan or "").strip().lower()
    if p == "left":
        return "front_left"
    if p == "right":
        return "front_right"
    if p in VALID_CHANNEL_ROLES:
        return p
    return "center"


@dataclass
class AcousticEngineConfig:
    enabled: bool = True                       # False = pure raw bypass (for instant A/B comparison)
    profile_key: str = "google_home_mini_1"    # Auto-detected hardware key from speaker_db
    channel_pan: str = "center"                # "front_left" | "front_right" | "center" | "rear_left" | "rear_right"
    active_speaker_count: int = 1              # Drives multi-driver coupling compensation
    master_volume: float = 0.75                # 0.0..1.0 drives ISO 226 dynamic loudness & high-vol guard
    sync_delay_ms: int = 0                     # 0..500 ms auto-sync / room-calibration delay
    room_low_db: float = 0.0                   # -4.5..+4.5 dB measured room low tilt (optional calibration)
    room_high_db: float = 0.0                  # -4.5..+4.5 dB measured room high tilt (optional calibration)

    def to_dict(self) -> dict[str, Any]:
        return {
            "enabled": bool(self.enabled),
            "profile_key": str(self.profile_key),
            "channel_pan": normalize_channel_role(self.channel_pan),
            "active_speaker_count": max(1, int(self.active_speaker_count)),
            "master_volume": round(max(0.0, min(1.0, float(self.master_volume))), 3),
            "sync_delay_ms": max(0, min(MAX_USER_DELAY_MS, int(self.sync_delay_ms))),
            "room_low_db": round(max(-4.5, min(4.5, float(self.room_low_db))), 1),
            "room_high_db": round(max(-4.5, min(4.5, float(self.room_high_db))), 1),
        }


def compute_iso226_loudness(master_volume: float) -> tuple[float, float, float]:
    """Compute ISO 226-inspired dynamic loudness compensation & high-volume excursion guard.

    Returns (bass_boost_db, treble_boost_db, hpf_shift_hz):
    - At quiet desk levels (15–55%): adds natural low-mid warmth & treble presence.
    - At reference levels (~75–82%): flat (0 dB).
    - Above 85%: gently raises subsonic HPF (+0..+8 Hz) to keep 40–42 mm cones linear.
    """
    v = max(0.05, min(1.0, float(master_volume)))
    if v < 0.78:
        # Smooth perceptual curve (stronger below 50%, tapers smoothly to 0 at 78%)
        t = max(0.0, min(1.0, (0.78 - v) / 0.58))
        bass_db = round(3.2 * (t ** 1.25), 2)
        treble_db = round(1.6 * (t ** 1.25), 2)
        hpf_shift = 0.0
    else:
        bass_db = 0.0
        treble_db = 0.0
        hi_t = max(0.0, min(1.0, (v - 0.80) / 0.20))
        hpf_shift = round(8.0 * hi_t, 1)
    return bass_db, treble_db, hpf_shift


def compute_coupling_compensation_db(active_speaker_count: int) -> float:
    """Multi-driver in-room low-mid acoustic coupling compensation (260 Hz).

    Coherent low-mid waves sum at +6 dB/doubling while directional highs sum near +3 dB/doubling.
    Compensating gently keeps 4–5 simultaneous compact speakers clear and non-boomy.
    """
    n = max(1, int(active_speaker_count))
    if n <= 1:
        return 0.0
    return round(-min(3.5, 1.15 * math.log2(n)), 2)


def _rbj_low_shelf(f0: float, gain_db: float, slope: float = 0.80, fs: int = SAMPLE_RATE) -> np.ndarray:
    if abs(gain_db) < 0.05:
        return np.array([[1.0, 0.0, 0.0, 1.0, 0.0, 0.0]], dtype=np.float64)
    A = 10.0 ** (gain_db / 40.0)
    w0 = 2.0 * math.pi * f0 / fs
    cos_w0 = math.cos(w0)
    sin_w0 = math.sin(w0)
    alpha = (sin_w0 / 2.0) * math.sqrt(max(0.0, (A + 1.0 / A) * (1.0 / slope - 1.0) + 2.0))
    two_sqrt_a_alpha = 2.0 * math.sqrt(A) * alpha

    b0 = A * ((A + 1.0) - (A - 1.0) * cos_w0 + two_sqrt_a_alpha)
    b1 = 2.0 * A * ((A - 1.0) - (A + 1.0) * cos_w0)
    b2 = A * ((A + 1.0) - (A - 1.0) * cos_w0 - two_sqrt_a_alpha)
    a0 = (A + 1.0) + (A - 1.0) * cos_w0 + two_sqrt_a_alpha
    a1 = -2.0 * ((A - 1.0) + (A + 1.0) * cos_w0)
    a2 = (A + 1.0) + (A - 1.0) * cos_w0 - two_sqrt_a_alpha
    return np.array([[b0 / a0, b1 / a0, b2 / a0, 1.0, a1 / a0, a2 / a0]], dtype=np.float64)


def _rbj_peaking(f0: float, gain_db: float, q: float = 1.0, fs: int = SAMPLE_RATE) -> np.ndarray:
    if abs(gain_db) < 0.05:
        return np.array([[1.0, 0.0, 0.0, 1.0, 0.0, 0.0]], dtype=np.float64)
    A = 10.0 ** (gain_db / 40.0)
    w0 = 2.0 * math.pi * f0 / fs
    cos_w0 = math.cos(w0)
    sin_w0 = math.sin(w0)
    alpha = sin_w0 / (2.0 * max(0.2, q))

    b0 = 1.0 + alpha * A
    b1 = -2.0 * cos_w0
    b2 = 1.0 - alpha * A
    a0 = 1.0 + alpha / A
    a1 = -2.0 * cos_w0
    a2 = 1.0 - alpha / A
    return np.array([[b0 / a0, b1 / a0, b2 / a0, 1.0, a1 / a0, a2 / a0]], dtype=np.float64)


def _rbj_high_shelf(f0: float, gain_db: float, slope: float = 0.80, fs: int = SAMPLE_RATE) -> np.ndarray:
    if abs(gain_db) < 0.05:
        return np.array([[1.0, 0.0, 0.0, 1.0, 0.0, 0.0]], dtype=np.float64)
    A = 10.0 ** (gain_db / 40.0)
    w0 = 2.0 * math.pi * f0 / fs
    cos_w0 = math.cos(w0)
    sin_w0 = math.sin(w0)
    alpha = (sin_w0 / 2.0) * math.sqrt(max(0.0, (A + 1.0 / A) * (1.0 / slope - 1.0) + 2.0))
    two_sqrt_a_alpha = 2.0 * math.sqrt(A) * alpha

    b0 = A * ((A + 1.0) + (A - 1.0) * cos_w0 + two_sqrt_a_alpha)
    b1 = -2.0 * A * ((A - 1.0) + (A + 1.0) * cos_w0)
    b2 = A * ((A + 1.0) + (A - 1.0) * cos_w0 - two_sqrt_a_alpha)
    a0 = (A + 1.0) - (A - 1.0) * cos_w0 + two_sqrt_a_alpha
    a1 = 2.0 * ((A - 1.0) - (A + 1.0) * cos_w0)
    a2 = (A + 1.0) - (A - 1.0) * cos_w0 - two_sqrt_a_alpha
    return np.array([[b0 / a0, b1 / a0, b2 / a0, 1.0, a1 / a0, a2 / a0]], dtype=np.float64)


def _linkwitz_riley_4(cutoff_hz: float, btype: str, fs: int = SAMPLE_RATE) -> np.ndarray:
    bw2 = signal.butter(2, cutoff_hz, btype=btype, fs=fs, output="sos")
    return np.vstack((bw2, bw2))


def _band_to_sos(b: PeqBand) -> np.ndarray:
    if b.btype == "low_shelf":
        return _rbj_low_shelf(b.freq_hz, b.gain_db, slope=b.q)
    if b.btype == "high_shelf":
        return _rbj_high_shelf(b.freq_hz, b.gain_db, slope=b.q)
    return _rbj_peaking(b.freq_hz, b.gain_db, q=b.q)


class AcousticDspProcessor:
    """Stateful, click-free real-time Acoustic Engine DSP chain for one physical speaker."""

    def __init__(self, cfg: AcousticEngineConfig | None = None) -> None:
        self._lock = threading.Lock()
        self._cfg = cfg or AcousticEngineConfig()
        self._profile: SpeakerHardwareProfile = get_hardware_profile(self._cfg.profile_key)

        # Phase-matched LR4 bass-coupling splitter @ 160 Hz (mono bass + directional stereo above 160 Hz)
        self._coup_lpf_sos = _linkwitz_riley_4(BASS_COUPLING_HZ, "lowpass")
        self._coup_hpf_sos = _linkwitz_riley_4(BASS_COUPLING_HZ, "highpass")
        self._coup_lpf_zi = np.zeros((self._coup_lpf_sos.shape[0], 2), dtype=np.float64)
        self._coup_hpf_zi = np.zeros((self._coup_hpf_sos.shape[0], 2), dtype=np.float64)

        # ATSR Virtual Bass filter states
        self._vb_in_sos: np.ndarray | None = None
        self._vb_in_zi: np.ndarray | None = None
        self._vb_out_sos: np.ndarray | None = None
        self._vb_out_zi: np.ndarray | None = None
        self._vb_env: float = 0.0

        # Main Excursion-HPF + Hardware Auto-PEQ + Coupling + ISO-226 Loudness + Room Overlay cascade
        self._main_sos: np.ndarray | None = None
        self._main_zi: np.ndarray | None = None
        self._prev_sos: np.ndarray | None = None
        self._prev_zi: np.ndarray | None = None
        self._crossfade_pending = False

        # Headroom & anti-limiter dynamic envelope
        self._pre_gain: float = 0.80
        self._limiter_ceiling: float = 0.83
        self._lim_gain: float = 1.0

        # Auto-sync acoustic delay ring buffer (0..550 ms)
        self._delay_buf = np.zeros((MAX_DELAY_SAMPLES, 2), dtype=np.float32)
        self._delay_write_pos = 0

        # Live telemetry for UI Acoustic Engine strip
        self._telem_gr_db: float = 0.0
        self._telem_vb_level: float = 0.0
        self._telem_loudness_db: float = 0.0
        self._telem_coupling_db: float = 0.0

        self._rebuild_filters(initial=True)

    @property
    def config(self) -> AcousticEngineConfig:
        with self._lock:
            return AcousticEngineConfig(**self._cfg.to_dict())

    def get_telemetry(self) -> dict[str, Any]:
        with self._lock:
            return {
                "enabled": self._cfg.enabled,
                "profile_key": self._profile.key,
                "limiter_gr_db": round(self._telem_gr_db, 1),
                "vb_activity": round(self._telem_vb_level, 3),
                "loudness_db": round(self._telem_loudness_db, 1),
                "coupling_db": round(self._telem_coupling_db, 1),
            }

    def update_config(self, cfg: AcousticEngineConfig) -> None:
        with self._lock:
            old = self._cfg
            self._cfg = cfg
            self._profile = get_hardware_profile(cfg.profile_key)
            rebuild = (
                old.enabled != cfg.enabled
                or old.profile_key != cfg.profile_key
                or normalize_channel_role(old.channel_pan) != normalize_channel_role(cfg.channel_pan)
                or old.active_speaker_count != cfg.active_speaker_count
                or abs(old.master_volume - cfg.master_volume) >= 0.02
                or abs(old.room_low_db - cfg.room_low_db) >= 0.05
                or abs(old.room_high_db - cfg.room_high_db) >= 0.05
            )
            if rebuild:
                self._rebuild_filters(initial=False)

    def _rebuild_filters(self, initial: bool = False) -> None:
        prof = self._profile
        cfg = self._cfg

        loud_bass_db, loud_treble_db, hpf_shift_hz = compute_iso226_loudness(cfg.master_volume)
        coupling_db = compute_coupling_compensation_db(cfg.active_speaker_count)
        self._telem_loudness_db = loud_bass_db
        self._telem_coupling_db = coupling_db

        role = normalize_channel_role(cfg.channel_pan)
        is_dedicated_center = role == "center" and cfg.active_speaker_count >= 3
        is_rear = role in ("rear_left", "rear_right") and cfg.active_speaker_count >= 3
        is_front_lr = role in ("front_left", "front_right") and cfg.active_speaker_count >= 2

        # 1. Subsonic Excursion-Protection HPF (24 dB/oct Butterworth)
        # Dedicated Center channel (e.g., Echo Show 5 under monitor) gets a cleaner 108 Hz HPF so
        # its 42 mm driver & 4 W amp focus 100% on distortion-free dialogue & vocals while the
        # 4 coupled surround/front speakers provide coherent room bass.
        base_hpf = max(prof.excursion_hpf_hz, 108.0) if is_dedicated_center else prof.excursion_hpf_hz
        eff_hpf = min(130.0, base_hpf + hpf_shift_hz)
        sections: list[np.ndarray] = [
            signal.butter(4, eff_hpf, btype="highpass", fs=SAMPLE_RATE, output="sos")
        ]

        # 2. Hardware-Specific Parametric Inverse Correction (from teardowns & acoustic labs)
        for band in prof.peq_bands:
            sections.append(_band_to_sos(band))

        # 2b. Position-Aware 5.0 Nearfield Room Voicing (Videos & Music)
        if is_dedicated_center:
            # Under-monitor cavity de-mud + crisp vocal/dialogue presence & air behind display baffle
            sections.append(_rbj_peaking(310.0, -3.0, q=1.4))
            sections.append(_rbj_peaking(2800.0, +2.2, q=1.1))
            sections.append(_rbj_high_shelf(7500.0, +1.5, slope=0.80))
        elif is_front_lr:
            # Desk-surface boundary bounce de-mud for clean stereo imaging
            sections.append(_rbj_peaking(280.0, -1.5, q=1.3))
        elif is_rear:
            # Rear sofa / sloped-wall de-emphasis on dry vocal range so dialogue stays locked on the monitor
            # while preserving warm low-mid coupling and spacious music/video ambience from behind
            sections.append(_rbj_peaking(2400.0, -2.2, q=1.0))
            sections.append(_rbj_high_shelf(6500.0, -1.8, slope=0.80))

        # 3. Multi-Speaker Room-Coupling De-Congestion (when 2+ speakers play simultaneously)
        if abs(coupling_db) >= 0.1 and not is_dedicated_center:
            sections.append(_rbj_peaking(260.0, coupling_db, q=0.85))

        # 4. ISO 226:2003 Volume-Adaptive Loudness Contour
        if loud_bass_db >= 0.1 and not is_dedicated_center:
            # Placed right in the driver's clean upper-bass band (above excursion HPF!)
            loud_f = max(eff_hpf * 1.35, 118.0)
            sections.append(_rbj_peaking(loud_f, loud_bass_db, q=0.95))
        if loud_treble_db >= 0.1 and not is_rear:
            sections.append(_rbj_high_shelf(9500.0, loud_treble_db, slope=0.80))

        # 5. Optional Smartphone Room-Calibration Overlay (damped ±4.5 dB)
        if abs(cfg.room_low_db) >= 0.1:
            sections.append(_rbj_peaking(max(eff_hpf * 1.4, 130.0), cfg.room_low_db, q=0.95))
        if abs(cfg.room_high_db) >= 0.1:
            sections.append(_rbj_high_shelf(7500.0, cfg.room_high_db, slope=0.80))

        new_sos = np.vstack(sections)
        new_zi = np.zeros((new_sos.shape[0], 2), dtype=np.float64)

        # Normalize midband reference gain (~500 Hz - 3 kHz) so Auto-DSP has crisp studio loudness
        # comparable to Bypass without sounding quiet, while leaving safe headroom for Anti-Limiter.
        ref_freqs = np.array([500.0, 800.0, 1200.0, 2000.0, 3000.0])
        _, h_ref = signal.sosfreqz(new_sos, worN=ref_freqs, fs=SAMPLE_RATE)
        mid_avg_db = float(20.0 * np.log10(np.mean(np.abs(h_ref)) + 1e-12))
        # Target -1.0 dB nominal reference level (clamped so we never over-amplify)
        makeup_db = max(-3.5, min(2.0, -1.0 - mid_avg_db))
        self._pre_gain = float(10.0 ** (makeup_db / 20.0))

        # Anti-limiter ceiling (slightly tighter at extreme >85% volume)
        ceil_dbfs = prof.limiter_ceiling_dbfs - (0.4 if cfg.master_volume > 0.85 else 0.0)
        self._limiter_ceiling = float(10.0 ** (ceil_dbfs / 20.0))

        # Rebuild ATSR Virtual Bass filter pair only on initial load or profile change
        if initial or self._vb_in_sos is None or prof.key != getattr(self, "_vb_built_for", ""):
            self._vb_in_sos = signal.butter(
                2, [prof.vb_low_hz, prof.vb_high_hz], btype="bandpass", fs=SAMPLE_RATE, output="sos"
            )
            self._vb_in_zi = np.zeros((self._vb_in_sos.shape[0], 2), dtype=np.float64)
            self._vb_out_sos = signal.butter(
                2, [prof.vb_harm_low_hz, prof.vb_harm_high_hz], btype="bandpass", fs=SAMPLE_RATE, output="sos"
            )
            self._vb_out_zi = np.zeros((self._vb_out_sos.shape[0], 2), dtype=np.float64)
            self._vb_built_for = prof.key

        if not initial and self._main_sos is not None:
            self._prev_sos = self._main_sos
            self._prev_zi = self._main_zi
            self._crossfade_pending = True

        self._main_sos = new_sos
        self._main_zi = new_zi

    def is_identity(self) -> bool:
        with self._lock:
            return (not self._cfg.enabled) and self._cfg.sync_delay_ms == 0

    def _apply_delay(self, stereo: np.ndarray, delay_ms: int) -> np.ndarray:
        delay_samples = int(round(delay_ms * SAMPLE_RATE / 1000.0))
        if delay_samples <= 0:
            return stereo

        n = stereo.shape[0]
        buf = self._delay_buf
        buf_len = buf.shape[0]
        wpos = self._delay_write_pos

        end = wpos + n
        if end <= buf_len:
            buf[wpos:end] = stereo
        else:
            first = buf_len - wpos
            buf[wpos:] = stereo[:first]
            buf[: n - first] = stereo[first:]

        rpos = (wpos - delay_samples) % buf_len
        rend = rpos + n
        if rend <= buf_len:
            out = buf[rpos:rend].copy()
        else:
            first = buf_len - rpos
            out = np.vstack((buf[rpos:], buf[: n - first]))

        self._delay_write_pos = end % buf_len
        return out

    def _apply_atsr_virtual_bass(self, mono_64: np.ndarray, prof: SpeakerHardwareProfile, master_vol: float) -> np.ndarray:
        """Synthesize psychoacoustic 2nd/3rd harmonics from sub-bass using ATSR NLD."""
        if prof.vb_mix <= 0.005 or self._vb_in_sos is None or self._vb_out_sos is None:
            self._telem_vb_level *= 0.85
            return np.zeros_like(mono_64)

        sub, self._vb_in_zi = signal.sosfilt(self._vb_in_sos, mono_64, zi=self._vb_in_zi)

        # Smooth block RMS envelope prevents noise-floor modulation and keeps distortion musical
        block_rms = float(np.sqrt(np.mean(sub * sub)))
        if block_rms > self._vb_env:
            self._vb_env = 0.55 * self._vb_env + 0.45 * block_rms
        else:
            self._vb_env = 0.88 * self._vb_env + 0.12 * block_rms

        if self._vb_env < 1e-4:
            self._telem_vb_level *= 0.85
            return np.zeros_like(mono_64)

        # Pure-harmonic ATSR NLD (Oo, Gan & Lim 2010, linear fundamental removed so ONLY 2nd/3rd harmonics remain):
        #   Even term (2nd harmonic): -(sqrt(1 + u^2) - 1)
        #   Odd term  (3rd harmonic): 1.6 * (atan(u) - u)  [gentle, warm, non-buzzy]
        norm_scale = prof.vb_drive / (self._vb_env + 0.08)
        u = np.clip(sub * norm_scale, -2.6, 2.6)
        y_even = -(np.sqrt(1.0 + u * u) - 1.0)
        y_odd = 1.15 * (np.arctan(u) - u)
        y_nld = y_even + 1.25 * y_odd

        # Re-scale dynamically by sub-bass envelope (preserves real punch & micro-dynamics, zero noise-floor hiss)
        y_scaled = y_nld * (self._vb_env * 2.4)

        # Strict bandpass to driver's clean high-efficiency mid-bass zone (strips DC + sub-F3 + harsh highs)
        harmonics, self._vb_out_zi = signal.sosfilt(self._vb_out_sos, y_scaled, zi=self._vb_out_zi)

        # Gently taper harmonic blend above 85% master volume for effortless high-SPL clarity
        vol_factor = 1.0 if master_vol <= 0.82 else max(0.65, 1.0 - (master_vol - 0.82) * 1.8)
        out = harmonics * (prof.vb_mix * vol_factor)

        vb_rms = float(np.sqrt(np.mean(out * out)))
        self._telem_vb_level = max(min(1.0, vb_rms * 5.0), self._telem_vb_level * 0.82)
        return out

    def _apply_anti_limiter(self, mono_32: np.ndarray) -> np.ndarray:
        """Transparent soft-knee anti-limiter keeping peaks strictly below hardware DRC threshold."""
        ceiling = self._limiter_ceiling
        block_peak = float(np.max(np.abs(mono_32))) if mono_32.size else 0.0

        if block_peak > ceiling:
            target_gain = ceiling / (block_peak + 1e-9)
        else:
            target_gain = 1.0

        # Smooth block-level gain envelope (fast attack, smooth musical release ~65 ms)
        prev_gain = self._lim_gain
        if target_gain < prev_gain:
            next_gain = 0.20 * prev_gain + 0.80 * target_gain
        else:
            next_gain = 0.84 * prev_gain + 0.16 * target_gain
        self._lim_gain = next_gain

        # Interpolate gain linearly across the 10 ms block to guarantee zero zipper noise
        if abs(prev_gain - next_gain) > 1e-4 or next_gain < 0.999:
            gain_ramp = np.linspace(prev_gain, next_gain, mono_32.shape[0], dtype=np.float32)
            out = mono_32 * gain_ramp
        else:
            out = mono_32

        # Final micro soft-saturation safety cap at exact ceiling
        peak_after = float(np.max(np.abs(out))) if out.size else 0.0
        if peak_after > ceiling:
            out = (ceiling * np.tanh(out / ceiling)).astype(np.float32)

        eff_gr = min(next_gain, ceiling / peak_after if peak_after > ceiling else 1.0)
        gr_db = 20.0 * math.log10(max(0.05, eff_gr))
        self._telem_gr_db = min(0.0, 0.5 * self._telem_gr_db + 0.5 * gr_db)
        return out

    def process(self, stereo_in: np.ndarray, rear_discrete: np.ndarray | None = None) -> np.ndarray:
        """Process a (N, 2) float32 48 kHz block through the Auto Acoustic Engine."""
        del rear_discrete  # Unused: legacy surround modes removed in favor of phase-coherent acoustic engine
        with self._lock:
            cfg = self._cfg
            delay_ms = min(MAX_DELAY_MS - 5, cfg.sync_delay_ms)

            # Raw Bypass mode (only preserves auto-sync delay so A/B comparison stays in sync!)
            if not cfg.enabled:
                self._telem_gr_db *= 0.8
                self._telem_vb_level *= 0.8
                out = stereo_in.astype(np.float32, copy=False)
                return self._apply_delay(out, delay_ms) if delay_ms > 0 else out

            prof = self._profile
            role = normalize_channel_role(cfg.channel_pan)
            is_dedicated_center = role == "center" and cfg.active_speaker_count >= 3
            mono_64 = ((stereo_in[:, 0] + stereo_in[:, 1]) * 0.5).astype(np.float64)

            # 1. Phase-Coherent Multi-Driver Bass Coupling (<160 Hz) + True 5.0 Nearfield Matrix (>160 Hz)
            if cfg.active_speaker_count >= 2 and role in ("front_left", "front_right", "rear_left", "rear_right"):
                if role == "front_left":
                    dir_64 = (0.88 * stereo_in[:, 0] + 0.12 * stereo_in[:, 1]).astype(np.float64)
                elif role == "front_right":
                    dir_64 = (0.12 * stereo_in[:, 0] + 0.88 * stereo_in[:, 1]).astype(np.float64)
                elif role == "rear_left":
                    # Ambient stereo fill: preserves wide L/R music & reverb while naturally attenuating
                    # dry center-panned dialogue behind the listener (~-4.5 dB) so voices stay on the monitor.
                    dir_64 = (0.84 * stereo_in[:, 0] - 0.24 * stereo_in[:, 1]).astype(np.float64)
                else:  # rear_right
                    dir_64 = (0.84 * stereo_in[:, 1] - 0.24 * stereo_in[:, 0]).astype(np.float64)
                low_coupled, self._coup_lpf_zi = signal.sosfilt(self._coup_lpf_sos, mono_64, zi=self._coup_lpf_zi)
                hi_stereo, self._coup_hpf_zi = signal.sosfilt(self._coup_hpf_sos, dir_64, zi=self._coup_hpf_zi)
                work_64 = low_coupled + hi_stereo
            else:
                work_64 = mono_64

            # 2. ATSR Psychoacoustic Virtual Bass (extracted BEFORE excursion HPF!)
            # Dedicated Center speaker scales Virtual Bass down to 20% so it focuses on vocal clarity
            # while the 4 coupled L/R + Rear speakers deliver clean room bass.
            vb_harmonics = self._apply_atsr_virtual_bass(mono_64, prof, cfg.master_volume)
            if is_dedicated_center:
                vb_harmonics = vb_harmonics * 0.20

            # 3. Main Excursion-HPF + Hardware Auto-PEQ + Multi-Speaker Coupling + ISO-226 Loudness + Room Overlay
            assert self._main_sos is not None and self._main_zi is not None
            main_out, self._main_zi = signal.sosfilt(self._main_sos, work_64, zi=self._main_zi)

            if self._crossfade_pending:
                if self._prev_sos is not None and self._prev_zi is not None:
                    prev_out, _ = signal.sosfilt(self._prev_sos, work_64, zi=self._prev_zi)
                else:
                    prev_out = work_64
                fade = np.linspace(0.0, 1.0, main_out.shape[0], dtype=np.float64)
                main_out = prev_out * (1.0 - fade) + main_out * fade
                self._prev_sos = None
                self._prev_zi = None
                self._crossfade_pending = False

            # Combine excursion-protected corrected main signal + ATSR virtual bass harmonics
            combined_32 = ((main_out + vb_harmonics) * self._pre_gain).astype(np.float32)

            # 4. Transparent Anti-Limiter protecting built-in Google/Echo hardware DRC
            limited_32 = self._apply_anti_limiter(combined_32)

            # Dual-mono stereo frame for Cast Opus / Bluetooth WASAPI transport
            out_stereo = np.column_stack((limited_32, limited_32))

            # 5. Automatic acoustic sync delay alignment
            if delay_ms > 0:
                out_stereo = self._apply_delay(out_stereo, delay_ms)

            return out_stereo
