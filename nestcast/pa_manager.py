"""Thread-safe, single-thread-affine singleton manager for PyAudioWPatch (PortAudio).

PortAudio's C API (Pa_Initialize / Pa_Terminate / WASAPI COM) is NOT thread-safe and uses
global mutable state plus per-thread COM apartment initialization. Creating/terminating
PyAudio() concurrently or across different threads causes native 0xc0000005 access violations
in _portaudiowpatch.pyd.

All PortAudio lifecycle, enumeration, and stream open/close calls MUST execute via pa_call()
so they always run serialized on ONE dedicated OS thread.
"""

from __future__ import annotations

import logging
import queue
import threading
from typing import Any, Callable, TypeVar

import pyaudiowpatch as pyaudio

logger = logging.getLogger("nestcast.pa")

T = TypeVar("T")

PA_LOCK = threading.RLock()
_pa_instance: pyaudio.PyAudio | None = None
_active_streams: int = 0

_worker_init_lock = threading.Lock()
_worker_thread: threading.Thread | None = None
_worker_queue: queue.Queue[tuple[Callable[[], Any], threading.Event, list[Any]]] = queue.Queue()


def _worker_loop() -> None:
    while True:
        fn, done, box = _worker_queue.get()
        try:
            box.append((True, fn()))
        except BaseException as exc:  # noqa: BLE001
            box.append((False, exc))
        finally:
            done.set()


def _ensure_worker() -> threading.Thread:
    global _worker_thread
    if _worker_thread is not None and _worker_thread.is_alive():
        return _worker_thread
    with _worker_init_lock:
        if _worker_thread is None or not _worker_thread.is_alive():
            t = threading.Thread(target=_worker_loop, name="NestCast-PortAudio", daemon=True)
            t.start()
            _worker_thread = t
        return _worker_thread


def pa_call(fn: Callable[[], T]) -> T:
    """Execute fn synchronously on the single dedicated PortAudio thread (re-entrant safe)."""
    worker = _ensure_worker()
    if threading.current_thread() is worker:
        return fn()
    done = threading.Event()
    box: list[Any] = []
    _worker_queue.put((fn, done, box))
    done.wait()
    ok, val = box[0]
    if not ok:
        raise val
    return val


def get_pa() -> pyaudio.PyAudio:
    """Return the single process-wide PyAudio instance (runs on the dedicated PA thread)."""
    def _inner() -> pyaudio.PyAudio:
        global _pa_instance
        if _pa_instance is None:
            _pa_instance = pyaudio.PyAudio()
        return _pa_instance
    return pa_call(_inner)


def refresh_pa_if_idle() -> pyaudio.PyAudio:
    """Safely re-initialize PortAudio on the PA thread to discover newly connected Bluetooth/USB devices.

    Only terminates & recreates PortAudio when ZERO input/output streams are active.
    """
    def _inner() -> pyaudio.PyAudio:
        global _pa_instance
        if _active_streams == 0 and _pa_instance is not None:
            try:
                _pa_instance.terminate()
            except Exception as exc:
                logger.debug("Pa terminate error during refresh: %s", exc)
            _pa_instance = None
        return get_pa()
    return pa_call(_inner)


def register_active_stream() -> None:
    def _inner() -> None:
        global _active_streams
        _active_streams += 1
    pa_call(_inner)


def unregister_active_stream() -> None:
    def _inner() -> None:
        global _active_streams
        _active_streams = max(0, _active_streams - 1)
    pa_call(_inner)


def shutdown_pa() -> None:
    """Cleanly terminate PortAudio once on the same thread that initialized it."""
    def _inner() -> None:
        global _pa_instance, _active_streams
        if _pa_instance is not None and _active_streams == 0:
            try:
                _pa_instance.terminate()
            except Exception:
                pass
            _pa_instance = None
    try:
        pa_call(_inner)
    except Exception:
        pass
