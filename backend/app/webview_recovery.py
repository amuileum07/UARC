"""Restart WebView2 once when its browser process never answers at startup.

pywebview waits for WebView2's completion callback without a limit. A browser
process that hangs before calling back leaves an empty window for ever and
reports no error, so the only sign is that no page data arrives.
"""

import ctypes
import faulthandler
import logging
import shutil
import sys
import tempfile
from contextlib import suppress
from ctypes import wintypes
from threading import Thread

STALL_SECONDS = 20  # A normal start answers within about two seconds.
_LOGGER = logging.getLogger(__name__)


class _ProcessEntry(ctypes.Structure):
    _fields_ = (
        ("size", wintypes.DWORD),
        ("usage", wintypes.DWORD),
        ("pid", wintypes.DWORD),
        ("heap", ctypes.c_size_t),
        ("module", wintypes.DWORD),
        ("threads", wintypes.DWORD),
        ("parent", wintypes.DWORD),
        ("priority", wintypes.LONG),
        ("flags", wintypes.DWORD),
        ("name", wintypes.WCHAR * 260),
    )


def _end_browser_processes() -> int:
    """End the WebView2 processes started by this process, and no others."""
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    for name in ("Process32FirstW", "Process32NextW"):
        getattr(kernel, name).argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(_ProcessEntry),
        ]
    own = kernel.GetCurrentProcessId()
    snapshot = kernel.CreateToolhelp32Snapshot(0x2, 0)  # TH32CS_SNAPPROCESS
    if snapshot == wintypes.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    found = []
    try:
        entry = _ProcessEntry(size=ctypes.sizeof(_ProcessEntry))
        more = kernel.Process32FirstW(snapshot, ctypes.byref(entry))
        while more:
            if entry.parent == own and entry.name.lower() == "msedgewebview2.exe":
                found.append(entry.pid)
            more = kernel.Process32NextW(snapshot, ctypes.byref(entry))
    finally:
        kernel.CloseHandle(snapshot)
    ended = 0
    for pid in found:
        handle = kernel.OpenProcess(0x1, False, pid)  # PROCESS_TERMINATE
        if handle:
            ended += bool(kernel.TerminateProcess(handle, 1))
            kernel.CloseHandle(handle)
    return ended


def _replace_browser(window) -> None:
    """Give the open window a new WebView2 control with its own profile folder."""
    from System import Action
    from webview.platforms.edgechromium import EdgeChrome

    form = window.native

    def replace():
        try:
            old = form.browser
            form.Controls.Remove(old.webview)
            old.webview.Dispose()
            form.browser = EdgeChrome(form, window, tempfile.mkdtemp())
            form.webview = form.browser.webview
            shutil.rmtree(old.user_data_folder, ignore_errors=True)
        except Exception:
            _LOGGER.exception("Cannot restart WebView2")

    form.BeginInvoke(Action(replace))  # WinForms controls belong to the UI thread.


def _answered(window) -> bool:
    events = window.events
    return any(
        event.is_set()
        for event in (events.response_received, events.before_load, events.closed)
    )


def restart_stalled_webview(window, seconds: float = STALL_SECONDS) -> None:
    """Watch the first page load on Windows; call before ``webview.start``."""
    if sys.platform != "win32":
        return

    def watch():
        try:
            window.events.before_load.wait(seconds)
            if _answered(window):
                return
            _LOGGER.warning("WebView2 gave no answer in %s s; restarting it", seconds)
            # native.log keeps where each thread waits, for a stall that remains.
            with suppress(AttributeError, OSError, RuntimeError, ValueError):
                faulthandler.dump_traceback()
            _LOGGER.warning("Ended %d WebView2 processes", _end_browser_processes())
            _replace_browser(window)
            window.events.before_load.wait(seconds)
            if _answered(window):
                _LOGGER.info("WebView2 answered after the restart")
            else:
                _LOGGER.error("WebView2 gave no answer after the restart")
        except Exception:
            _LOGGER.exception("Cannot recover WebView2")

    window.events.initialized += lambda: Thread(
        target=watch, name="webview-watch", daemon=True
    ).start()
