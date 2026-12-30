"""Async HTTP + WebSocket server for NestCast Studio.

Security model:
- All UI, WebSocket, and control REST endpoints (/api/*, /ws, /) strictly enforce
  localhost-only access (127.0.0.1 / ::1) so other devices on the Wi-Fi cannot control the PC.
- Only the active tokenized audio stream (/stream/<token>.wav | .mp3) and Nest Hub cover art
  (/cover.png) are exposed to the local LAN while streaming.
"""

from __future__ import annotations

import asyncio
import collections
import io
import json
import logging
import math
import secrets
import socket
import threading
import time
from pathlib import Path
from typing import Any

from aiohttp import WSMsgType, web
import numpy as np
from PIL import Image, ImageDraw

from . import __app_name__, __version__
from .audio_engine import AudioEngine, build_streaming_wav_header
from .calibration import (
    SMARTPHONE_MIC_HTML,
    CalibrationMicHub,
    analyze_recorded_probe,
    compute_room_correction,
    create_ssl_context,
    generate_calibration_probe,
    generate_identify_chime,
    make_qr_svg,
    ping_host_rtt,
)
from .cast_manager import CastManager
from .config import SettingsManager
from .acoustic_engine import (
    MAX_USER_DELAY_MS,
    AcousticEngineConfig,
    compute_coupling_compensation_db,
    compute_iso226_loudness,
)
from .local_output import (
    LocalAudioOutputSink,
    find_output_device_by_name,
    list_local_output_devices,
    make_local_speaker_id,
)
from .pa_manager import shutdown_pa
from .network import (
    check_firewall_rule,
    get_route_ip_for_target,
    list_local_ipv4_addresses,
    request_add_firewall_rule,
)
from .speaker_db import SpeakerHardwareProfile, identify_speaker_hardware
from .windows_volume import WindowsVolumeSync

logger = logging.getLogger("nestcast.server")


def _generate_cover_png() -> bytes:
    """Generate a crisp 512x512 album cover PNG displayed on Google Nest Hub / Chromecast TVs."""
    size = 512
    img = Image.new("RGB", (size, size), (14, 18, 24))
    draw = ImageDraw.Draw(img)

    # Subtle radial glow circles
    for r, col in [
        (220, (20, 42, 46)),
        (170, (22, 62, 62)),
        (120, (18, 92, 82)),
        (76, (16, 185, 129)),
    ]:
        draw.ellipse((256 - r, 256 - r, 256 + r, 256 + r), fill=col)

    # Inner speaker wave bars
    bars = [(-44, 24), (-22, 52), (0, 74), (22, 46), (44, 28)]
    for dx, h in bars:
        x0 = 256 + dx - 6
        x1 = 256 + dx + 6
        draw.rounded_rectangle((x0, 256 - h, x1, 256 + h), radius=6, fill=(240, 253, 250))

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


