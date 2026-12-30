"""Google Nest / Chromecast discovery, persistent Cast connections, volume sync & streaming."""

from __future__ import annotations

import logging
import socket
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable

import pychromecast
import zeroconf
from pychromecast.controllers.media import MediaStatusListener
from pychromecast.controllers.receiver import CastStatusListener
from pychromecast.discovery import CastBrowser, SimpleCastListener

from .cast_rtp import (
    APP_MIRRORING_AUDIO_ONLY,
    APP_MIRRORING_AUDIO_VIDEO,
    CastMirroringController,
    CastRtpSender,
    MirroringOfferConfig,
)

logger = logging.getLogger("nestcast.cast")


@dataclass
class SpeakerRecord:
    speaker_id: str
    name: str
    host: str
    port: int
    model: str
    cast_type: str  # "audio" | "cast" | "group"
    manufacturer: str = "Google Inc."
    is_manual: bool = False
    online: bool = True
    connected: bool = False
    casting: bool = False
    player_state: str = "IDLE"
    app_name: str = ""
    volume: float = 0.5
    muted: bool = False
    last_error: str = ""
    cast_info: Any = field(default=None, repr=False)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.speaker_id,
            "name": self.name,
            "host": self.host,
            "port": self.port,
            "model": self.model,
            "cast_type": self.cast_type,
            "manufacturer": self.manufacturer,
            "is_manual": self.is_manual,
            "online": self.online,
            "connected": self.connected,
            "casting": self.casting,
            "player_state": self.player_state,
            "app_name": self.app_name,
            "volume": round(float(self.volume), 3),
            "muted": bool(self.muted),
            "last_error": self.last_error,
        }


class _SpeakerStatusBridge(CastStatusListener, MediaStatusListener):
    """Bridges pychromecast status callbacks back into CastManager."""

    def __init__(self, manager: CastManager, speaker_id: str) -> None:
        self._manager = manager
        self._speaker_id = speaker_id

    def new_cast_status(self, status: Any) -> None:
        self._manager._on_cast_status(self._speaker_id, status)

    def new_media_status(self, status: Any) -> None:
        self._manager._on_media_status(self._speaker_id, status)

    def load_media_failed(self, queue_item_id: int, error_code: int) -> None:
        self._manager._on_media_load_failed(self._speaker_id, error_code)


