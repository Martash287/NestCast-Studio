"""Native Google Cast Streaming v2 (Ultra-Low-Latency UDP/RTP + Opus + AES-128-CTR + RTCP).

Implements Google's built-in Cast Mirroring protocol (App IDs 85CDB22F for audio-only
speakers and 0F5096E8 for video+audio receivers, signaling on urn:x-cast:com.google.cast.webrtc)
compatible with OpenScreen / Chromium Cast Streaming receivers.

Typical end-to-end audio latency: ~100–300 ms (vs ~3,000–8,000 ms on HTTP Default Media Receiver).
No custom receiver App ID, no cloud server, and no inbound TCP firewall rule required.
"""

from __future__ import annotations

import logging
import os
import secrets
import socket
import struct
import threading
import time
from dataclasses import dataclass
from typing import Any

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from pychromecast.controllers import BaseController

logger = logging.getLogger("nestcast.rtp")

APP_MIRRORING_AUDIO_ONLY = "85CDB22F"
APP_MIRRORING_AUDIO_VIDEO = "0F5096E8"
WEBRTC_NAMESPACE = "urn:x-cast:com.google.cast.webrtc"

OPUS_SAMPLE_RATE = 48000
OPUS_CHANNELS = 2
OPUS_SAMPLES_PER_FRAME = 480  # 10 ms @ 48 kHz
RTP_PAYLOAD_TYPE_OPUS = 127

NTP_EPOCH_OFFSET_SECS = 2_208_988_800
HISTORY_FRAMES = 120          # OpenScreen kMaxUnackedFrames (< 128 wrap window)
MIN_RESEND_INTERVAL_S = 0.02  # 20 ms minimum between retransmits
RTCP_SR_INTERVAL_S = 0.5      # Required every 500 ms or receiver terminates session
RTCP_PT_SR = 200
RTCP_PT_PSFB = 206
RTCP_FMT_CAST = 15
CAST_FEEDBACK_MAGIC = 0x43415354  # b"CAST"
ALL_PACKETS_LOST = 0xFFFF


@dataclass
class MirroringOfferConfig:
    ssrc: int
    aes_key: bytes      # 16 bytes
    aes_iv_mask: bytes  # 16 bytes
    target_delay_ms: int = 120
    bitrate: int = 128000
    payload_type: int = RTP_PAYLOAD_TYPE_OPUS

    @classmethod
    def generate(cls, target_delay_ms: int = 120, bitrate: int = 128000) -> MirroringOfferConfig:
        ssrc = (secrets.randbits(31) | 1)
        return cls(
            ssrc=ssrc,
            aes_key=os.urandom(16),
            aes_iv_mask=os.urandom(16),
            target_delay_ms=max(0, min(1000, int(target_delay_ms))),
            bitrate=int(bitrate),
        )

    def to_offer_json(self, seq_num: int) -> dict[str, Any]:
        return {
            "type": "OFFER",
            "seqNum": seq_num,
            "offer": {
                "castMode": "mirroring",
                "supportedStreams": [
                    {
                        "index": 0,
                        "type": "audio_source",
                        "codecName": "opus",
                        "codecParameter": "",
                        "rtpProfile": "cast",
                        "rtpPayloadType": self.payload_type,
                        "ssrc": self.ssrc,
                        "targetDelay": self.target_delay_ms,
                        "aesKey": self.aes_key.hex(),
                        "aesIvMask": self.aes_iv_mask.hex(),
                        "timeBase": f"1/{OPUS_SAMPLE_RATE}",
                        "receiverRtcpEventLog": False,
                        "bitRate": self.bitrate,
                        "channels": OPUS_CHANNELS,
                    }
                ],
            },
        }


