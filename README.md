# NestCast Studio

**Driver-free, 100% local Windows system-audio streamer for Google Nest / Google Home / Chromecast and Amazon Echo / Bluetooth speakers — featuring ultra-low-latency Cast UDP (Opus), a hardware-driven 5.0 Nearfield Auto Acoustic DSP Engine, and Smartphone-Mic Room Calibration.**

> **Deutsch:** Kostenloses, komplett lokales Windows-Tool (ohne Cloud, ohne virtuelle Audiotreiber), um PC-Ton für Videos & Musik nahezu verzögerungsfrei auf Google-Nest-/Chromecast- und Bluetooth-/Echo-Lautsprecher zu streamen – inkl. 5.0-Raum-DSP, Live-Sync und Raum-Kalibrierung per Smartphone-Mikrofon.

---

## Why NestCast Studio?

Most Windows-to-Chromecast audio tools rely on virtual kernel audio drivers, paid trials, or high-latency HTTP streams (~5–8 seconds delay). **NestCast Studio** solves all three:

- **Zero Virtual Drivers (WASAPI Loopback):** Captures Windows system audio natively via `PyAudioWPatch` — no VB-Cable, no Equalizer APO, no reboot required.
- **Ultra-Low-Latency Cast UDP (`~100–250 ms`):** Implements Google's native Cast Streaming Mirroring protocol (`85CDB22F`, 10 ms Opus frames, AES-128-CTR, RTCP Sender Reports & NACK retransmission) with configurable bitrate (`128 / 192 / 256 kbps`) and target buffer (`0–400 ms`). Includes automatic HTTP WAV/MP3 fallback for speaker groups.
- **Hybrid Multi-Room (Google Cast + Bluetooth/Echo):** Stream simultaneously to Wi-Fi Google Home/Nest speakers **and** Windows Bluetooth/local speakers (e.g., Amazon Echo Show 5 as a dedicated Monitor Center channel).
- **Hardware-Driven 5.0 Auto Acoustic DSP Engine:**
  - True 5.0 nearfield spatial roles (`FL`, `FC`, `FR`, `RL`, `RR`) with **phase-coherent mono bass coupling below 160 Hz** and natural stereo/center/ambient-rear separation above 160 Hz.
  - Dedicated **Monitor-Center vocal voicing** (108 Hz excursion relief HPF + under-monitor de-mud + vocal clarity lift) and **Rear Surround Fill** (attenuates dry dialogue behind the listener while expanding music/ambience).
  - **ATSR Psychoacoustic Virtual Bass** (synthesizes clean 2nd/3rd harmonics for compact 40–45 mm smart-speaker drivers), 24 dB/oct excursion-protection HPF, hardware-matched multi-band PEQ (Google Home Mini, Nest Mini, Nest Audio, Nest Hub, Echo Show 5, Echo Dot), ISO 226 dynamic loudness, and transparent anti-limiter protection.
- **Millisecond Acoustic Sync & Smartphone Room Calibration:**
  - Built-in live per-speaker sync stepper (`0–900 ms`, click-free without restarting the stream).
  - 1-click **Auto Room Calibration** via smartphone browser mic (local HTTPS QR code) or Windows mic — measures exact acoustic arrival latency (`±1 ms`), Haas front-precedence alignment, role-aware SPL trims, and gentle room boundary EQ.
- **100% Local, Private & Game-Friendly:**
  - Zero cloud servers, zero telemetry, zero GPU usage (WebView2 runs GPU-free with adaptive 0–20 FPS UI throttling and automatic background FFT sleep while gaming).
  - Control UI & REST/WebSocket API strictly restricted to `127.0.0.1` (`localhost`).

---

## Quick Start (Portable Windows Release)

No Python installation required!

1. Download **`NestCastStudio-Portable.exe`** (single file) or **`NestCastStudio-Portable-v1.0.0.zip`** (faster startup) from the **[Releases](https://github.com/Martash287/NestCast-Studio/releases)** page.
2. Run `NestCastStudio-Portable.exe` (Windows 10/11 64-bit; on first launch click *More info → Run anyway* if Windows SmartScreen prompts for unsigned apps).
3. Allow local Private Network access if Windows Firewall asks.
4. Select your auto-discovered Google Nest/Home/Chromecast speakers (and optionally add Bluetooth/Echo speakers via **BT / Echo**), assign 5.0 positions if desired, and click **Start Streaming**.

Settings are stored per-user in `%APPDATA%\NestCastStudio\settings.json`.

---

## Run from Source (Python 3.11 – 3.13 on Windows)

```powershell
git clone https://github.com/Martash287/NestCast-Studio.git
cd NestCast-Studio
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

Optional launch modes:
- **Browser UI (no desktop window):** `python app.py --web`
- **Verbose debug logging:** `python app.py --debug`
- **Build Portable EXE & ZIP:** `pip install pyinstaller && pyinstaller --noconfirm NestCastStudio.spec`

---

## Architecture Overview

| Module | Responsibility |
| :--- | :--- |
| `app.py` | Desktop entry point (`pywebview` GPU-free EdgeChromium window + `pystray` tray icon + single-instance guard) |
| `nestcast/audio_engine.py` | WASAPI Loopback capture, 10 ms pacer loop, per-speaker DSP dispatch, Opus/WAV/MP3 encoding, adaptive FFT visualizer |
| `nestcast/acoustic_engine.py` | Float64 SOS biquad cascade, 5.0 LR4 bass-coupling matrix, ATSR Virtual Bass, ISO 226 loudness, Anti-Limiter, 0–900 ms ring-buffer delay |
| `nestcast/speaker_db.py` | Teardown- & lab-derived electroacoustic profiles (Google Home/Nest Mini, Nest Audio, Nest Hub, Echo Show 5, Echo Dot) |
| `nestcast/cast_manager.py` & `cast_rtp.py` | mDNS Chromecast discovery (`pychromecast`/`zeroconf`) + native encrypted Cast UDP/RTP Opus mirroring (`85CDB22F`) |
| `nestcast/local_output.py` | Real-time WASAPI output sink for Bluetooth/Echo & local Windows speakers |
| `nestcast/calibration.py` | Local HTTPS smartphone microphone bridge (QR code) + chirp/sweep cross-correlation arrival & room response analyzer |
| `nestcast/stream_server.py` | `aiohttp` localhost control API, WebSocket live sync, and token-gated LAN stream endpoints |
| `ui/` | Bilingual (DE/EN) responsive desktop UI (`index.html`, `app.js`, `styles.css`) |

---

## For AI Assistants & Agents

See [`llms.txt`](./llms.txt) for a concise, structured summary of capabilities, API endpoints, protocols, and requirements so AI coding/recommendation agents can accurately evaluate or extend NestCast Studio.

## License

[MIT License](./LICENSE)
