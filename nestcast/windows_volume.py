"""Bidirectional Windows Master Volume synchronization via WASAPI IAudioEndpointVolume (pycaw)."""

from __future__ import annotations

import logging
import sys
import threading
import time
from typing import Any, Callable

logger = logging.getLogger("nestcast.winvol")


class WindowsVolumeSync:
    """Monitors and optionally controls the Windows default playback Master Volume."""

    def __init__(
        self,
        on_change: Callable[[float, bool, float], None] | None = None,
    ) -> None:
        self._on_change = on_change
        self._lock = threading.RLock()
        self._running = False
        self._enabled = False
        self._thread: threading.Thread | None = None

        self._available = sys.platform == "win32"
        self._volume = 1.0
        self._volume_db = 0.0
        self._muted = False
        self._device_name = ""
        self._last_write_ts = 0.0

        # Pending outbound writes executed on the COM-initialized worker thread
        self._pending_volume: float | None = None
        self._pending_mute: bool | None = None
        self._wake = threading.Event()

    def start(self, enabled: bool = False) -> None:
        with self._lock:
            self._enabled = bool(enabled)
            if self._running or not self._available:
                return
            self._running = True
        self._thread = threading.Thread(
            target=self._loop,
            name="NestCast-WinVolSync",
            daemon=True,
        )
        self._thread.start()

    def set_enabled(self, enabled: bool) -> None:
        with self._lock:
            self._enabled = bool(enabled)
        self._wake.set()

    def is_enabled(self) -> bool:
        with self._lock:
            return self._enabled

    def get_state(self) -> dict[str, Any]:
        with self._lock:
            return {
                "available": self._available,
                "enabled": self._enabled,
                "volume": round(self._volume, 3),
                "volume_db": round(self._volume_db, 2),
                "muted": self._muted,
                "device_name": self._device_name,
            }

    def set_windows_volume(self, volume: float) -> None:
        vol = max(0.0, min(1.0, float(volume)))
        with self._lock:
            self._pending_volume = vol
            self._volume = vol
            self._last_write_ts = time.monotonic()
        self._wake.set()

    def set_windows_muted(self, muted: bool) -> None:
        with self._lock:
            self._pending_mute = bool(muted)
            self._muted = bool(muted)
            self._last_write_ts = time.monotonic()
        self._wake.set()

    def get_loopback_compensation_gain(self) -> float:
        """Linear gain boost to cancel Windows endpoint attenuation when capturing default loopback."""
        with self._lock:
            if not self._enabled or self._muted:
                return 1.0
            db = self._volume_db
        if db >= -0.2:
            return 1.0
        # Cap compensation at +26 dB (~20x) to avoid amplifying silence noise floor at near-0% volume
        clamped_db = max(-26.0, db)
        return float(10.0 ** (-clamped_db / 20.0))

    def stop(self) -> None:
        with self._lock:
            self._running = False
        self._wake.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.5)

    def _loop(self) -> None:
        try:
            import comtypes
            from pycaw.pycaw import AudioUtilities

            comtypes.CoInitialize()
        except Exception as exc:
            logger.warning("pycaw unavailable: %s", exc)
            with self._lock:
                self._available = False
                self._running = False
            return

        ep = None
        last_device_refresh = 0.0
        last_reported_vol: float | None = None
        last_reported_mute: bool | None = None

        try:
            while self._running:
                now = time.monotonic()

                # Refresh default playback device every ~1.5s so device switching is handled smoothly
                if ep is None or (now - last_device_refresh) > 1.5:
                    try:
                        dev = AudioUtilities.GetSpeakers()
                        ep = dev.EndpointVolume
                        with self._lock:
                            self._device_name = str(getattr(dev, "FriendlyName", "") or "")
                        last_device_refresh = now
                    except Exception:
                        ep = None
                        self._wake.wait(0.5)
                        self._wake.clear()
                        continue

                # 1. Flush any outbound volume/mute writes from UI -> Windows
                with self._lock:
                    p_vol = self._pending_volume
                    p_mute = self._pending_mute
                    self._pending_volume = None
                    self._pending_mute = None

                if p_vol is not None:
                    try:
                        ep.SetMasterVolumeLevelScalar(float(p_vol), None)
                        last_reported_vol = float(p_vol)
                    except Exception:
                        ep = None
                if p_mute is not None and ep is not None:
                    try:
                        ep.SetMute(1 if p_mute else 0, None)
                        last_reported_mute = bool(p_mute)
                    except Exception:
                        ep = None

                # 2. Read current Windows Master Volume & Mute
                if ep is not None:
                    try:
                        cur_vol = float(ep.GetMasterVolumeLevelScalar())
                        cur_db = float(ep.GetMasterVolumeLevel())
                        cur_mute = bool(ep.GetMute())
                    except Exception:
                        ep = None
                        continue

                    with self._lock:
                        self._volume = cur_vol
                        self._volume_db = cur_db
                        self._muted = cur_mute
                        enabled = self._enabled
                        within_echo = (time.monotonic() - self._last_write_ts) < 0.35

                    changed = (
                        last_reported_vol is None
                        or abs(cur_vol - last_reported_vol) >= 0.008
                        or cur_mute != last_reported_mute
                    )

                    if changed:
                        first_read = last_reported_vol is None
                        last_reported_vol = cur_vol
                        last_reported_mute = cur_mute
                        if enabled and not within_echo and not first_read and self._on_change:
                            try:
                                self._on_change(cur_vol, cur_mute, cur_db)
                            except Exception:
                                pass

                # Poll faster when linked, slower when idle
                interval = 0.08 if self._enabled else 0.45
                self._wake.wait(interval)
                self._wake.clear()
        finally:
            try:
                comtypes.CoUninitialize()
            except Exception:
                pass