class CastMirroringController(BaseController):
    """pychromecast controller for urn:x-cast:com.google.cast.webrtc OFFER/ANSWER signaling."""

    def __init__(self, app_id: str = APP_MIRRORING_AUDIO_ONLY) -> None:
        super().__init__(
            namespace=WEBRTC_NAMESPACE,
            supporting_app_id=app_id,
            target_platform=False,
            app_must_match=False,
        )
        self._seq_counter = 0
        self._lock = threading.Lock()
        self._pending_seq: int | None = None
        self._answer_event = threading.Event()
        self._answer_data: dict[str, Any] | None = None

    def receive_message(self, _message: Any, data: dict[str, Any]) -> bool:
        msg_type = data.get("type")
        if msg_type == "ANSWER":
            with self._lock:
                if self._pending_seq is None or data.get("seqNum") in (None, self._pending_seq):
                    self._answer_data = data
                    self._answer_event.set()
            return True
        return False

    def send_offer(self, offer: MirroringOfferConfig, timeout: float = 6.0) -> dict[str, Any]:
        """Send Cast Streaming OFFER over the active mirroring transport and await ANSWER."""
        with self._lock:
            self._seq_counter += 1
            seq_num = self._seq_counter
            self._pending_seq = seq_num
            self._answer_data = None
            self._answer_event.clear()

        payload = offer.to_offer_json(seq_num)
        logger.debug("Sending Cast OFFER seqNum=%d ssrc=%d delay=%dms", seq_num, offer.ssrc, offer.target_delay_ms)

        sc = self._socket_client
        if sc is None:
            raise RuntimeError("CastMirroringController ist nicht am SocketClient registriert.")

        dest_id = sc.destination_id
        if not dest_id and sc.receiver_controller.status:
            dest_id = sc.receiver_controller.status.transport_id
        if not dest_id:
            raise RuntimeError("Keine aktive transportId für Cast-Mirroring gefunden.")

        # Ensure the virtual transport channel is CONNECTed even if firmware omits webrtc from status.namespaces
        sc._ensure_channel_connected(dest_id)
        sc.send_message(dest_id, WEBRTC_NAMESPACE, payload, no_add_request_id=True)

        if not self._answer_event.wait(timeout=timeout):
            raise TimeoutError("Keine ANSWER-Antwort vom Cast-Empfänger erhalten.")

        with self._lock:
            ans_msg = self._answer_data or {}

        if ans_msg.get("result") != "ok":
            raise RuntimeError(f"Cast-Empfänger lehnte OFFER ab: {ans_msg}")

        ans = ans_msg.get("answer") or {}
        udp_port = int(ans.get("udpPort") or 0)
        if not (1 <= udp_port <= 65535):
            raise RuntimeError(f"Ungültiger UDP-Port in ANSWER: {ans_msg}")

        send_indexes = list(ans.get("sendIndexes") or [])
        if 0 not in send_indexes:
            raise RuntimeError(f"Audiostream wurde vom Empfänger nicht akzeptiert (sendIndexes={send_indexes}).")

        return {
            "udp_port": udp_port,
            "send_indexes": send_indexes,
            "ssrcs": list(ans.get("ssrcs") or []),
        }


def compute_cast_aes_nonce(frame_id: int, aes_iv_mask: bytes) -> bytes:
    """OpenScreen FrameCrypto nonce: 8 zero bytes + BE u32 frame_id + 4 zero bytes, XOR iv_mask."""
    raw = b"\x00\x00\x00\x00\x00\x00\x00\x00" + struct.pack("!I", frame_id & 0xFFFFFFFF) + b"\x00\x00\x00\x00"
    return bytes(a ^ b for a, b in zip(raw, aes_iv_mask))


def encrypt_cast_frame(data: bytes, frame_id: int, aes_key: bytes, aes_iv_mask: bytes) -> bytes:
    """Encrypt an encoded Opus frame using AES-128-CTR per OpenScreen FrameCrypto."""
    nonce = compute_cast_aes_nonce(frame_id, aes_iv_mask)
    cipher = Cipher(algorithms.AES(aes_key), modes.CTR(nonce))
    enc = cipher.encryptor()
    return enc.update(data) + enc.finalize()


def build_cast_rtp_packet(
    encrypted_payload: bytes,
    frame_id: int,
    ssrc: int,
    payload_type: int = RTP_PAYLOAD_TYPE_OPUS,
) -> bytes:
    """Construct a 12-byte RTP header + 7-byte Cast header + encrypted single-packet Opus frame."""
    v_p_x_cc = 0x80
    m_pt = 0x80 | (payload_type & 0x7F)  # Marker bit set (1 Opus frame = 1 UDP packet)
    seq = frame_id & 0xFFFF
    rtp_ts = (frame_id * OPUS_SAMPLES_PER_FRAME) & 0xFFFFFFFF
    fid8 = frame_id & 0xFF
    cast_flags = 0x80 | 0x40  # kRtpKeyFrameBitMask | kRtpHasReferenceFrameIdBitMask
    header = struct.pack(
        "!BBHIIBBHHB",
        v_p_x_cc,
        m_pt,
        seq,
        rtp_ts,
        ssrc & 0xFFFFFFFF,
        cast_flags,
        fid8,
        0,     # packet_id = 0
        0,     # max_packet_id = 0
        fid8,  # referenced_frame_id = frame_id (independent audio frame)
    )
    return header + encrypted_payload


