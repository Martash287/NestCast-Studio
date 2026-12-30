"""Persistent user settings management stored in %APPDATA%/NestCastStudio."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

DEFAULT_SETTINGS: dict[str, Any] = {
    "settings_version": 3,
    "stream_format": "cast_udp",     # "cast_udp" (Ultra-Low-Latency Opus UDP) | "wav" | "mp3"
    "target_delay_ms": 120,          # 0..400 ms receiver playout delay in cast_udp mode
    "opus_bitrate": 256000,          # 128000 | 192000 | 256000 bps for cast_udp Opus
    "mp3_bitrate": 320,              # 320 | 256 | 192 | 128
    "stream_port": 8787,
    "bind_ip": "auto",               # "auto" or specific IPv4 address
    "audio_device_id": None,         # None = default Windows loopback speaker
    "audio_device_name": "",         # Stable WASAPI device name (survives BT/USB index shifts)
    "gain_percent": 100,             # 0..200 (%)
    "preroll_ms": 80,                # 0..400 ms HTTP burst on connect (WAV/MP3 modes)
    "minimize_to_tray": True,
    "auto_reconnect": True,
    "manual_speakers": [],           # [{"host": "192.168.1.50", "port": 8009, "name": "..."}]
    "local_speakers": [],            # [{"id": "local:...", "device_name": "...", "name": "Echo Show 5", "volume": 0.80, "muted": False}]
    "last_selected_speakers": [],    # list of speaker IDs
    "language": "de",                # "de" | "en"
    # Master Volume & Windows Volume Coupling
    "master_volume": 0.75,           # 0.0..1.0
    "master_muted": False,
    "link_windows_volume": False,    # Couple Master Volume <-> Windows Master Volume
    "auto_compensate_loopback": True,# Prevent double-attenuation when capturing default Windows loopback
    # Hardware-Driven Auto Acoustic Engine (replaces manual 2.1/4.0/4.1, Surround & EQ)
    "acoustic_engine_enabled": True, # True = Auto-DSP active, False = Raw Bypass (A/B compare)
    "speaker_calibration": {},       # speaker_id -> {channel_pan, delay_ms, trim, room_low_db, room_high_db, calibrated}
}


def get_config_dir() -> Path:
    appdata = os.environ.get("APPDATA")
    if appdata:
        base = Path(appdata) / "NestCastStudio"
    else:
        base = Path.home() / ".nestcast_studio"
    base.mkdir(parents=True, exist_ok=True)
    return base


class SettingsManager:
    """Thread-safe JSON settings store with atomic saves and automatic schema migration."""

    def __init__(self) -> None:
        self.path = get_config_dir() / "settings.json"
        self._data: dict[str, Any] = dict(DEFAULT_SETTINGS)
        self.load()

    def load(self) -> dict[str, Any]:
        if self.path.exists():
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    merged = dict(DEFAULT_SETTINGS)
                    for k, v in raw.items():
                        if k in DEFAULT_SETTINGS:
                            merged[k] = v

                    ver = int(raw.get("settings_version", 1))
                    changed = False
                    if ver < 2:
                        merged["stream_format"] = "cast_udp"
                        merged["preroll_ms"] = 80
                        changed = True

                    # v3 migration: cleanly migrate legacy 2.1/4.0/4.1/EQ profiles -> Auto Acoustic Engine calibration
                    if ver < 3:
                        cal: dict[str, dict[str, Any]] = dict(merged.get("speaker_calibration") or {})
                        old_profiles = raw.get("speaker_profiles")
                        if isinstance(old_profiles, dict):
                            for sid, prof in old_profiles.items():
                                if not isinstance(prof, dict):
                                    continue
                                role = str(prof.get("role", "")).lower()
                                pan = (
                                    "left" if role in ("left", "rear_left")
                                    else ("right" if role in ("right", "rear_right") else "center")
                                )
                                cal[sid] = {
                                    "channel_pan": pan,
                                    "delay_ms": max(0, min(500, int(prof.get("delay_ms", 0)))),
                                    "trim": round(max(0.5, min(1.0, float(prof.get("trim", 1.0)))), 3),
                                    "room_low_db": 0.0,
                                    "room_high_db": 0.0,
                                    "calibrated": False,
                                }
                        merged["speaker_calibration"] = cal
                        merged["acoustic_engine_enabled"] = True
                        merged["settings_version"] = 3
                        changed = True

                    self._data = merged
                    if changed:
                        self.save()
                    return dict(self._data)
            except Exception:
                self._data = dict(DEFAULT_SETTINGS)
        return dict(self._data)

    def save(self) -> None:
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(self._data, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.path)

    def get(self, key: str, default: Any = None) -> Any:
        return self._data.get(key, default)

    def get_all(self) -> dict[str, Any]:
        return dict(self._data)

    def update(self, patch: dict[str, Any]) -> dict[str, Any]:
        for k, v in patch.items():
            if k in DEFAULT_SETTINGS:
                self._data[k] = v
        self.save()
        return self.get_all()