class CastManager:
    """Manages continuous mDNS discovery and persistent connections to Google Cast devices."""

    def __init__(
        self,
        on_change: Callable[[], None] | None = None,
        on_log: Callable[[str, str], None] | None = None,
        manual_speakers: list[dict[str, Any]] | None = None,
    ) -> None:
        self._on_change = on_change
        self._on_log = on_log
        self._lock = threading.RLock()

        self._zconf: zeroconf.Zeroconf | None = None
        self._browser: CastBrowser | None = None
        self._scanning = False

        self._speakers: dict[str, SpeakerRecord] = {}
        self._connections: dict[str, pychromecast.Chromecast] = {}
        self._listeners: dict[str, _SpeakerStatusBridge] = {}
        self._mirroring_controllers: dict[str, CastMirroringController] = {}
        self._rtp_senders: dict[str, CastRtpSender] = {}
        self._manual_entries: list[dict[str, Any]] = list(manual_speakers or [])

        self._load_manual_speakers()

    def _log(self, msg: str, level: str = "info") -> None:
        logger.info(msg)
        if self._on_log:
            try:
                self._on_log(msg, level)
            except Exception:
                pass

    def _notify(self) -> None:
        if self._on_change:
            try:
                self._on_change()
            except Exception:
                pass

    def _load_manual_speakers(self) -> None:
        with self._lock:
            for item in self._manual_entries:
                host = str(item.get("host", "")).strip()
                if not host:
                    continue
                port = int(item.get("port", 8009))
                name = str(item.get("name") or f"Cast ({host})")
                sid = f"manual:{host}:{port}"
                if sid not in self._speakers:
                    self._speakers[sid] = SpeakerRecord(
                        speaker_id=sid,
                        name=name,
                        host=host,
                        port=port,
                        model="Manueller Lautsprecher",
                        cast_type="audio",
                        is_manual=True,
                        online=True,
                    )

    def start_discovery(self) -> None:
        """Start background zeroconf/mDNS discovery for Google Nest / Chromecast devices."""
        with self._lock:
            if self._browser is not None:
                return
            self._scanning = True

        try:
            known_hosts = [m["host"] for m in self._manual_entries if m.get("host")]
            zconf = zeroconf.Zeroconf(ip_version=zeroconf.IPVersion.V4Only)
            listener = SimpleCastListener(
                add_callback=self._on_device_added,
                remove_callback=self._on_device_removed,
                update_callback=self._on_device_updated,
            )
            browser = CastBrowser(listener, zconf, known_hosts=known_hosts or None)
            browser.start_discovery()
            with self._lock:
                self._zconf = zconf
                self._browser = browser
            self._log("Netzwerksuche (mDNS) nach Google Nest / Chromecast-Geräten gestartet.", "info")
        except Exception as exc:
            with self._lock:
                self._scanning = False
            self._log(f"mDNS-Suche konnte nicht gestartet werden: {exc}", "error")
        self._notify()

    def rescan(self) -> None:
        """Restart mDNS discovery to force immediate re-query of local Cast devices."""
        self._log("Suche erneut nach Google Nest / Chromecast-Geräten im WLAN...", "info")
        with self._lock:
            old_browser = self._browser
            old_zconf = self._zconf
            self._browser = None
            self._zconf = None
            self._scanning = True

        if old_browser:
            try:
                old_browser.stop_discovery()
            except Exception:
                pass
        if old_zconf:
            try:
                old_zconf.close()
            except Exception:
                pass

        self.start_discovery()

    def _upsert_from_cast_info(self, dev_uuid: uuid.UUID) -> None:
        browser = self._browser
        if not browser:
            return
        info = browser.devices.get(dev_uuid)
        if not info:
            return

        sid = str(info.uuid)
        cast_type = str(info.cast_type or "audio").lower()
        if "group" in cast_type or "group" in (info.model_name or "").lower():
            cast_type = "group"
        elif cast_type not in ("audio", "cast", "group"):
            cast_type = "audio"

        with self._lock:
            # Remove stale offline ghost entries that previously held the same host:port
            for old_sid, old_rec in list(self._speakers.items()):
                if old_sid != sid and not old_rec.online and old_rec.host == info.host and old_rec.port == info.port:
                    self._speakers.pop(old_sid, None)

            existing = self._speakers.get(sid)
            if existing:
                existing.name = info.friendly_name or existing.name
                existing.host = info.host or existing.host
                existing.port = info.port or existing.port
                existing.model = info.model_name or existing.model
                existing.cast_type = cast_type
                existing.manufacturer = info.manufacturer or existing.manufacturer
                existing.online = True
                existing.cast_info = info
            else:
                self._speakers[sid] = SpeakerRecord(
                    speaker_id=sid,
                    name=info.friendly_name or f"Cast ({info.host})",
                    host=info.host,
                    port=info.port,
                    model=info.model_name or "Google Cast",
                    cast_type=cast_type,
                    manufacturer=info.manufacturer or "Google Inc.",
                    is_manual=False,
                    online=True,
                    cast_info=info,
                )
                self._log(
                    f"Gefunden: {info.friendly_name} ({info.model_name}) @ {info.host}:{info.port}",
                    "success",
                )
        self._notify()

    def _on_device_added(self, dev_uuid: uuid.UUID, _service: str) -> None:
        self._upsert_from_cast_info(dev_uuid)

    def _on_device_updated(self, dev_uuid: uuid.UUID, _service: str) -> None:
        self._upsert_from_cast_info(dev_uuid)

    def _on_device_removed(self, dev_uuid: uuid.UUID, _service: str, _cast_info: Any) -> None:
        sid = str(dev_uuid)
        with self._lock:
            rec = self._speakers.get(sid)
            if rec and not rec.is_manual:
                rec.online = False
        self._notify()

    def add_manual_speaker(self, host: str, port: int = 8009, name: str = "") -> dict[str, Any]:
        host = host.strip()
        if not host:
            raise ValueError("IP-Adresse darf nicht leer sein.")
        port = int(port or 8009)

        # Quick TCP reachability check to port 8009 (Google Cast TLS port)
        reachable = False
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(2.0)
        try:
            sock.connect((host, port))
            reachable = True
        except OSError:
            reachable = False
        finally:
            sock.close()

        sid = f"manual:{host}:{port}"
        display_name = name.strip() or f"Nest / Cast ({host})"

        with self._lock:
            self._speakers[sid] = SpeakerRecord(
                speaker_id=sid,
                name=display_name,
                host=host,
                port=port,
                model="Manuell hinzugefügt" if reachable else "Manuell (nicht erreichbar)",
                cast_type="audio",
                is_manual=True,
                online=reachable,
            )
            self._manual_entries = [m for m in self._manual_entries if m.get("host") != host]
            self._manual_entries.append({"host": host, "port": port, "name": display_name})

        # Try connecting to read real friendly name & model if reachable
        if reachable:
            try:
                cast = self._ensure_connection(sid)
                with self._lock:
                    rec = self._speakers.get(sid)
                    if rec and cast.cast_info:
                        if not name.strip() and cast.cast_info.friendly_name:
                            rec.name = cast.cast_info.friendly_name
                        if cast.cast_info.model_name:
                            rec.model = cast.cast_info.model_name
                        rec.online = True
            except Exception as exc:
                self._log(f"Verbindungstest zu {host}:{port} fehlgeschlagen: {exc}", "warn")

        self._notify()
        return self._speakers[sid].to_dict()

    def remove_manual_speaker(self, speaker_id: str) -> list[dict[str, Any]]:
        self.disconnect_speaker(speaker_id)
        with self._lock:
            rec = self._speakers.pop(speaker_id, None)
            if rec:
                self._manual_entries = [m for m in self._manual_entries if m.get("host") != rec.host]
            entries = list(self._manual_entries)
        self._notify()
        return entries

    def get_manual_entries(self) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._manual_entries)

    def _on_cast_status(self, speaker_id: str, status: Any) -> None:
        if not status:
            return
        with self._lock:
            rec = self._speakers.get(speaker_id)
            if not rec:
                return
            if getattr(status, "volume_level", None) is not None:
                rec.volume = float(status.volume_level)
            if getattr(status, "volume_muted", None) is not None:
                rec.muted = bool(status.volume_muted)
            rec.app_name = str(getattr(status, "display_name", "") or "")
            if not getattr(status, "app_id", None):
                rec.casting = False
                rec.player_state = "IDLE"
        self._notify()

    def _on_media_status(self, speaker_id: str, status: Any) -> None:
        if not status:
            return
        with self._lock:
            rec = self._speakers.get(speaker_id)
            if not rec:
                return
            state = str(getattr(status, "player_state", "IDLE") or "IDLE")
            rec.player_state = state
            if state in ("PLAYING", "BUFFERING"):
                rec.casting = True
                rec.last_error = ""
            elif state == "IDLE" and getattr(status, "idle_reason", None) in ("ERROR", "CANCELLED"):
                rec.casting = False
                if status.idle_reason == "ERROR":
                    rec.last_error = "Stream konnte vom Lautsprecher nicht geladen werden (Firewall prüfen?)"
        self._notify()

    def _on_media_load_failed(self, speaker_id: str, error_code: int) -> None:
        with self._lock:
            rec = self._speakers.get(speaker_id)
            if rec:
                rec.casting = False
                rec.player_state = "ERROR"
                rec.last_error = f"Cast-Medienfehler (Code {error_code}) – Firewall oder LAN-IP prüfen."
        self._log(f"Cast-Medienfehler auf Lautsprecher {speaker_id}: Code {error_code}", "error")
        self._notify()

    def _ensure_connection(self, speaker_id: str) -> pychromecast.Chromecast:
        with self._lock:
            rec = self._speakers.get(speaker_id)
            if not rec:
                raise RuntimeError("Lautsprecher nicht gefunden.")
            existing = self._connections.get(speaker_id)
            if existing is not None:
                try:
                    if existing.socket_client and existing.socket_client.is_connected:
                        return existing
                except Exception:
                    pass
                try:
                    existing.disconnect(timeout=1.5)
                except Exception:
                    pass
                self._connections.pop(speaker_id, None)

        self._log(f"Verbinde mit {rec.name} ({rec.host}:{rec.port})...", "info")

        if rec.cast_info is not None and self._zconf is not None:
            cast = pychromecast.get_chromecast_from_cast_info(
                rec.cast_info,
                self._zconf,
                tries=2,
                retry_wait=1.0,
                timeout=6.0,
            )
        else:
            dev_uuid = uuid.uuid5(uuid.NAMESPACE_DNS, f"{rec.host}:{rec.port}")
            cast = pychromecast.get_chromecast_from_host(
                (rec.host, rec.port, dev_uuid, rec.model, rec.name),
                tries=2,
                retry_wait=1.0,
                timeout=6.0,
            )

        cast.wait(timeout=8.0)

        bridge = _SpeakerStatusBridge(self, speaker_id)
        cast.register_status_listener(bridge)
        cast.media_controller.register_status_listener(bridge)

        mirror_ctrl = CastMirroringController(APP_MIRRORING_AUDIO_ONLY)
        cast.register_handler(mirror_ctrl)

        with self._lock:
            self._connections[speaker_id] = cast
            self._listeners[speaker_id] = bridge
            self._mirroring_controllers[speaker_id] = mirror_ctrl
            rec.connected = True
            rec.online = True
            rec.last_error = ""
            if cast.status:
                if cast.status.volume_level is not None:
                    rec.volume = float(cast.status.volume_level)
                if cast.status.volume_muted is not None:
                    rec.muted = bool(cast.status.volume_muted)
                rec.app_name = str(cast.status.display_name or "")

        self._notify()
        return cast

    def start_casting(
        self,
        speaker_id: str,
        stream_url: str,
        content_type: str,
        thumb_url: str | None = None,
        title: str = "PC System Audio",
    ) -> dict[str, Any]:
        """Connect to a Nest/Cast device and load the local live audio stream on Default Media Receiver."""
        cast = self._ensure_connection(speaker_id)
        with self._lock:
            rec = self._speakers[speaker_id]
            rec.player_state = "BUFFERING"
            rec.last_error = ""
        self._notify()

        self._log(f"Starte Stream auf '{rec.name}': {stream_url} ({content_type})", "info")
        mc = cast.media_controller
        mc.play_media(
            stream_url,
            content_type,
            title=title,
            thumb=thumb_url,
            autoplay=True,
            stream_type="LIVE",
            metadata={
                "metadataType": 3,  # MusicTrackMediaMetadata (displays nicely on Nest Hub)
                "title": title,
                "artist": "NestCast Studio (Windows Audio)",
                "albumName": "Live LAN Stream",
            },
        )
        mc.block_until_active(timeout=8.0)

        with self._lock:
            rec.casting = True
            if mc.status and mc.status.player_state:
                rec.player_state = str(mc.status.player_state)
            else:
                rec.player_state = "PLAYING"
        self._log(f"Streaming aktiv auf '{rec.name}'!", "success")
        self._notify()
        return rec.to_dict()

    def start_casting_udp(
        self,
        speaker_id: str,
        target_delay_ms: int = 120,
        opus_bitrate: int = 128000,
    ) -> CastRtpSender:
        """Start Ultra-Low-Latency Cast Streaming v2 (UDP/RTP + Opus) on a Nest/Cast device."""
        cast = self._ensure_connection(speaker_id)
        with self._lock:
            rec = self._speakers[speaker_id]
            mirror_ctrl = self._mirroring_controllers[speaker_id]
            rec.player_state = "BUFFERING"
            rec.last_error = ""
            # Stop any prior RTP sender on this speaker
            old_sender = self._rtp_senders.pop(speaker_id, None)
        if old_sender is not None:
            old_sender.stop()
        self._notify()

        # Audio-only devices use 85CDB22F first; video/hub devices use 0F5096E8 first, with fallback.
        if rec.cast_type == "cast":
            app_candidates = [APP_MIRRORING_AUDIO_VIDEO, APP_MIRRORING_AUDIO_ONLY]
        else:
            app_candidates = [APP_MIRRORING_AUDIO_ONLY, APP_MIRRORING_AUDIO_VIDEO]

        offer = MirroringOfferConfig.generate(
            target_delay_ms=target_delay_ms,
            bitrate=opus_bitrate,
        )

        last_err: Exception | None = None
        answer: dict[str, Any] | None = None
        launched_app: str | None = None

        for app_id in app_candidates:
            try:
                self._log(
                    f"Starte Low-Latency Cast-Mirroring ({app_id}) auf '{rec.name}' (Ziel-Latenz {offer.target_delay_ms} ms)...",
                    "info",
                )
                cast.start_app(app_id, force_launch=True, timeout=8.0)

                # Wait briefly until transport_id for the mirroring app is connected
                deadline = time.monotonic() + 5.0
                while time.monotonic() < deadline:
                    st = cast.status
                    if st and st.app_id == app_id and st.transport_id:
                        break
                    time.sleep(0.08)

                # Give the receiver's webrtc namespace a brief moment to register
                time.sleep(0.15)
                answer = mirror_ctrl.send_offer(offer, timeout=6.0)
                launched_app = app_id
                break
            except Exception as exc:
                last_err = exc
                self._log(f"Mirroring-App {app_id} auf '{rec.name}' nicht verfügbar: {exc}", "warn")
                continue

        if answer is None or launched_app is None:
            with self._lock:
                rec.casting = False
                rec.player_state = "IDLE"
                rec.last_error = str(last_err or "Cast Mirroring fehlgeschlagen")
            self._notify()
            raise RuntimeError(str(last_err or "Cast Mirroring fehlgeschlagen"))

        udp_port = int(answer["udp_port"])
        sender = CastRtpSender(
            speaker_id=speaker_id,
            host=rec.host,
            udp_port=udp_port,
            offer=offer,
        )
        sender.start()

        with self._lock:
            self._rtp_senders[speaker_id] = sender
            rec.casting = True
            rec.player_state = "PLAYING"
            rec.app_name = f"Cast UDP ({offer.target_delay_ms} ms)"
            rec.last_error = ""

        self._log(
            f"Ultra-Low-Latency aktiv auf '{rec.name}' (UDP {rec.host}:{udp_port}, App {launched_app}, Ziel-Latenz {offer.target_delay_ms} ms)!",
            "success",
        )
        self._notify()
        return sender

    def stop_casting(self, speaker_id: str) -> None:
        with self._lock:
            cast = self._connections.get(speaker_id)
            rec = self._speakers.get(speaker_id)
            sender = self._rtp_senders.pop(speaker_id, None)

        if sender is not None:
            sender.stop()

        if cast is not None:
            try:
                cast.quit_app(timeout=3.0)
            except Exception as exc:
                logger.warning("quit_app error on %s: %s", speaker_id, exc)

        if rec is not None:
            with self._lock:
                rec.casting = False
                rec.player_state = "IDLE"
                rec.app_name = ""
            self._log(f"Wiedergabe auf '{rec.name}' beendet.", "info")
        self._notify()

    def stop_all_casting(self) -> None:
        with self._lock:
            active_ids = [
                sid for sid, rec in self._speakers.items() if rec.casting or sid in self._connections
            ]
        for sid in active_ids:
            self.stop_casting(sid)

    def disconnect_speaker(self, speaker_id: str) -> None:
        self.stop_casting(speaker_id)
        with self._lock:
            cast = self._connections.pop(speaker_id, None)
            self._listeners.pop(speaker_id, None)
            self._mirroring_controllers.pop(speaker_id, None)
            rec = self._speakers.get(speaker_id)
            if rec:
                rec.connected = False
        if cast is not None:
            try:
                cast.disconnect(timeout=2.0)
            except Exception:
                pass
        self._notify()

    def set_volume(self, speaker_id: str, volume: float) -> dict[str, Any]:
        vol = max(0.0, min(1.0, float(volume)))
        cast = self._ensure_connection(speaker_id)
        cast.set_volume(vol)
        with self._lock:
            rec = self._speakers[speaker_id]
            rec.volume = vol
            if vol > 0 and rec.muted:
                cast.set_volume_muted(False)
                rec.muted = False
            result = rec.to_dict()
        self._notify()
        return result

    def set_muted(self, speaker_id: str, muted: bool) -> dict[str, Any]:
        cast = self._ensure_connection(speaker_id)
        cast.set_volume_muted(bool(muted))
        with self._lock:
            rec = self._speakers[speaker_id]
            rec.muted = bool(muted)
            result = rec.to_dict()
        self._notify()
        return result

    def get_speaker(self, speaker_id: str) -> SpeakerRecord | None:
        with self._lock:
            return self._speakers.get(speaker_id)

    def list_speakers(self) -> list[dict[str, Any]]:
        with self._lock:
            items = list(self._speakers.values())
        items.sort(key=lambda s: (0 if s.casting else 1, 0 if s.online else 1, 0 if s.cast_type == "group" else 1, s.name.lower()))
        return [s.to_dict() for s in items]

    def is_any_casting(self) -> bool:
        with self._lock:
            return any(s.casting for s in self._speakers.values())

    def shutdown(self) -> None:
        self.stop_all_casting()
        with self._lock:
            conns = list(self._connections.values())
            self._connections.clear()
            browser = self._browser
            zconf = self._zconf
            self._browser = None
            self._zconf = None

        for cast in conns:
            try:
                cast.disconnect(timeout=1.5)
            except Exception:
                pass
        if browser:
            try:
                browser.stop_discovery()
            except Exception:
                pass
        if zconf:
            try:
                zconf.close()
            except Exception:
                pass