def build_rtcp_sender_report(ssrc: int, frame_id: int, octet_count: int, now_sec: float | None = None) -> bytes:
    """Construct a 28-byte RFC 3550 RTCP Sender Report (PT=200) required by Cast receivers."""
    t = time.time() if now_sec is None else now_sec
    whole_sec = int(t)
    frac_sec = t - whole_sec
    ntp_sec = (whole_sec + NTP_EPOCH_OFFSET_SECS) & 0xFFFFFFFF
    ntp_frac = int(frac_sec * (1 << 32)) & 0xFFFFFFFF
    rtp_ts = (frame_id * OPUS_SAMPLES_PER_FRAME) & 0xFFFFFFFF
    return struct.pack(
        "!BBHIIIIII",
        0x80,  # V=2, P=0, RC=0
        RTCP_PT_SR,
        6,     # length in 32-bit words minus 1 (28 / 4 - 1 = 6)
        ssrc & 0xFFFFFFFF,
        ntp_sec,
        ntp_frac,
        rtp_ts,
        frame_id & 0xFFFFFFFF,
        octet_count & 0xFFFFFFFF,
    )


def _expand_le(max_val: int, truncated_u8: int) -> int:
    """Greatest 32-bit frame ID <= max_val whose low 8 bits equal truncated_u8."""
    diff = ((max_val & 0xFF) - (truncated_u8 & 0xFF)) & 0xFF
    return (max_val - diff) & 0xFFFFFFFF


def parse_cast_nacks(buf: bytes, expected_ssrc: int, last_sent_frame_id: int) -> list[int]:
    """Parse Cast Feedback NACKs (PT=206, FMT=15, magic='CAST') from a compound RTCP packet."""
    pos = 0
    total = len(buf)
    checkpoint: int | None = None
    nacked: list[int] = []

    while pos < total:
        if pos + 4 > total or (buf[pos] >> 5) != 0b100:
            return []
        fmt = buf[pos] & 0x1F
        pt = buf[pos + 1]
        payload_len = struct.unpack_from("!H", buf, pos + 2)[0] * 4
        payload_start = pos + 4
        payload_end = payload_start + payload_len
        if payload_end > total:
            return []
        payload = buf[payload_start:payload_end]
        pos = payload_end

        if pt != RTCP_PT_PSFB or fmt != RTCP_FMT_CAST:
            continue
        if len(payload) < 16:
            return []
        media_ssrc = struct.unpack_from("!I", payload, 4)[0]
        if media_ssrc != (expected_ssrc & 0xFFFFFFFF):
            continue
        magic = struct.unpack_from("!I", payload, 8)[0]
        if magic != CAST_FEEDBACK_MAGIC:
            return []

        ck = _expand_le(last_sent_frame_id, payload[12])
        loss_fields = payload[13]
        if checkpoint is not None:
            # Signed 32-bit comparison for wrap-around safety
            delta = (ck - checkpoint) & 0xFFFFFFFF
            if delta >= 0x80000000:
                continue
        checkpoint = ck
        nacked.clear()

        if 16 + loss_fields * 4 > len(payload):
            return []
        for i in range(loss_fields):
            off = 16 + i * 4
            fid_low = payload[off]
            pkt_id = struct.unpack_from("!H", payload, off + 1)[0]
            if pkt_id == 0 or pkt_id == ALL_PACKETS_LOST:
                fid = _expand_le((ck + 256) & 0xFFFFFFFF, fid_low)
                nacked.append(fid)

    return nacked