class NestCastBackend:
    """Coordinates AudioEngine, CastManager, SettingsManager, and aiohttp HTTP/WS server."""

    def __init__(self, ui_dir: Path) -> None:
        self.ui_dir = ui_dir
        self.assets_dir = ui_dir.parent / "assets"
        self.settings = SettingsManager()
        self._logs: collections.deque[dict[str, Any]] = collections.deque(maxlen=150)
        self._ws_clients: set[web.WebSocketResponse] = set()
        self._ws_ui_active: dict[web.WebSocketResponse, bool] = {}
        self._loop: asyncio.AbstractEventLoop | None = None
        self._runner: web.AppRunner | None = None
        self._cal_runner: web.AppRunner | None = None
        self._server_thread: threading.Thread | None = None
        self._ready_event = threading.Event()
        self._stop_event: asyncio.Event | None = None

        self._port = int(self.settings.get("stream_port", 8787))
        self._cal_port = self._port + 1
        self._cal_https_ready = False
        self._cal_running = False
        self.cal_mic = CalibrationMicHub()
        self._on_show_window: Any = None
        self._active_token: str = secrets.token_hex(8)
        self._streaming_active: bool = False
        self._preview_active: bool = False
        self._active_speaker_ids: list[str] = []
        cover_path = self.assets_dir / "cover.png"
        self._cover_png = cover_path.read_bytes() if cover_path.exists() else _generate_cover_png()
        icon_png_path = self.assets_dir / "icon.png"
        self._icon_png = icon_png_path.read_bytes() if icon_png_path.exists() else self._cover_png
        icon_ico_path = self.assets_dir / "icon.ico"
        self._icon_ico = icon_ico_path.read_bytes() if icon_ico_path.exists() else b""

        self.audio = AudioEngine(on_log=self.add_log)
        self.audio.configure(
            stream_format=self.settings.get("stream_format", "cast_udp"),
            mp3_bitrate=self.settings.get("mp3_bitrate", 320),
            preroll_ms=self.settings.get("preroll_ms", 80),
            gain_percent=self.settings.get("gain_percent", 100),
            opus_bitrate=self.settings.get("opus_bitrate", 128000),
        )

        self.cast = CastManager(
            on_change=self._schedule_state_broadcast,
            on_log=self.add_log,
            manual_speakers=self.settings.get("manual_speakers", []),
        )

        self.winvol = WindowsVolumeSync(on_change=self._on_windows_volume_changed)
        self._vol_apply_lock = threading.Lock()
        self._local_sinks: dict[str, LocalAudioOutputSink] = {}
        self._local_speakers: dict[str, dict[str, Any]] = {}
        self._cached_local_outputs: list[dict[str, Any]] = []
        self._load_local_speakers()

    def set_show_window_callback(self, cb: Any) -> None:
        self._on_show_window = cb

    @property
    def port(self) -> int:
        return self._port

    @property
    def ui_url(self) -> str:
        return f"http://127.0.0.1:{self._port}/"

    def add_log(self, message: str, level: str = "info") -> None:
        entry = {
            "ts": time.strftime("%H:%M:%S"),
            "level": level,
            "message": message,
        }
        self._logs.append(entry)
        self._broadcast_threadsafe({"type": "log", "entry": entry})

    def _schedule_state_broadcast(self) -> None:
        self._broadcast_threadsafe({
            "type": "speakers",
            "speakers": self._list_all_speakers(),
            "engine": self._build_engine_summary(),
        })

    def _broadcast_threadsafe(self, payload: dict[str, Any]) -> None:
        loop = self._loop
        if loop and loop.is_running() and self._ws_clients:
            asyncio.run_coroutine_threadsafe(self._broadcast(payload), loop)

    async def _broadcast(self, payload: dict[str, Any]) -> None:
        if not self._ws_clients:
            return
        msg = json.dumps(payload, ensure_ascii=False)
        dead: list[web.WebSocketResponse] = []
        for ws in list(self._ws_clients):
            try:
                await ws.send_str(msg)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self._ws_clients.discard(ws)

    def start_background(self) -> int:
        """Start the aiohttp server in a dedicated daemon thread and start mDNS discovery."""
        self.cast.start_discovery()
        self.winvol.start(enabled=bool(self.settings.get("link_windows_volume", False)))
        self._server_thread = threading.Thread(
            target=self._run_loop,
            name="NestCast-HTTPServer",
            daemon=True,
        )
        self._server_thread.start()
        if not self._ready_event.wait(timeout=8.0):
            raise RuntimeError("Lokaler Server konnte nicht rechtzeitig gestartet werden.")
        return self._port

    def _run_loop(self) -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._loop = loop
        try:
            loop.run_until_complete(self._serve())
        except Exception as exc:
            logger.exception("HTTP server crashed: %s", exc)
            self._ready_event.set()
        finally:
            loop.close()

    async def _serve(self) -> None:
        app = web.Application(middlewares=[self._localhost_guard_middleware])
        app.router.add_get("/", self._handle_index)
        app.router.add_get("/styles.css", self._handle_static_css)
        app.router.add_get("/app.js", self._handle_static_js)
        app.router.add_get("/icon.png", self._handle_icon_png)
        app.router.add_get("/favicon.ico", self._handle_favicon_ico)
        app.router.add_get("/ws", self._handle_ws)

        # Control REST API (localhost-only)
        app.router.add_get("/api/state", self._api_state)
        app.router.add_post("/api/window/show", self._api_window_show)
        app.router.add_get("/api/audio/devices", self._api_audio_devices)
        app.router.add_post("/api/discover", self._api_discover)
        app.router.add_get("/api/local-outputs", self._api_local_outputs)
        app.router.add_post("/api/system/open-bluetooth", self._api_open_bluetooth)
        app.router.add_post("/api/speakers/local", self._api_add_local_speaker)
        app.router.add_delete("/api/speakers/local/{speaker_id}", self._api_remove_local_speaker)
        app.router.add_post("/api/speakers/manual", self._api_add_manual)
        app.router.add_delete("/api/speakers/manual/{speaker_id}", self._api_remove_manual)
        app.router.add_post("/api/speakers/{speaker_id}/volume", self._api_speaker_volume)
        app.router.add_post("/api/speakers/{speaker_id}/mute", self._api_speaker_mute)
        app.router.add_post("/api/speakers/{speaker_id}/role", self._api_speaker_role)
        app.router.add_post("/api/speakers/{speaker_id}/delay", self._api_speaker_delay)
        app.router.add_post("/api/speakers/{speaker_id}/ping", self._api_speaker_ping)
        app.router.add_post("/api/master/volume", self._api_master_volume)
        app.router.add_post("/api/master/link-windows", self._api_master_link_windows)
        app.router.add_post("/api/engine/toggle", self._api_engine_toggle)
        app.router.add_get("/api/calibration/info", self._api_cal_info)
        app.router.add_post("/api/calibration/walkaround", self._api_cal_walkaround)
        app.router.add_post("/api/calibration/auto", self._api_cal_auto)
        app.router.add_post("/api/calibration/reset", self._api_cal_reset)
        app.router.add_post("/api/stream/start", self._api_stream_start)
        app.router.add_post("/api/stream/stop", self._api_stream_stop)
        app.router.add_post("/api/audio/gain", self._api_audio_gain)
        app.router.add_post("/api/audio/preview", self._api_audio_preview)
        app.router.add_post("/api/settings", self._api_settings)
        app.router.add_post("/api/firewall/add", self._api_firewall_add)

        # LAN-accessible Cast media endpoints (global & per-speaker DSP)
        app.router.add_route("GET", "/stream/{token}.{ext}", self._handle_audio_stream)
        app.router.add_route("HEAD", "/stream/{token}.{ext}", self._handle_audio_stream_head)
        app.router.add_route("GET", "/stream/{token}/{speaker_id}.{ext}", self._handle_audio_stream)
        app.router.add_route("HEAD", "/stream/{token}/{speaker_id}.{ext}", self._handle_audio_stream_head)
        app.router.add_get("/cover.png", self._handle_cover_png)

        self._runner = web.AppRunner(app, access_log=None)
        await self._runner.setup()

        # Try configured port, fall back cleanly if busy
        bound = False
        for candidate_port in (self._port, self._port + 1, self._port + 2, 0):
            try:
                site = web.TCPSite(self._runner, "0.0.0.0", candidate_port)
                await site.start()
                if candidate_port == 0:
                    sockets = site._server.sockets  # type: ignore[union-attr]
                    self._port = sockets[0].getsockname()[1]
                else:
                    self._port = candidate_port
                bound = True
                break
            except OSError:
                continue

        if not bound:
            raise RuntimeError("Konnte keinen freien lokalen TCP-Port öffnen.")

        self.add_log(f"Lokaler Streaming-Server bereit auf Port {self._port}.", "success")

        # Start dedicated HTTPS Calibration Smartphone Mic bridge on port + 1 (LAN accessible, isolated from control API)
        self._cal_port = self._port + 1
        try:
            lan_ip = get_route_ip_for_target()
            ssl_ctx = await asyncio.to_thread(create_ssl_context, lan_ip)
            cal_app = web.Application()
            cal_app.router.add_get("/cal-mic", self._handle_phone_mic_page)
            cal_app.router.add_get("/cal-ws", self._handle_phone_mic_ws)
            self._cal_runner = web.AppRunner(cal_app, access_log=None)
            await self._cal_runner.setup()
            for cand_cal in (self._cal_port, self._cal_port + 10, 0):
                try:
                    cal_site = web.TCPSite(self._cal_runner, "0.0.0.0", cand_cal, ssl_context=ssl_ctx)
                    await cal_site.start()
                    if cand_cal == 0:
                        self._cal_port = cal_site._server.sockets[0].getsockname()[1]  # type: ignore[union-attr]
                    else:
                        self._cal_port = cand_cal
                    self._cal_https_ready = True
                    break
                except OSError:
                    continue
        except Exception as exc:
            logger.warning("HTTPS calibration bridge could not start: %s", exc)
            self._cal_https_ready = False

        self._stop_event = asyncio.Event()
        self._ready_event.set()

        metrics_task = asyncio.create_task(self._metrics_publisher())
        try:
            await self._stop_event.wait()
        finally:
            metrics_task.cancel()
            try:
                await metrics_task
            except asyncio.CancelledError:
                pass
            for ws in list(self._ws_clients):
                await ws.close()
            if self._cal_runner is not None:
                await self._cal_runner.cleanup()
            await self._runner.cleanup()

    def _sync_visualizer_state(self) -> None:
        any_active = any(self._ws_ui_active.values()) if self._ws_ui_active else False
        self.audio.set_visualizer_enabled(any_active)

    async def _metrics_publisher(self) -> None:
        while True:
            is_busy = self._streaming_active or self._preview_active
            ui_active = any(self._ws_ui_active.values()) if self._ws_ui_active else False
            if not self._ws_clients:
                await asyncio.sleep(0.5)
                continue
            if not is_busy:
                interval = 1.0  # 1 Hz idle heartbeat
            elif not ui_active:
                interval = 0.5  # 2 Hz low-overhead background telemetry while gaming
            else:
                interval = 0.066  # ~15 Hz smooth live visualizer when focused
            await asyncio.sleep(interval)
            if not self._ws_clients:
                continue
            payload = {
                "type": "metrics",
                "streaming": self._streaming_active,
                "preview": self._preview_active,
                "metrics": self.audio.get_live_metrics(),
                "phone_mic": self.cal_mic.get_phone_status(),
            }
            await self._broadcast(payload)

    @web.middleware
    async def _localhost_guard_middleware(self, request: web.Request, handler: Any) -> web.StreamResponse:
        path = request.path
        # Only /stream/* and /cover.png are allowed from LAN Cast devices
        if path.startswith("/stream/") or path == "/cover.png":
            return await handler(request)
        remote = request.remote or ""
        if remote not in ("127.0.0.1", "::1", "localhost"):
            return web.Response(status=403, text="Forbidden: Control UI is localhost-only.")
        return await handler(request)

    # ---------- Static UI & Cover ----------

    async def _handle_index(self, _request: web.Request) -> web.Response:
        html = (self.ui_dir / "index.html").read_text(encoding="utf-8")
        return web.Response(text=html, content_type="text/html", charset="utf-8")

    async def _handle_static_css(self, _request: web.Request) -> web.Response:
        css = (self.ui_dir / "styles.css").read_text(encoding="utf-8")
        return web.Response(text=css, content_type="text/css", charset="utf-8")

    async def _handle_static_js(self, _request: web.Request) -> web.Response:
        js = (self.ui_dir / "app.js").read_text(encoding="utf-8")
        return web.Response(text=js, content_type="application/javascript", charset="utf-8")

    async def _handle_cover_png(self, _request: web.Request) -> web.Response:
        return web.Response(
            body=self._cover_png,
            content_type="image/png",
            headers={"Cache-Control": "public, max-age=3600"},
        )

    async def _handle_icon_png(self, _request: web.Request) -> web.Response:
        return web.Response(
            body=self._icon_png,
            content_type="image/png",
            headers={"Cache-Control": "public, max-age=3600"},
        )

    async def _handle_favicon_ico(self, _request: web.Request) -> web.Response:
        if not self._icon_ico:
            return web.Response(status=404)
        return web.Response(
            body=self._icon_ico,
            content_type="image/x-icon",
            headers={"Cache-Control": "public, max-age=3600"},
        )

    # ---------- WebSocket ----------

    async def _handle_ws(self, request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse(heartbeat=20.0)
        await ws.prepare(request)
        self._ws_clients.add(ws)
        self._ws_ui_active[ws] = True
        self._sync_visualizer_state()
        try:
            async for msg in ws:
                if msg.type == WSMsgType.TEXT:
                    try:
                        data = json.loads(msg.data)
                        if data.get("type") == "ui_visibility":
                            self._ws_ui_active[ws] = bool(data.get("active", True))
                            self._sync_visualizer_state()
                    except Exception:
                        pass
                elif msg.type == WSMsgType.ERROR:
                    break
        finally:
            self._ws_clients.discard(ws)
            self._ws_ui_active.pop(ws, None)
            self._sync_visualizer_state()
        return ws

    # ---------- Cast Audio Stream Endpoints ----------

    async def _handle_audio_stream_head(self, request: web.Request) -> web.Response:
        token = request.match_info["token"]
        ext = request.match_info["ext"].lower()
        if not self._streaming_active or token != self._active_token or ext not in ("wav", "mp3"):
            return web.Response(status=404, text="No active stream.")
        ctype = "audio/mpeg" if ext == "mp3" else "audio/wav"
        return web.Response(
            status=200,
            headers={
                "Content-Type": ctype,
                "Accept-Ranges": "none",
                "Cache-Control": "no-store, no-cache, must-revalidate",
                "Pragma": "no-cache",
                "Access-Control-Allow-Origin": "*",
            },
        )

    async def _handle_audio_stream(self, request: web.Request) -> web.StreamResponse:
        token = request.match_info["token"]
        ext = request.match_info["ext"].lower()
        if not self._streaming_active or token != self._active_token or ext not in ("wav", "mp3"):
            return web.Response(status=404, text="No active stream.")

        # Disable Nagle's algorithm for lowest audio streaming latency
        transport = request.transport
        if transport is not None:
            sock = transport.get_extra_info("socket")
            if sock is not None:
                try:
                    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                except OSError:
                    pass

        ctype = "audio/mpeg" if ext == "mp3" else "audio/wav"
        headers = {
            "Content-Type": ctype,
            "Accept-Ranges": "none",
            "Cache-Control": "no-store, no-cache, must-revalidate",
            "Pragma": "no-cache",
            "Connection": "keep-alive",
            "Access-Control-Allow-Origin": "*",
        }
        if ext == "mp3":
            headers["icy-name"] = __app_name__
            headers["icy-br"] = str(self.settings.get("mp3_bitrate", 320))

        response = web.StreamResponse(status=200, headers=headers)
        await response.prepare(request)

        loop = asyncio.get_running_loop()
        client_id = secrets.token_hex(6)
        speaker_id = request.match_info.get("speaker_id", "")
        dsp_cfg = self._get_speaker_dsp_config(speaker_id) if speaker_id else None
        client, preroll = self.audio.register_client(
            client_id=client_id,
            fmt=ext,
            loop=loop,
            remote_ip=request.remote or "",
            speaker_id=speaker_id,
            dsp_config=dsp_cfg,
        )

        try:
            if ext == "wav":
                hdr = build_streaming_wav_header()
                await response.write(hdr)
                client.bytes_sent += len(hdr)

            # Immediately burst pre-roll frames so the Cast receiver fills its initial decode buffer faster
            for chunk in preroll:
                if chunk:
                    await response.write(chunk)
                    client.bytes_sent += len(chunk)

            while self._streaming_active:
                try:
                    chunk = await asyncio.wait_for(client.queue.get(), timeout=2.0)
                except asyncio.TimeoutError:
                    continue
                if not chunk:
                    break
                await response.write(chunk)
                client.bytes_sent += len(chunk)
        except (ConnectionResetError, BrokenPipeError, asyncio.CancelledError):
            pass
        except Exception as exc:
            logger.debug("Stream client %s disconnected: %s", client_id, exc)
        finally:
            self.audio.unregister_client(client_id)

        try:
            await response.write_eof()
        except Exception:
            pass
        return response

    # ---------- Local / Bluetooth Speakers (e.g. Amazon Echo Show 5) ----------

    @staticmethod
    def _is_local_speaker(speaker_id: str) -> bool:
        return str(speaker_id).startswith("local:")

    def _load_local_speakers(self) -> None:
        raw = self.settings.get("local_speakers") or []
        self._local_speakers = {}
        for item in raw:
            dev_name = str(item.get("device_name", "")).strip()
            if not dev_name:
                continue
            sid = str(item.get("id") or make_local_speaker_id(dev_name))
            self._local_speakers[sid] = {
                "id": sid,
                "device_name": dev_name,
                "name": str(item.get("name") or dev_name),
                "volume": max(0.0, min(1.0, float(item.get("volume", 0.75)))),
                "muted": bool(item.get("muted", False)),
            }

    def _save_local_speakers(self) -> None:
        self.settings.update({"local_speakers": list(self._local_speakers.values())})

    def _refresh_local_outputs_cache(self, refresh_pa: bool = False) -> list[dict[str, Any]]:
        try:
            self._cached_local_outputs = list_local_output_devices(refresh=refresh_pa)
        except Exception:
            pass
        return list(self._cached_local_outputs)

    def _list_local_speaker_dicts(self) -> list[dict[str, Any]]:
        if not self._local_speakers:
            return []
        if not self._cached_local_outputs:
            self._refresh_local_outputs_cache(refresh_pa=False)
        avail = self._cached_local_outputs
        avail_names = {d["name"].lower(): d for d in avail}
        out: list[dict[str, Any]] = []
        for sid, item in self._local_speakers.items():
            dname = item["device_name"].lower()
            matched = avail_names.get(dname)
            if not matched:
                for k, v in avail_names.items():
                    if not v.get("is_handsfree") and (dname in k or k in dname):
                        matched = v
                        break
            online = matched is not None
            casting = sid in self._local_sinks
            rate_khz = f"{int(matched['sample_rate']) // 1000} kHz" if matched else "offline"
            is_bt = bool(matched and matched.get("is_bluetooth")) or any(
                h in dname for h in ("echo", "alexa", "bluetooth")
            )
            out.append({
                "id": sid,
                "name": item["name"],
                "host": "Bluetooth" if is_bt else "Lokal-Audio",
                "port": int(matched["sample_rate"]) if matched else 48000,
                "model": f"Bluetooth / Echo ({rate_khz})" if is_bt else f"Windows-Ausgang ({rate_khz})",
                "cast_type": "bluetooth",
                "manufacturer": "Bluetooth / Windows",
                "is_manual": True,
                "is_local": True,
                "device_name": item["device_name"],
                "online": online,
                "connected": casting,
                "casting": casting,
                "player_state": "PLAYING" if casting else "IDLE",
                "app_name": "Bluetooth WASAPI" if casting else "",
                "volume": round(float(item["volume"]), 3),
                "muted": bool(item["muted"]),
                "last_error": "" if online else "Nicht verbunden (Bluetooth am PC / Echo prüfen)",
            })
        return out

    def _detect_hardware_for_speaker(self, speaker_id: str) -> SpeakerHardwareProfile:
        if self._is_local_speaker(speaker_id):
            item = self._local_speakers.get(speaker_id) or {}
            return identify_speaker_hardware(
                model_name=str(item.get("device_name", "")),
                display_name=str(item.get("name", "")),
                device_name=str(item.get("device_name", "")),
                is_local=True,
            )
        rec = self.cast.get_speaker(speaker_id)
        if rec:
            return identify_speaker_hardware(
                model_name=str(getattr(rec, "model", "")),
                display_name=str(getattr(rec, "name", "")),
                is_local=False,
            )
        return identify_speaker_hardware(display_name=speaker_id)

    def _list_all_speakers(self) -> list[dict[str, Any]]:
        raw_list = self.cast.list_speakers() + self._list_local_speaker_dicts()
        scope = self._get_engine_scope_ids(raw_list)
        has_cast_and_local = (
            any(not self._is_local_speaker(sid) for sid in scope)
            and any(self._is_local_speaker(sid) for sid in scope)
        )
        enriched: list[dict[str, Any]] = []
        for sp in raw_list:
            sid = sp["id"]
            prof = self._detect_hardware_for_speaker(sid)
            cal = self._get_speaker_calibration(sid)
            eff_delay = cal["delay_ms"]
            if self._is_local_speaker(sid) and not cal["calibrated"] and eff_delay == 0 and has_cast_and_local:
                eff_delay = prof.default_bt_sync_ms
            eff_pan = self._resolve_auto_pan(sid, scope)
            item = dict(sp)
            item["hardware"] = prof.to_ui_dict()
            item["calibration"] = {**cal, "channel_pan": eff_pan, "effective_delay_ms": eff_delay}
            enriched.append(item)
        return enriched

    def _get_speaker_name(self, speaker_id: str) -> str:
        if self._is_local_speaker(speaker_id):
            item = self._local_speakers.get(speaker_id)
            return item["name"] if item else speaker_id
        rec = self.cast.get_speaker(speaker_id)
        return rec.name if rec else speaker_id

    # ---------- Hardware-Driven Auto Acoustic Engine Helpers ----------

    def _get_all_calibrations(self) -> dict[str, dict[str, Any]]:
        raw = self.settings.get("speaker_calibration")
        return dict(raw) if isinstance(raw, dict) else {}

    def _get_speaker_calibration(self, speaker_id: str) -> dict[str, Any]:
        cals = self._get_all_calibrations()
        c = dict(cals.get(speaker_id) or {})
        pan = str(c.get("channel_pan", "")).lower()
        if pan == "left":
            pan = "front_left"
        elif pan == "right":
            pan = "front_right"
        if pan not in ("front_left", "front_right", "center", "rear_left", "rear_right"):
            pan = "center" if self._is_local_speaker(speaker_id) else ""
        return {
            "channel_pan": pan,
            "delay_ms": max(0, min(MAX_USER_DELAY_MS, int(c.get("delay_ms", 0)))),
            "trim": round(max(0.50, min(1.0, float(c.get("trim", 1.0)))), 3),
            "room_low_db": round(max(-4.5, min(4.5, float(c.get("room_low_db", 0.0)))), 1),
            "room_high_db": round(max(-4.5, min(4.5, float(c.get("room_high_db", 0.0)))), 1),
            "calibrated": bool(c.get("calibrated", False)),
        }

    def _get_engine_scope_ids(self, raw_speakers: list[dict[str, Any]] | None = None) -> list[str]:
        if self._active_speaker_ids:
            return list(self._active_speaker_ids)
        last_sel = list(self.settings.get("last_selected_speakers") or [])
        if last_sel:
            valid = [
                sid for sid in last_sel
                if self.cast.get_speaker(sid) is not None or sid in self._local_speakers
            ]
            if valid:
                return valid
        if raw_speakers is not None:
            return [s["id"] for s in raw_speakers if s.get("online")]
        return [s["id"] for s in (self.cast.list_speakers() + self._list_local_speaker_dicts()) if s.get("online")]

    def _resolve_auto_pan(self, speaker_id: str, scope: list[str]) -> str:
        if len(scope) <= 1:
            return "center"
        cal = self._get_speaker_calibration(speaker_id)
        if cal["channel_pan"] in ("front_left", "front_right", "center", "rear_left", "rear_right"):
            return cal["channel_pan"]
        if self._is_local_speaker(speaker_id):
            return "center"
        non_local = [sid for sid in scope if not self._is_local_speaker(sid)]
        try:
            idx = non_local.index(speaker_id)
            if len(non_local) >= 4:
                return ("front_left", "front_right", "rear_left", "rear_right")[idx % 4]
            return "front_left" if (idx % 2 == 0) else "front_right"
        except ValueError:
            return "center"

    def _get_speaker_dsp_config(self, speaker_id: str, scope_override: list[str] | None = None) -> AcousticEngineConfig:
        scope = list(scope_override) if scope_override else self._get_engine_scope_ids()
        if speaker_id not in scope:
            scope.append(speaker_id)
        prof = self._detect_hardware_for_speaker(speaker_id)
        cal = self._get_speaker_calibration(speaker_id)
        enabled = bool(self.settings.get("acoustic_engine_enabled", True))
        master_vol = float(self.settings.get("master_volume", 0.75))
        pan = self._resolve_auto_pan(speaker_id, scope)

        has_cast_and_local = (
            any(not self._is_local_speaker(sid) for sid in scope)
            and any(self._is_local_speaker(sid) for sid in scope)
        )
        sync_ms = cal["delay_ms"]
        if self._is_local_speaker(speaker_id) and not cal["calibrated"] and sync_ms == 0 and has_cast_and_local:
            sync_ms = prof.default_bt_sync_ms

        return AcousticEngineConfig(
            enabled=enabled,
            profile_key=prof.key,
            channel_pan=pan,
            active_speaker_count=max(1, len(scope)),
            master_volume=master_vol,
            sync_delay_ms=sync_ms,
            room_low_db=cal["room_low_db"] if cal["calibrated"] else 0.0,
            room_high_db=cal["room_high_db"] if cal["calibrated"] else 0.0,
        )

    def _build_engine_summary(self) -> dict[str, Any]:
        scope = self._get_engine_scope_ids()
        enabled = bool(self.settings.get("acoustic_engine_enabled", True))
        master_vol = float(self.settings.get("master_volume", 0.75))
        loud_bass_db, loud_treble_db, hpf_shift = compute_iso226_loudness(master_vol)
        coupling_db = compute_coupling_compensation_db(max(1, len(scope)))

        model_counts: dict[str, dict[str, Any]] = {}
        total_piston_cm2 = 0.0
        min_ceiling = -1.2
        has_calibrated = False

        for sid in scope:
            prof = self._detect_hardware_for_speaker(sid)
            cal = self._get_speaker_calibration(sid)
            if cal["calibrated"]:
                has_calibrated = True
            total_piston_cm2 += prof.piston_area_cm2
            min_ceiling = min(min_ceiling, prof.limiter_ceiling_dbfs)
            if prof.key not in model_counts:
                model_counts[prof.key] = {
                    "key": prof.key,
                    "model": prof.display_model,
                    "driver_mm": int(round(prof.driver_mm)),
                    "hpf_hz": int(round(prof.excursion_hpf_hz + hpf_shift)),
                    "count": 0,
                }
            model_counts[prof.key]["count"] += 1

        equiv_woofer_mm = (
            int(round(20.0 * math.sqrt(total_piston_cm2 / math.pi) / 0.82))
            if total_piston_cm2 > 0
            else 0
        )

        return {
            "enabled": enabled,
            "speaker_count": len(scope),
            "total_piston_cm2": round(total_piston_cm2, 1),
            "equiv_woofer_mm": equiv_woofer_mm,
            "master_volume_pct": int(round(master_vol * 100)),
            "loudness_bass_db": round(loud_bass_db, 1),
            "loudness_treble_db": round(loud_treble_db, 1),
            "hpf_shift_hz": round(hpf_shift, 1),
            "coupling_db": round(coupling_db, 1),
            "limiter_ceiling_dbfs": round(min_ceiling, 1),
            "has_calibrated": has_calibrated,
            "models": list(model_counts.values()),
        }

    def _refresh_all_active_dsp(self) -> None:
        scope = self._get_engine_scope_ids()
        all_ids = set(scope) | set(self._active_speaker_ids) | set(self._get_all_calibrations().keys())
        for sid in all_ids:
            self.audio.update_speaker_dsp(sid, self._get_speaker_dsp_config(sid, scope_override=scope))

    def _refresh_loopback_compensation(self) -> None:
        link_win = bool(self.settings.get("link_windows_volume", False))
        auto_comp = bool(self.settings.get("auto_compensate_loopback", True))
        if link_win and auto_comp:
            self.audio.set_loopback_compensation(self.winvol.get_loopback_compensation_gain())
        else:
            self.audio.set_loopback_compensation(1.0)

    def _get_master_target_speakers(self) -> list[str]:
        return self._get_engine_scope_ids()

    def _apply_master_to_speakers_sync(self, volume: float, muted: bool) -> None:
        targets = self._get_master_target_speakers()
        with self._vol_apply_lock:
            for sid in targets:
                cal = self._get_speaker_calibration(sid)
                eff_vol = max(0.0, min(1.0, volume * cal["trim"]))
                if self._is_local_speaker(sid):
                    item = self._local_speakers.get(sid)
                    if item:
                        item["volume"] = round(eff_vol, 3)
                        item["muted"] = bool(muted)
                    lsink = self._local_sinks.get(sid)
                    if lsink:
                        lsink.set_volume(eff_vol)
                        lsink.set_muted(bool(muted))
                    continue
                rec = self.cast.get_speaker(sid)
                if not rec or not rec.online:
                    continue
                try:
                    self.cast.set_volume(sid, eff_vol)
                    if rec.muted != muted:
                        self.cast.set_muted(sid, muted)
                except Exception as exc:
                    logger.debug("Master volume apply failed for %s: %s", sid, exc)
        # Update ISO-226 volume-adaptive loudness in real time
        self._refresh_all_active_dsp()
        self._schedule_state_broadcast()

    def _on_windows_volume_changed(self, volume: float, muted: bool, _vol_db: float) -> None:
        """Called from WindowsVolumeSync thread when user adjusts Windows volume/mute keys."""
        vol = max(0.0, min(1.0, float(volume)))
        self.settings.update({"master_volume": round(vol, 3), "master_muted": bool(muted)})
        self._refresh_loopback_compensation()
        self._apply_master_to_speakers_sync(vol, bool(muted))
        self._broadcast_threadsafe({
            "type": "master_volume",
            "master_volume": round(vol, 3),
            "master_muted": bool(muted),
            "link_windows_volume": bool(self.settings.get("link_windows_volume", False)),
            "win_volume": self.winvol.get_state(),
            "engine": self._build_engine_summary(),
        })

    # ---------- Control REST API ----------

    def _build_full_state(self) -> dict[str, Any]:
        return {
            "app": {"name": __app_name__, "version": __version__, "port": self._port},
            "settings": self.settings.get_all(),
            "streaming": self._streaming_active,
            "preview": self._preview_active,
            "active_speaker_ids": list(self._active_speaker_ids),
            "audio_status": self.audio.get_status(),
            "audio_devices": self.audio.list_audio_devices(),
            "speakers": self._list_all_speakers(),
            "engine": self._build_engine_summary(),
            "win_volume": self.winvol.get_state(),
            "network_interfaces": list_local_ipv4_addresses(),
            "firewall": check_firewall_rule(self._port),
            "logs": list(self._logs),
        }

    async def _api_state(self, _request: web.Request) -> web.Response:
        state = await asyncio.to_thread(self._build_full_state)
        return web.json_response(state)

    async def _api_window_show(self, _request: web.Request) -> web.Response:
        if callable(self._on_show_window):
            try:
                self._on_show_window()
            except Exception:
                pass
        return web.json_response({"ok": True})

    async def _api_audio_devices(self, _request: web.Request) -> web.Response:
        devices = await asyncio.to_thread(self.audio.list_audio_devices, True)
        await asyncio.to_thread(self._refresh_local_outputs_cache, False)
        return web.json_response({"devices": devices})

    async def _api_discover(self, _request: web.Request) -> web.Response:
        await asyncio.to_thread(self.cast.rescan)
        await asyncio.to_thread(self._refresh_local_outputs_cache, True)
        return web.json_response({"ok": True, "speakers": self._list_all_speakers(), "engine": self._build_engine_summary()})

    async def _api_local_outputs(self, _request: web.Request) -> web.Response:
        devs = await asyncio.to_thread(self._refresh_local_outputs_cache, True)
        return web.json_response({"ok": True, "devices": devs})

    async def _api_open_bluetooth(self, _request: web.Request) -> web.Response:
        import os as _os
        try:
            _os.startfile("ms-settings:bluetooth")  # type: ignore[attr-defined]
            return web.json_response({"ok": True})
        except Exception as exc:
            return web.json_response({"ok": False, "error": str(exc)}, status=500)

    async def _api_add_local_speaker(self, request: web.Request) -> web.Response:
        body = await request.json()
        device_name = str(body.get("device_name", "")).strip()
        if not device_name:
            return web.json_response({"ok": False, "error": "Bitte ein Bluetooth-/Ausgabegerät wählen."}, status=400)
        display_name = str(body.get("name", "")).strip() or device_name

        sid = make_local_speaker_id(device_name)
        self._local_speakers[sid] = {
            "id": sid,
            "device_name": device_name,
            "name": display_name,
            "volume": 0.80,
            "muted": False,
        }
        self._save_local_speakers()

        # Auto-detect hardware profile & set smart default sync delay
        hw = self._detect_hardware_for_speaker(sid)
        cals = self._get_all_calibrations()
        cal = self._get_speaker_calibration(sid)
        cal["channel_pan"] = "center"
        cals[sid] = cal
        self.settings.update({"speaker_calibration": cals})
        self._refresh_all_active_dsp()
        self.add_log(
            f"Bluetooth-Lautsprecher erkannt: '{display_name}' → Auto-Profil '{hw.display_model}' ({hw.summary}).",
            "success",
        )
        speakers = self._list_all_speakers()
        engine = self._build_engine_summary()
        await self._broadcast({"type": "speakers", "speakers": speakers, "engine": engine})
        return web.json_response({
            "ok": True,
            "speaker_id": sid,
            "speakers": speakers,
            "engine": engine,
        })

    async def _api_remove_local_speaker(self, request: web.Request) -> web.Response:
        speaker_id = request.match_info["speaker_id"]
        lsink = self._local_sinks.pop(speaker_id, None)
        if lsink:
            self.audio.unregister_local_sink(speaker_id)
            lsink.stop()
        self._local_speakers.pop(speaker_id, None)
        self._save_local_speakers()
        self._refresh_all_active_dsp()
        speakers = self._list_all_speakers()
        engine = self._build_engine_summary()
        await self._broadcast({"type": "speakers", "speakers": speakers, "engine": engine})
        return web.json_response({"ok": True, "speakers": speakers, "engine": engine})

    async def _api_speaker_delay(self, request: web.Request) -> web.Response:
        speaker_id = request.match_info["speaker_id"]
        body = await request.json()
        delay_ms = max(0, min(MAX_USER_DELAY_MS, int(round(float(body.get("delay_ms", 0))))))
        cals = self._get_all_calibrations()
        cal = self._get_speaker_calibration(speaker_id)
        cal["delay_ms"] = delay_ms
        cals[speaker_id] = cal
        self.settings.update({"speaker_calibration": cals})
        self._refresh_all_active_dsp()
        speakers = self._list_all_speakers()
        engine = self._build_engine_summary()
        await self._broadcast({"type": "speakers", "speakers": speakers, "engine": engine})
        return web.json_response({"ok": True, "delay_ms": delay_ms, "speakers": speakers, "engine": engine})

    async def _api_add_manual(self, request: web.Request) -> web.Response:
        body = await request.json()
        host = str(body.get("host", "")).strip()
        port = int(body.get("port", 8009) or 8009)
        name = str(body.get("name", "")).strip()
        try:
            speaker = await asyncio.to_thread(self.cast.add_manual_speaker, host, port, name)
            self.settings.update({"manual_speakers": self.cast.get_manual_entries()})
            return web.json_response({
                "ok": True,
                "speaker": speaker,
                "speakers": self._list_all_speakers(),
                "engine": self._build_engine_summary(),
            })
        except Exception as exc:
            return web.json_response({"ok": False, "error": str(exc)}, status=400)

    async def _api_remove_manual(self, request: web.Request) -> web.Response:
        speaker_id = request.match_info["speaker_id"]
        entries = await asyncio.to_thread(self.cast.remove_manual_speaker, speaker_id)
        self.settings.update({"manual_speakers": entries})
        return web.json_response({
            "ok": True,
            "speakers": self._list_all_speakers(),
            "engine": self._build_engine_summary(),
        })

    async def _api_speaker_volume(self, request: web.Request) -> web.Response:
        speaker_id = request.match_info["speaker_id"]
        body = await request.json()
        vol = max(0.0, min(1.0, float(body.get("volume", 0.5))))
        master = max(0.05, float(self.settings.get("master_volume", 0.75)))
        cals = self._get_all_calibrations()
        cal = self._get_speaker_calibration(speaker_id)
        cal["trim"] = round(max(0.50, min(1.0, vol / master)), 3)
        cals[speaker_id] = cal
        self.settings.update({"speaker_calibration": cals})

        if self._is_local_speaker(speaker_id):
            item = self._local_speakers.get(speaker_id)
            if not item:
                return web.json_response({"ok": False, "error": "Lautsprecher nicht gefunden."}, status=404)
            item["volume"] = round(vol, 3)
            if vol > 0 and item["muted"]:
                item["muted"] = False
            self._save_local_speakers()
            lsink = self._local_sinks.get(speaker_id)
            if lsink:
                lsink.set_volume(vol)
                if vol > 0:
                    lsink.set_muted(False)
            await self._broadcast({"type": "speakers", "speakers": self._list_all_speakers(), "engine": self._build_engine_summary()})
            return web.json_response({"ok": True})

        try:
            speaker = await asyncio.to_thread(self.cast.set_volume, speaker_id, vol)
            return web.json_response({"ok": True, "speaker": speaker})
        except Exception as exc:
            return web.json_response({"ok": False, "error": str(exc)}, status=400)

    async def _api_speaker_mute(self, request: web.Request) -> web.Response:
        speaker_id = request.match_info["speaker_id"]
        body = await request.json()
        muted = bool(body.get("muted", False))

        if self._is_local_speaker(speaker_id):
            item = self._local_speakers.get(speaker_id)
            if not item:
                return web.json_response({"ok": False, "error": "Lautsprecher nicht gefunden."}, status=404)
            item["muted"] = muted
            self._save_local_speakers()
            lsink = self._local_sinks.get(speaker_id)
            if lsink:
                lsink.set_muted(muted)
            await self._broadcast({"type": "speakers", "speakers": self._list_all_speakers(), "engine": self._build_engine_summary()})
            return web.json_response({"ok": True})

        try:
            speaker = await asyncio.to_thread(self.cast.set_muted, speaker_id, muted)
            return web.json_response({"ok": True, "speaker": speaker})
        except Exception as exc:
            return web.json_response({"ok": False, "error": str(exc)}, status=400)

    async def _api_speaker_role(self, request: web.Request) -> web.Response:
        speaker_id = request.match_info["speaker_id"]
        body = await request.json()
        role = str(body.get("channel_pan", "center")).strip().lower()
        if role not in ("front_left", "front_right", "center", "rear_left", "rear_right"):
            return web.json_response({"ok": False, "error": "Ungültige Lautsprecher-Position."}, status=400)
        cals = self._get_all_calibrations()
        cal = self._get_speaker_calibration(speaker_id)
        cal["channel_pan"] = role
        cals[speaker_id] = cal
        self.settings.update({"speaker_calibration": cals})
        self._refresh_all_active_dsp()
        speakers = self._list_all_speakers()
        engine = self._build_engine_summary()
        await self._broadcast({"type": "speakers", "speakers": speakers, "engine": engine})
        return web.json_response({"ok": True, "speakers": speakers, "engine": engine})

    async def _api_speaker_delay(self, request: web.Request) -> web.Response:
        speaker_id = request.match_info["speaker_id"]
        body = await request.json()
        delay_ms = max(0, min(MAX_USER_DELAY_MS, int(round(float(body.get("delay_ms", 0))))))
        cals = self._get_all_calibrations()
        cal = self._get_speaker_calibration(speaker_id)
        cal["delay_ms"] = delay_ms
        cals[speaker_id] = cal
        self.settings.update({"speaker_calibration": cals})
        self._refresh_all_active_dsp()
        speakers = self._list_all_speakers()
        engine = self._build_engine_summary()
        await self._broadcast({"type": "speakers", "speakers": speakers, "engine": engine})
        return web.json_response({"ok": True, "delay_ms": delay_ms, "speakers": speakers, "engine": engine})

    async def _api_engine_toggle(self, request: web.Request) -> web.Response:
        body = await request.json()
        enabled = bool(body.get("enabled", True))
        self.settings.update({"acoustic_engine_enabled": enabled})
        self._refresh_all_active_dsp()
        engine = self._build_engine_summary()
        await self._broadcast({"type": "engine", "engine": engine})
        self.add_log(
            "Acoustic Engine (Auto-DSP) aktiviert – Hardware-Korrektur, ATSR-Bass & ISO-226 aktiv."
            if enabled
            else "Acoustic Engine im Bypass-Modus (Rohsignal zum A/B-Vergleich).",
            "success" if enabled else "info",
        )
        return web.json_response({"ok": True, "enabled": enabled, "engine": engine})

    async def _api_master_volume(self, request: web.Request) -> web.Response:
        body = await request.json()
        vol = max(0.0, min(1.0, float(body.get("volume", self.settings.get("master_volume", 0.75)))))
        muted = bool(body.get("muted", self.settings.get("master_muted", False)))

        self.settings.update({"master_volume": round(vol, 3), "master_muted": muted})

        if bool(self.settings.get("link_windows_volume", False)):
            self.winvol.set_windows_volume(vol)
            self.winvol.set_windows_muted(muted)
            self._refresh_loopback_compensation()

        await asyncio.to_thread(self._apply_master_to_speakers_sync, vol, muted)
        engine = self._build_engine_summary()
        await self._broadcast({
            "type": "master_volume",
            "master_volume": round(vol, 3),
            "master_muted": muted,
            "link_windows_volume": bool(self.settings.get("link_windows_volume", False)),
            "win_volume": self.winvol.get_state(),
            "engine": engine,
        })
        return web.json_response({
            "ok": True,
            "master_volume": round(vol, 3),
            "master_muted": muted,
            "win_volume": self.winvol.get_state(),
            "engine": engine,
        })

    async def _api_master_link_windows(self, request: web.Request) -> web.Response:
        body = await request.json()
        enabled = bool(body.get("enabled", False))
        auto_comp = bool(body.get("auto_compensate_loopback", self.settings.get("auto_compensate_loopback", True)))
        self.settings.update({
            "link_windows_volume": enabled,
            "auto_compensate_loopback": auto_comp,
        })
        self.winvol.set_enabled(enabled)

        win_st = self.winvol.get_state()
        if enabled and win_st.get("available"):
            win_vol = float(win_st.get("volume", 0.75))
            win_mute = bool(win_st.get("muted", False))
            self.settings.update({"master_volume": round(win_vol, 3), "master_muted": win_mute})
            self._refresh_loopback_compensation()
            await asyncio.to_thread(self._apply_master_to_speakers_sync, win_vol, win_mute)
            self.add_log(
                f"Master-Lautstärke mit Windows gekoppelt ({int(round(win_vol * 100))}% · {win_st.get('device_name', 'Standard')}).",
                "success",
            )
        else:
            self._refresh_loopback_compensation()
            self.add_log("Kopplung an Windows-Lautstärke deaktiviert.", "info")

        engine = self._build_engine_summary()
        await self._broadcast({
            "type": "master_volume",
            "master_volume": float(self.settings.get("master_volume", 0.75)),
            "master_muted": bool(self.settings.get("master_muted", False)),
            "link_windows_volume": enabled,
            "win_volume": self.winvol.get_state(),
            "engine": engine,
        })
        return web.json_response({
            "ok": True,
            "link_windows_volume": enabled,
            "auto_compensate_loopback": auto_comp,
            "master_volume": float(self.settings.get("master_volume", 0.75)),
            "master_muted": bool(self.settings.get("master_muted", False)),
            "win_volume": self.winvol.get_state(),
            "engine": engine,
        })

    # ---------- Smartphone HTTPS Calibration Bridge ----------

    async def _handle_phone_mic_page(self, _request: web.Request) -> web.Response:
        return web.Response(text=SMARTPHONE_MIC_HTML, content_type="text/html", charset="utf-8")

    async def _handle_phone_mic_ws(self, request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse(heartbeat=15.0, max_msg_size=1024 * 1024)
        await ws.prepare(request)
        sr = int(request.query.get("sr", "48000") or 48000)
        remote = request.remote or "Smartphone"
        self.cal_mic.on_phone_connected(remote, sample_rate=sr)
        self.add_log(f"Smartphone-Messmikrofon verbunden ({remote}, {sr} Hz).", "success")
        try:
            async for msg in ws:
                if msg.type == WSMsgType.BINARY:
                    self.cal_mic.push_phone_pcm_int16(msg.data, src_rate=sr)
                elif msg.type == WSMsgType.ERROR:
                    break
        finally:
            self.cal_mic.on_phone_disconnected()
            self.add_log("Smartphone-Messmikrofon getrennt.", "info")
        return ws

    # ---------- Ping, Walkaround & Smartphone Room Calibration APIs ----------

    async def _api_speaker_ping(self, request: web.Request) -> web.Response:
        speaker_id = request.match_info["speaker_id"]
        is_local = self._is_local_speaker(speaker_id)
        if is_local:
            item = self._local_speakers.get(speaker_id)
            if not item:
                return web.json_response({"ok": False, "error": "Lautsprecher nicht gefunden."}, status=404)
            sp_name = item["name"]
            ping_res = {"ok": True, "host": "Bluetooth / Lokal", "avg_ms": 0}
        else:
            rec = self.cast.get_speaker(speaker_id)
            if not rec:
                return web.json_response({"ok": False, "error": "Lautsprecher nicht gefunden."}, status=404)
            sp_name = rec.name
            ping_res = await asyncio.to_thread(ping_host_rtt, rec.host, 3)

        chime = generate_identify_chime("stereo")

        was_streaming = self._streaming_active
        temp_started = False
        try:
            if not was_streaming or speaker_id not in self._active_speaker_ids:
                await self.start_streaming(
                    speaker_ids=[speaker_id],
                    device_id=self.settings.get("audio_device_id"),
                    stream_format="cast_udp",
                    target_delay_ms=int(self.settings.get("target_delay_ms", 120)),
                    opus_bitrate=int(self.settings.get("opus_bitrate", 256000)),
                )
                temp_started = True
                await asyncio.sleep(0.35)

            done_ev, _ = self.audio.inject_test_signal(speaker_id, chime, mute_others=True, bypass_dsp=True)
            await asyncio.to_thread(done_ev.wait, 3.0)
            await asyncio.sleep(0.45)
        finally:
            if temp_started:
                await self.stop_streaming()

        rtt_txt = "Bluetooth/Lokal" if is_local else (f"{ping_res['avg_ms']} ms" if ping_res.get("ok") else "Timeout")
        self.add_log(f"Ping & Testton an '{sp_name}': {rtt_txt}.", "info")
        return web.json_response({"ok": True, "speaker": sp_name, "ping": ping_res})

    async def _api_cal_info(self, _request: web.Request) -> web.Response:
        bind_ip = str(self.settings.get("bind_ip", "auto"))
        lan_ip = get_route_ip_for_target() if bind_ip == "auto" else bind_ip
        phone_url = f"https://{lan_ip}:{self._cal_port}/cal-mic"
        qr_svg = make_qr_svg(phone_url) if self._cal_https_ready else ""
        devs = await asyncio.to_thread(self.audio.list_audio_devices)
        mics = [d for d in devs if d.get("kind") == "input"]
        return web.json_response({
            "ok": True,
            "https_ready": self._cal_https_ready,
            "phone_url": phone_url,
            "qr_svg": qr_svg,
            "phone_mic": self.cal_mic.get_phone_status(),
            "windows_mics": mics,
            "cal_running": self._cal_running,
        })

    async def _api_cal_reset(self, _request: web.Request) -> web.Response:
        cals = self._get_all_calibrations()
        for sid, cal in list(cals.items()):
            cal["delay_ms"] = 0
            cal["trim"] = 1.0
            cal["room_low_db"] = 0.0
            cal["room_high_db"] = 0.0
            cal["calibrated"] = False
            cals[sid] = cal
        self.settings.update({"speaker_calibration": cals})
        self._refresh_all_active_dsp()
        speakers = self._list_all_speakers()
        engine = self._build_engine_summary()
        await self._broadcast({"type": "speakers", "speakers": speakers, "engine": engine})
        self.add_log("Raum-Kalibrierung zurückgesetzt – reine Hardware-Datenbank-Profile aktiv.", "info")
        return web.json_response({"ok": True, "speakers": speakers, "engine": engine})

    def _sort_speakers_for_check(self, speaker_ids: list[str]) -> list[str]:
        return sorted(
            speaker_ids,
            key=lambda sid: (1 if self._is_local_speaker(sid) else 0, self._get_speaker_name(sid).lower()),
        )

    async def _api_cal_walkaround(self, request: web.Request) -> web.Response:
        body = await request.json() if request.can_read_body else {}
        speaker_ids = list(body.get("speaker_ids") or self._active_speaker_ids or self.settings.get("last_selected_speakers") or [])
        if not speaker_ids:
            return web.json_response({"ok": False, "error": "Bitte Lautsprecher auswählen."}, status=400)

        speaker_ids = self._sort_speakers_for_check(speaker_ids)

        was_streaming = self._streaming_active
        temp_started = False
        try:
            if not was_streaming or set(speaker_ids) != set(self._active_speaker_ids):
                await self.start_streaming(
                    speaker_ids=speaker_ids,
                    device_id=self.settings.get("audio_device_id"),
                    stream_format="cast_udp",
                    target_delay_ms=int(self.settings.get("target_delay_ms", 120)),
                    opus_bitrate=int(self.settings.get("opus_bitrate", 256000)),
                )
                temp_started = True
                await asyncio.sleep(0.45)

            total = len(speaker_ids)
            for idx, sid in enumerate(speaker_ids, 1):
                name = self._get_speaker_name(sid)
                hw = self._detect_hardware_for_speaker(sid)
                await self._broadcast({
                    "type": "cal_progress",
                    "active": True,
                    "speaker_id": sid,
                    "step": idx,
                    "total": total,
                    "label": f"Sound-Check ({idx}/{total}): {name} · {hw.display_model}",
                })
                self.add_log(f"Sound-Check ({idx}/{total}): {name} ({hw.display_model})", "info")
                chime = generate_identify_chime("stereo")
                done_ev, _ = self.audio.inject_test_signal(sid, chime, mute_others=True, bypass_dsp=True)
                await asyncio.to_thread(done_ev.wait, 3.0)
                await asyncio.sleep(0.40)
        finally:
            await self._broadcast({"type": "cal_progress", "active": False, "speaker_id": None, "label": ""})
            if temp_started:
                await self.stop_streaming()

        return web.json_response({"ok": True})

    async def _api_cal_auto(self, request: web.Request) -> web.Response:
        if self._cal_running:
            return web.json_response({"ok": False, "error": "Kalibrierung läuft bereits."}, status=409)

        body = await request.json() if request.can_read_body else {}
        speaker_ids = list(body.get("speaker_ids") or self._active_speaker_ids or self.settings.get("last_selected_speakers") or [])
        if not speaker_ids:
            return web.json_response({"ok": False, "error": "Bitte mindestens einen Lautsprecher auswählen."}, status=400)

        speaker_ids = self._sort_speakers_for_check(speaker_ids)

        mic_source = str(body.get("mic_source", "phone"))
        win_mic_id = body.get("windows_mic_id")
        auto_apply = bool(body.get("auto_apply", True))

        if mic_source == "phone" and not self.cal_mic.get_phone_status()["connected"]:
            return web.json_response(
                {"ok": False, "error": "Smartphone-Mikrofon ist nicht verbunden. Bitte QR-Code scannen und auf 'Mikrofon verbinden' tippen."},
                status=400,
            )

        self._cal_running = True
        was_streaming = self._streaming_active
        temp_started = False
        probe, chirp_tpl, sweep_tpl, offsets = generate_calibration_probe()
        probe_dur_s = len(probe) / 48000.0
        rec_dur_s = probe_dur_s + 1.55

        try:
            self.add_log(f"Starte Raum-Kalibrierung & Auto-Sync ({len(speaker_ids)} Lautsprecher, Mikrofon: {mic_source})...", "info")

            if not was_streaming or not set(speaker_ids).issubset(set(self._active_speaker_ids)):
                await self.start_streaming(
                    speaker_ids=speaker_ids,
                    device_id=self.settings.get("audio_device_id"),
                    stream_format="cast_udp",
                    target_delay_ms=int(self.settings.get("target_delay_ms", 120)),
                    opus_bitrate=int(self.settings.get("opus_bitrate", 256000)),
                )
                temp_started = True
                await asyncio.sleep(0.55)

            # Equalize ALL speakers to 60% unmuted level for accurate SPL comparison
            for sid in speaker_ids:
                if self._is_local_speaker(sid):
                    lsink = self._local_sinks.get(sid)
                    if lsink:
                        lsink.set_muted(False)
                        lsink.set_volume(0.65)
                    continue
                rec = self.cast.get_speaker(sid)
                if rec:
                    try:
                        if rec.muted:
                            await asyncio.to_thread(self.cast.set_muted, sid, False)
                        if abs(rec.volume - 0.60) > 0.02:
                            await asyncio.to_thread(self.cast.set_volume, sid, 0.60)
                    except Exception:
                        pass
            await asyncio.sleep(0.25)

            # 1. Ambient room noise floor
            await self._broadcast({
                "type": "cal_progress",
                "active": True,
                "speaker_id": None,
                "label": "Messe Umgebungsrauschen (bitte kurz ruhig bleiben)...",
            })
            if mic_source == "phone":
                self.cal_mic.start_phone_recording()
                await asyncio.sleep(0.55)
                noise_sig, _ = self.cal_mic.stop_phone_recording()
            else:
                noise_sig, _ = await asyncio.to_thread(self.cal_mic.record_windows_mic, win_mic_id, 0.55)

            noise_rms = float(np.sqrt(np.mean(noise_sig ** 2))) + 1e-9 if noise_sig.size else 1e-4
            noise_floor_db = round(20.0 * np.log10(noise_rms), 1)
            self.add_log(f"Umgebungsrauschen gemessen: {noise_floor_db} dBFS", "info")

            # 2. Measure each speaker sequentially
            measurements: list[dict[str, Any]] = []
            total = len(speaker_ids)
            for idx, sid in enumerate(speaker_ids, 1):
                is_local = self._is_local_speaker(sid)
                if is_local:
                    if sid not in self._local_speakers:
                        continue
                    sp_name = self._local_speakers[sid]["name"]
                    sp_host = "Bluetooth"
                    ping_info = {"ok": True, "avg_ms": 0}
                else:
                    rec = self.cast.get_speaker(sid)
                    if not rec:
                        continue
                    sp_name = rec.name
                    sp_host = rec.host
                    ping_info = await asyncio.to_thread(ping_host_rtt, rec.host, 3)

                hw = self._detect_hardware_for_speaker(sid)
                await self._broadcast({
                    "type": "cal_progress",
                    "active": True,
                    "speaker_id": sid,
                    "step": idx,
                    "total": total,
                    "label": f"Messe ({idx}/{total}): {sp_name} · {hw.display_model}",
                })
                self.add_log(f"Messe ({idx}/{total}) '{sp_name}' ({hw.display_model} · {sp_host})...", "info")

                if mic_source == "phone":
                    rec_start = self.cal_mic.start_phone_recording()
                    await asyncio.sleep(0.10)
                    done_ev, get_send_ts = self.audio.inject_test_signal(sid, probe, mute_others=True, bypass_dsp=True)
                    await asyncio.to_thread(done_ev.wait, probe_dur_s + 2.0)
                    await asyncio.sleep(1.25)
                    recorded, _ = self.cal_mic.stop_phone_recording()
                    send_ts = get_send_ts()
                else:
                    async def _delayed_inject() -> float:
                        await asyncio.sleep(0.12)
                        done_ev, get_send_ts = self.audio.inject_test_signal(sid, probe, mute_others=True, bypass_dsp=True)
                        await asyncio.to_thread(done_ev.wait, probe_dur_s + 2.0)
                        return get_send_ts()

                    rec_task = asyncio.to_thread(self.cal_mic.record_windows_mic, win_mic_id, rec_dur_s)
                    inj_task = asyncio.create_task(_delayed_inject())
                    (recorded, rec_start), send_ts = await asyncio.gather(rec_task, inj_task)

                analysis = await asyncio.to_thread(
                    analyze_recorded_probe,
                    recorded,
                    rec_start,
                    send_ts,
                    chirp_tpl,
                    sweep_tpl,
                    offsets,
                    noise_floor_db,
                )
                entry = {
                    "speaker_id": sid,
                    "name": sp_name,
                    "model": hw.display_model,
                    "host": sp_host,
                    "ping_ms": ping_info.get("avg_ms") if ping_info.get("ok") else None,
                    **analysis,
                }
                measurements.append(entry)
                if analysis.get("ok"):
                    self.add_log(
                        f"  ✓ {sp_name}: Latenz {analysis['arrival_ms']} ms | Pegel {analysis['spl_dbfs']} dBFS | Raum Low/High {analysis['bands_rel_db']['low']:+.1f}/{analysis['bands_rel_db']['high']:+.1f} dB",
                        "success",
                    )
                else:
                    self.add_log(f"  ! {sp_name}: {analysis.get('error', 'Messung fehlgeschlagen')}", "warn")
                await asyncio.sleep(0.25)

            # 3. Feed measured sync delay, role-aware trim & room overlay directly into the Acoustic Engine
            scope = self._get_engine_scope_ids()
            role_map = {sid: self._resolve_auto_pan(sid, scope) for sid in speaker_ids}
            recommendations = compute_room_correction(measurements, role_map=role_map)
            if auto_apply and recommendations:
                cals = self._get_all_calibrations()
                for sid, rec_vals in recommendations.items():
                    cal = self._get_speaker_calibration(sid)
                    cal.update(rec_vals)
                    cals[sid] = cal
                self.settings.update({"speaker_calibration": cals})
                self._refresh_all_active_dsp()
                speakers = self._list_all_speakers()
                engine = self._build_engine_summary()
                await self._broadcast({"type": "speakers", "speakers": speakers, "engine": engine})
                self.add_log("Raum-Kalibrierung & Millisekunden-Sync in die Acoustic Engine übernommen!", "success")

            return web.json_response({
                "ok": True,
                "noise_floor_db": noise_floor_db,
                "measurements": measurements,
                "recommendations": recommendations,
                "applied": bool(auto_apply and recommendations),
                "speakers": self._list_all_speakers(),
                "engine": self._build_engine_summary(),
            })
        finally:
            self._cal_running = False
            await self._broadcast({"type": "cal_progress", "active": False, "speaker_id": None, "label": ""})
            if temp_started:
                await self.stop_streaming()

    async def _api_audio_gain(self, request: web.Request) -> web.Response:
        body = await request.json()
        gain = max(0, min(200, int(body.get("gain_percent", 100))))
        self.audio.set_gain_percent(gain)
        self.settings.update({"gain_percent": gain})
        return web.json_response({"ok": True, "gain_percent": gain})

    async def _api_audio_preview(self, request: web.Request) -> web.Response:
        body = await request.json()
        enabled = bool(body.get("enabled", False))
        device_id = body.get("device_id", self.settings.get("audio_device_id"))
        device_name = body.get("device_name", self.settings.get("audio_device_name"))
        if self._streaming_active:
            return web.json_response({"ok": True, "preview": False, "streaming": True})
        try:
            if enabled:
                await asyncio.to_thread(self.audio.stop)
                await asyncio.to_thread(self.audio.start, device_id, device_name)
                self._preview_active = True
            else:
                await asyncio.to_thread(self.audio.stop)
                self._preview_active = False
            return web.json_response({"ok": True, "preview": self._preview_active, "audio_status": self.audio.get_status()})
        except Exception as exc:
            self._preview_active = False
            return web.json_response({"ok": False, "error": str(exc)}, status=400)

    async def _api_settings(self, request: web.Request) -> web.Response:
        body = await request.json()
        updated = self.settings.update(body)
        self.audio.configure(
            stream_format=updated["stream_format"],
            mp3_bitrate=updated["mp3_bitrate"],
            preroll_ms=updated["preroll_ms"],
            gain_percent=updated["gain_percent"],
            opus_bitrate=updated.get("opus_bitrate", 128000),
        )
        return web.json_response({"ok": True, "settings": updated})

    async def _api_firewall_add(self, _request: web.Request) -> web.Response:
        res = await asyncio.to_thread(request_add_firewall_rule, self._port)
        fw = check_firewall_rule(self._port)
        if res.get("success"):
            self.add_log(f"Windows-Firewall-Regel für Port {self._port} (Privates Netzwerk) erstellt.", "success")
        else:
            self.add_log(f"Firewall-Regel nicht erstellt: {res.get('error', '')}", "warn")
        return web.json_response({"ok": bool(res.get("success")), "result": res, "firewall": fw})

    async def _api_stream_start(self, request: web.Request) -> web.Response:
        body = await request.json()
        speaker_ids: list[str] = list(body.get("speaker_ids") or [])
        if not speaker_ids:
            return web.json_response({"ok": False, "error": "Bitte mindestens einen Lautsprecher auswählen."}, status=400)

        stream_format = str(body.get("stream_format") or self.settings.get("stream_format", "cast_udp"))
        mp3_bitrate = int(body.get("mp3_bitrate") or self.settings.get("mp3_bitrate", 320))
        opus_bitrate = int(body.get("opus_bitrate") or self.settings.get("opus_bitrate", 128000))
        target_delay_ms = int(
            body["target_delay_ms"] if "target_delay_ms" in body else self.settings.get("target_delay_ms", 120)
        )
        device_id = body.get("device_id", self.settings.get("audio_device_id"))
        device_name = body.get("device_name", self.settings.get("audio_device_name"))

        self.settings.update({
            "stream_format": stream_format,
            "mp3_bitrate": mp3_bitrate,
            "opus_bitrate": opus_bitrate,
            "target_delay_ms": target_delay_ms,
            "audio_device_id": device_id,
            "audio_device_name": str(device_name or ""),
            "last_selected_speakers": speaker_ids,
        })

        self.audio.configure(
            stream_format=stream_format,
            mp3_bitrate=mp3_bitrate,
            preroll_ms=self.settings.get("preroll_ms", 80),
            gain_percent=self.settings.get("gain_percent", 100),
            opus_bitrate=opus_bitrate,
        )

        try:
            await self.start_streaming(
                speaker_ids=speaker_ids,
                device_id=device_id,
                device_name=device_name,
                stream_format=stream_format,
                target_delay_ms=target_delay_ms,
                opus_bitrate=opus_bitrate,
            )
            return web.json_response({
                "ok": True,
                "streaming": self._streaming_active,
                "active_speaker_ids": self._active_speaker_ids,
                "audio_status": self.audio.get_status(),
                "speakers": self._list_all_speakers(),
                "engine": self._build_engine_summary(),
            })
        except Exception as exc:
            await self.stop_streaming()
            return web.json_response({"ok": False, "error": str(exc)}, status=500)

    async def _api_stream_stop(self, _request: web.Request) -> web.Response:
        await self.stop_streaming()
        return web.json_response({
            "ok": True,
            "streaming": False,
            "speakers": self._list_all_speakers(),
            "engine": self._build_engine_summary(),
        })

    # ---------- High-Level Start / Stop ----------

    async def start_streaming(
        self,
        speaker_ids: list[str],
        device_id: int | None,
        stream_format: str,
        target_delay_ms: int = 120,
        opus_bitrate: int = 128000,
        device_name: str | None = None,
    ) -> None:
        if self._streaming_active or self._preview_active:
            await self.stop_streaming()

        self._active_token = secrets.token_hex(8)
        eff_dev_name = device_name if device_name is not None else self.settings.get("audio_device_name")
        await asyncio.to_thread(self.audio.start, device_id, eff_dev_name)
        self._streaming_active = True
        self._preview_active = False
        self._active_speaker_ids = list(speaker_ids)
        self._refresh_loopback_compensation()

        bind_ip = str(self.settings.get("bind_ip", "auto"))

        if stream_format != "cast_udp":
            await asyncio.sleep(0.10)

        errors: list[str] = []
        started_any = False

        async def _cast_http_fallback(sid: str, rec: Any, fmt: str) -> None:
            nonlocal started_any
            ext = "mp3" if fmt == "mp3" else "wav"
            ctype = "audio/mpeg" if ext == "mp3" else "audio/wav"
            lan_ip = get_route_ip_for_target(rec.host, rec.port) if bind_ip == "auto" else bind_ip
            from urllib.parse import quote
            stream_url = f"http://{lan_ip}:{self._port}/stream/{self._active_token}/{quote(sid, safe='')}.{ext}"
            thumb_url = f"http://{lan_ip}:{self._port}/cover.png"
            await asyncio.to_thread(
                self.cast.start_casting,
                sid,
                stream_url,
                ctype,
                thumb_url,
                "PC Audio (NestCast Studio)",
            )
            started_any = True

        async def _cast_one(sid: str) -> None:
            nonlocal started_any
            dsp_cfg = self._get_speaker_dsp_config(sid)

            # Local / Bluetooth Audio Output Speaker (e.g. Amazon Echo Show 5 Subwoofer)
            if self._is_local_speaker(sid):
                item = self._local_speakers.get(sid)
                if not item:
                    errors.append(f"Lokaler Lautsprecher {sid} nicht gefunden.")
                    return
                # Feedback safety check: prevent outputting to the exact same WASAPI Loopback device being captured
                cap_name = self.audio.get_status().get("device_name", "").strip().lower()
                out_name = item["device_name"].strip().lower()
                if self.audio.is_capturing_loopback and cap_name and (cap_name == out_name or cap_name in out_name or out_name in cap_name):
                    msg = f"'{item['name']}' ist identisch mit der WASAPI-Aufnahmequelle – bitte eine andere Aufnahmequelle (z. B. Realtek Digital Output) wählen!"
                    self.add_log(msg, "error")
                    errors.append(msg)
                    return
                try:
                    lsink = LocalAudioOutputSink(
                        speaker_id=sid,
                        device_name=item["device_name"],
                        volume=item["volume"],
                        muted=item["muted"],
                    )
                    dev_info = await asyncio.to_thread(lsink.start)
                    self._local_sinks[sid] = lsink
                    self.audio.register_local_sink(
                        sid,
                        lsink.push_stereo_block,
                        lsink.get_stats,
                        dsp_config=dsp_cfg,
                    )
                    hw = self._detect_hardware_for_speaker(sid)
                    self.add_log(
                        f"Acoustic Engine aktiv auf '{item['name']}' ({hw.display_model} · {dev_info['sample_rate']} Hz): HPF {int(hw.excursion_hpf_hz)} Hz · ATSR Bass · Sync +{dsp_cfg.sync_delay_ms} ms",
                        "success",
                    )
                    started_any = True
                except Exception as exc:
                    self.add_log(f"Fehler auf '{item['name']}': {exc}", "error")
                    errors.append(f"{item['name']}: {exc}")
                return

            rec = self.cast.get_speaker(sid)
            if not rec:
                errors.append(f"Lautsprecher {sid} nicht gefunden.")
                return

            if stream_format == "cast_udp":
                try:
                    sender = await asyncio.to_thread(
                        self.cast.start_casting_udp,
                        sid,
                        target_delay_ms,
                        opus_bitrate,
                    )
                    self.audio.register_opus_sink(
                        sid,
                        sender.send_opus_frame,
                        sender.get_stats,
                        dsp_config=dsp_cfg,
                    )
                    hw = self._detect_hardware_for_speaker(sid)
                    self.add_log(
                        f"Acoustic Engine aktiv auf '{rec.name}' ({hw.display_model}): HPF {int(hw.excursion_hpf_hz)} Hz · ATSR Bass · {len(hw.peq_bands)}-Band Auto-PEQ",
                        "info",
                    )
                    started_any = True
                    return
                except Exception as exc:
                    self.add_log(
                        f"Cast-UDP auf '{rec.name}' fehlgeschlagen ({exc}) – automatischer Fallback auf HTTP-WAV...",
                        "warn",
                    )
                    try:
                        await _cast_http_fallback(sid, rec, "wav")
                        return
                    except Exception as fb_exc:
                        self.add_log(f"HTTP-Fallback auf '{rec.name}' ebenfalls fehlgeschlagen: {fb_exc}", "error")
                        errors.append(f"{rec.name}: {exc}")
                        return

            try:
                await _cast_http_fallback(sid, rec, stream_format)
            except Exception as exc:
                self.add_log(f"Fehler bei '{rec.name}': {exc}", "error")
                errors.append(f"{rec.name}: {exc}")

        await asyncio.gather(*(_cast_one(sid) for sid in speaker_ids))

        if not started_any:
            raise RuntimeError(" ; ".join(errors) or "Kein Lautsprecher konnte verbunden werden.")

        # Apply linked Master Volume immediately on stream start so all speakers start balanced
        if bool(self.settings.get("link_windows_volume", False)):
            m_vol = float(self.settings.get("master_volume", 0.75))
            m_mute = bool(self.settings.get("master_muted", False))
            await asyncio.to_thread(self._apply_master_to_speakers_sync, m_vol, m_mute)

        await self._broadcast({
            "type": "stream_state",
            "streaming": True,
            "active_speaker_ids": self._active_speaker_ids,
            "speakers": self._list_all_speakers(),
            "engine": self._build_engine_summary(),
        })

    async def stop_streaming(self) -> None:
        self._streaming_active = False
        self._preview_active = False
        self._active_speaker_ids = []
        self.audio.clear_opus_sinks()
        self.audio.clear_local_sinks()
        for lsink in list(self._local_sinks.values()):
            try:
                await asyncio.to_thread(lsink.stop)
            except Exception:
                pass
        self._local_sinks.clear()
        await asyncio.to_thread(self.cast.stop_all_casting)
        await asyncio.to_thread(self.audio.stop)
        await self._broadcast({
            "type": "stream_state",
            "streaming": False,
            "active_speaker_ids": [],
            "speakers": self._list_all_speakers(),
            "engine": self._build_engine_summary(),
        })

    def stop_streaming_sync(self) -> None:
        if self._loop and self._loop.is_running():
            fut = asyncio.run_coroutine_threadsafe(self.stop_streaming(), self._loop)
            try:
                fut.result(timeout=5.0)
            except Exception:
                pass
        else:
            self.cast.stop_all_casting()
            self.audio.stop()

    def shutdown(self) -> None:
        self._streaming_active = False
        self._preview_active = False
        for lsink in list(self._local_sinks.values()):
            try:
                lsink.stop()
            except Exception:
                pass
        self._local_sinks.clear()
        try:
            self.winvol.stop()
        except Exception:
            pass
        try:
            self.cast.shutdown()
        except Exception:
            pass
        try:
            self.audio.stop()
        except Exception:
            pass
        try:
            shutdown_pa()
        except Exception:
            pass
        if self._loop and self._stop_event and self._loop.is_running():
            self._loop.call_soon_threadsafe(self._stop_event.set)
        if self._server_thread and self._server_thread.is_alive():
            self._server_thread.join(timeout=3.0)
