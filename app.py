"""NestCast Studio — Desktop Entry Point (pywebview native window + system tray)."""

from __future__ import annotations

import argparse
import ctypes
import logging
import multiprocessing
import os
import sys
import threading
import urllib.request
import webbrowser
from pathlib import Path

from PIL import Image, ImageDraw

from nestcast import __app_name__, __version__
from nestcast.config import SettingsManager, get_config_dir
from nestcast.stream_server import NestCastBackend

BASE_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
UI_DIR = BASE_DIR / "ui"
ASSETS_DIR = BASE_DIR / "assets"
ICON_ICO_PATH = ASSETS_DIR / "icon.ico"
ICON_PNG_PATH = ASSETS_DIR / "icon.png"


def _set_windows_app_id() -> None:
    """Assign an explicit AppUserModelID so Windows Taskbar displays our custom icon."""
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("NestCast.Studio.Desktop.1")
        except Exception:
            pass


def _create_tray_icon_image() -> Image.Image:
    if ICON_PNG_PATH.exists():
        try:
            return Image.open(ICON_PNG_PATH).convert("RGBA").resize((64, 64), Image.Resampling.LANCZOS)
        except Exception:
            pass
    size = 64
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle((4, 4, 60, 60), radius=14, fill=(14, 24, 28, 255), outline=(16, 185, 129, 255), width=3)
    for x, h in [(18, 10), (26, 18), (34, 22), (42, 13)]:
        draw.rounded_rectangle((x - 2, 32 - h, x + 2, 32 + h), radius=2, fill=(52, 211, 153, 255))
    return img


def _try_focus_existing_instance(port: int) -> bool:
    """If NestCast Studio is already running, restore its window instead of starting a 2nd instance."""
    url = f"http://127.0.0.1:{port}/api/window/show"
    req = urllib.request.Request(url, data=b"{}", method="POST")
    try:
        with urllib.request.urlopen(req, timeout=0.6) as resp:
            return resp.status == 200
    except Exception:
        return False


def run_desktop_app(backend: NestCastBackend) -> None:
    import pystray
    import webview

    _set_windows_app_id()
    window_holder: dict[str, webview.Window | None] = {"win": None}
    tray_holder: dict[str, pystray.Icon | None] = {"icon": None}
    quitting = {"flag": False}

    def show_window(_icon=None, _item=None) -> None:
        win = window_holder["win"]
        if win is not None:
            try:
                win.show()
                win.restore()
            except Exception:
                pass

    backend.set_show_window_callback(show_window)

    def stop_stream_from_tray(_icon=None, _item=None) -> None:
        threading.Thread(target=backend.stop_streaming_sync, daemon=True).start()

    def quit_completely(_icon=None, _item=None) -> None:
        if quitting["flag"]:
            return
        quitting["flag"] = True
        tray = tray_holder["icon"]
        if tray is not None:
            try:
                tray.stop()
            except Exception:
                pass
        win = window_holder["win"]
        if win is not None:
            try:
                win.destroy()
            except Exception:
                pass

    def on_closing() -> bool:
        if quitting["flag"]:
            return True
        if backend._streaming_active and backend.settings.get("minimize_to_tray", True):
            win = window_holder["win"]
            if win is not None:
                win.hide()
            return False  # Cancel close -> keep streaming in tray
        quitting["flag"] = True
        tray = tray_holder["icon"]
        if tray is not None:
            try:
                tray.stop()
            except Exception:
                pass
        return True

    # Start Windows System Tray icon in background thread
    tray_menu = pystray.Menu(
        pystray.MenuItem("NestCast Studio öffnen", show_window, default=True),
        pystray.MenuItem("Streaming stoppen", stop_stream_from_tray),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Beenden", quit_completely),
    )
    tray_icon = pystray.Icon("NestCastStudio", _create_tray_icon_image(), __app_name__, tray_menu)
    tray_holder["icon"] = tray_icon
    threading.Thread(target=tray_icon.run, name="NestCast-Tray", daemon=True).start()

    win = webview.create_window(
        title=f"{__app_name__} v{__version__}",
        url=backend.ui_url,
        width=1180,
        height=800,
        min_size=(920, 660),
        background_color="#0b0e13",
    )
    window_holder["win"] = win
    win.events.closing += on_closing

    # Disable WebView2 GPU hardware acceleration so the lightweight audio control UI
    # never spawns a GPU process or contends with 3D games / DWM compositing.
    if sys.platform == "win32":
        cur_args = os.environ.get("WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS", "").strip()
        gpu_flags = "--disable-gpu --disable-gpu-compositing"
        if "--disable-gpu" not in cur_args:
            os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = f"{cur_args} {gpu_flags}".strip()

    icon_arg = str(ICON_ICO_PATH) if ICON_ICO_PATH.exists() else None
    try:
        webview.start(gui="edgechromium", debug=False, icon=icon_arg)
    finally:
        quitting["flag"] = True
        if tray_holder["icon"] is not None:
            try:
                tray_holder["icon"].stop()
            except Exception:
                pass
        backend.shutdown()


def main() -> None:
    multiprocessing.freeze_support()

    # In windowed PyInstaller .exe builds (console=False), stdout/stderr are None on Windows.
    # Guard them cleanly and route logs to %APPDATA%/NestCastStudio/nestcast.log for easy support.
    log_handlers: list[logging.Handler] = []
    if getattr(sys, "frozen", False):
        if sys.stdout is None:
            sys.stdout = open(os.devnull, "w", encoding="utf-8")
        if sys.stderr is None:
            sys.stderr = open(os.devnull, "w", encoding="utf-8")
        try:
            log_path = get_config_dir() / "nestcast.log"
            log_handlers.append(logging.FileHandler(log_path, mode="w", encoding="utf-8"))
        except Exception:
            pass
    else:
        log_handlers.append(logging.StreamHandler())

    parser = argparse.ArgumentParser(description=f"{__app_name__} v{__version__}")
    parser.add_argument("--web", action="store_true", help="Im Standardbrowser statt Desktop-Fenster öffnen")
    parser.add_argument("--debug", action="store_true", help="Ausführliches Logging aktivieren")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.debug else logging.INFO,
        format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
        handlers=log_handlers or None,
    )

    cfg_port = int(SettingsManager().get("stream_port", 8787))
    if not args.web and _try_focus_existing_instance(cfg_port):
        return

    backend = NestCastBackend(ui_dir=UI_DIR)
    backend.start_background()

    if args.web:
        print(f"{__app_name__} läuft unter: {backend.ui_url}")
        webbrowser.open(backend.ui_url)
        try:
            threading.Event().wait()
        except KeyboardInterrupt:
            pass
        finally:
            backend.shutdown()
    else:
        run_desktop_app(backend)


if __name__ == "__main__":
    main()