class CastRtpSender:
    """Real-time UDP Cast RTP sender with 500ms RTCP Sender Reports and NACK retransmissions."""

    def __init__(
        self,
        speaker_id: str,
        host: str,
        udp_port: int,
        offer: MirroringOfferConfig,
    ) -> None:
        self.speaker_id = speaker_id
        self.host = host
        self.udp_port = int(udp_port)
        self.offer = offer

        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock.bind(("0.0.0.0", 0))
        self._sock.settimeout(0.2)
        self._dest = (self.host, self.udp_port)

        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._frame_id = 0
        self._octet_count = 0
        self._bytes_sent = 0
        self._retransmits = 0
        self._last_sent_id: int | None = None
        self._history: list[tuple[int, bytes, float] | None] = [None] * HISTORY_FRAMES

        self._rtcp_thread: threading.Thread | None = None
        self._nack_thread: threading.Thread | None = None

    def start(self) -> None:
        self._stop_event.clear()
        self._rtcp_thread = threading.Thread(
            target=self._rtcp_sr_loop,
            name=f"NestCast-RTCP-SR-{self.host}",
            daemon=True,
        )
        self._nack_thread = threading.Thread(
            target=self._nack_loop,
            name=f"NestCast-RTCP-NACK-{self.host}",
            daemon=True,
        )
        self._rtcp_thread.start()
        self._nack_thread.start()

    def send_opus_frame(self, opus_bytes: bytes) -> None:
        if self._stop_event.is_set() or not opus_bytes:
            return

        with self._lock:
            fid = self._frame_id
            enc = encrypt_cast_frame(opus_bytes, fid, self.offer.aes_key, self.offer.aes_iv_mask)
            pkt = build_cast_rtp_packet(enc, fid, self.offer.ssrc, self.offer.payload_type)

            try:
                self._sock.sendto(pkt, self._dest)
            except OSError:
                # Never advance frame_id on send failure (avoids AES-CTR desync)
                return

            self._history[fid % HISTORY_FRAMES] = (fid, pkt, time.monotonic())
            self._last_sent_id = fid
            self._frame_id = (fid + 1) & 0xFFFFFFFF
            self._octet_count += len(opus_bytes)
            self._bytes_sent += len(pkt)

    def _rtcp_sr_loop(self) -> None:
        while not self._stop_event.is_set():
            with self._lock:
                fid = self._frame_id
                octets = self._octet_count
            sr = build_rtcp_sender_report(self.offer.ssrc, fid, octets)
            try:
                self._sock.sendto(sr, self._dest)
            except OSError:
                pass
            self._stop_event.wait(RTCP_SR_INTERVAL_S)

    def _nack_loop(self) -> None:
        try:
            peer_ip = socket.gethostbyname(self.host)
        except OSError:
            return

        while not self._stop_event.is_set():
            try:
                data, addr = self._sock.recvfrom(1500)
            except socket.timeout:
                continue
            except OSError:
                break

            if addr[0] != peer_ip:
                continue

            now = time.monotonic()
            with self._lock:
                if self._last_sent_id is None:
                    continue
                nacked_ids = parse_cast_nacks(data, self.offer.ssrc, self._last_sent_id)
                for fid in nacked_ids:
                    slot = self._history[fid % HISTORY_FRAMES]
                    if slot is None or slot[0] != fid:
                        continue
                    _, pkt, sent_at = slot
                    if now - sent_at < MIN_RESEND_INTERVAL_S:
                        continue
                    try:
                        self._sock.sendto(pkt, self._dest)
                        self._history[fid % HISTORY_FRAMES] = (fid, pkt, now)
                        self._retransmits += 1
                        self._bytes_sent += len(pkt)
                    except OSError:
                        pass

    def get_stats(self) -> dict[str, Any]:
        with self._lock:
            return {
                "id": self.speaker_id,
                "format": "opus-udp",
                "ip": self.host,
                "udp_port": self.udp_port,
                "packets_sent": self._frame_id,
                "bytes_sent": self._bytes_sent,
                "dropped": self._retransmits,
            }

    def stop(self) -> None:
        if self._stop_event.is_set():
            return
        self._stop_event.set()
        try:
            self._sock.close()
        except OSError:
            pass
        if self._rtcp_thread and self._rtcp_thread.is_alive():
            self._rtcp_thread.join(timeout=1.0)
        if self._nack_thread and self._nack_thread.is_alive():
            self._nack_thread.join(timeout=1.0)
