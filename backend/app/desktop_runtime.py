"""Prepare platform runtimes before starting the native webview."""

import ctypes
import logging
import os
import re
import subprocess
import sys
import sysconfig
import webbrowser
from functools import wraps
from pathlib import Path
from socketserver import TCPServer
from threading import Event, Lock, Thread
from urllib.parse import quote
from wsgiref.simple_server import WSGIServer


def attach_history_events(window, changed: Event):
    """Coalesce committed history changes; never wait for JS while holding DB locks."""
    stopped = Event()
    lock = Lock()
    thread = None

    def publish():
        from webview.errors import WebViewException

        while not stopped.is_set():
            if not changed.wait(0.5):
                continue
            changed.clear()
            if stopped.is_set():
                return
            try:
                # No result or payload: the UI reads authoritative history over IPC.
                window.run_js("window.dispatchEvent(new Event('uarc:history-changed'))")
            except (WebViewException, KeyError):
                if not stopped.is_set():
                    logging.getLogger(__name__).exception("History notification failed")

    def start():
        nonlocal thread
        with lock:
            if thread is None and not stopped.is_set():
                thread = Thread(target=publish, name="history-notify", daemon=True)
                thread.start()

    def stop():
        stopped.set()
        changed.set()
        with lock:
            if thread is not None:
                thread.join(timeout=1)

    window.events.loaded += start
    window.events.closed += stop
    return stop


def end_calls_on_close(window) -> None:
    """Stop waiting for JavaScript once the window is gone, so the process can exit.

    pywebview returns every bridge result through evaluate_js() on a non-daemon
    thread, and its backends wait for the page's answer without a limit. On macOS a
    window that closes in between never answers, so Python joins that thread forever.
    """
    closed = window.events.closed

    def bounded(call):
        @wraps(call)
        def run(*args, **kwargs):
            done = Event()
            outcome = {}

            def work():
                try:
                    outcome["value"] = call(*args, **kwargs)
                except Exception as error:
                    outcome["error"] = error
                finally:
                    done.set()

            # Only this daemon thread can stay behind in the native backend.
            Thread(target=work, name="webview-call", daemon=True).start()
            while not done.wait(0.1):
                if closed.is_set():
                    return None
            if "error" in outcome:
                raise outcome["error"]
            return outcome["value"]

        return run

    window.evaluate_js = bounded(window.evaluate_js)
    window.run_js = bounded(window.run_js)


class _LoopbackWSGIServer(WSGIServer):
    def server_bind(self):
        if self.server_address[0] not in {"127.0.0.1", "::1"}:
            return super().server_bind()
        # HTTPServer's getfqdn(loopback) can stall for 30+ s on macOS 15.
        # Binding an explicit loopback IP needs no reverse DNS lookup.
        TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]
        self.setup_environ()


def encode_webview_url(window, renderer: str) -> None:
    """Cocoa's NSURL needs an encoded URL, including non-ASCII local filenames."""
    if renderer == "wkwebview" and window.real_url:
        # Keep RFC 3986 delimiters and existing escapes; encode Unicode/spaces.
        window.real_url = quote(window.real_url, safe=":/?#[]@!$&'()*+,;=%")


def log_webview_document(window) -> None:
    """Debug the document actually loaded, including a failed navigation's page."""
    details = window.evaluate_js(
        "({url: location.href, title: document.title, ready: document.readyState, "
        "bridge: typeof window.pywebview?.api?.get_example_design, "
        "probe: window.__uarcGuiStage || null})"
    )
    logging.getLogger("pywebview").debug("Loaded document: %s", details)


def attach_ui_check(window, script: str, report: Path) -> dict:
    """Run a trusted acceptance script in the actual UI, then close normally."""
    from webview.errors import JavascriptException, WebViewException

    from app.storage import atomic_json

    result = {}
    lock = Lock()
    started = False

    def finish(value):
        if not isinstance(value, dict) or type(value.get("ok")) is not bool:
            value = {"ok": False, "error": f"Invalid UI-check result: {value!r}"[:4000]}
        try:
            atomic_json(report, value, overwrite=False)
            result.update(value)
        except (OSError, ValueError, TypeError) as error:
            result.update(ok=False, error=f"Cannot write UI-check report: {error}")
            logging.exception("Cannot write UI-check report")
        finally:
            # Qt invokes this Promise callback inside its WebChannel handler.
            # Emit the close request from another thread so the handler can return
            # before Qt tears down the page that is delivering this callback.
            logging.getLogger("pywebview").debug(
                "UI check finished; requesting native close"
            )
            Thread(target=window.destroy, name="ui-check-close", daemon=True).start()

    def loaded():
        nonlocal started
        with lock:
            if started:
                return
            started = True
        try:
            window.evaluate_js(script, callback=finish)
        except (JavascriptException, WebViewException, OSError) as error:
            finish({"ok": False, "error": str(error)})

    window.events.loaded += loaded
    return result


def open_external_url(url: str) -> bool:
    """Keep frozen Linux libraries out of the system browser's environment."""
    if sys.platform != "linux" or not getattr(sys, "frozen", False):
        return webbrowser.open(url)
    environment = dict(os.environ)
    original = environment.get("LD_LIBRARY_PATH_ORIG")
    if original is None:
        environment.pop("LD_LIBRARY_PATH", None)
    else:
        environment["LD_LIBRARY_PATH"] = original
    try:
        process = subprocess.Popen(
            ["xdg-open", url],
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError:
        return False
    return process.poll() in (None, 0)


def _glibcxx_version(library: Path) -> tuple[int, ...]:
    versions = re.findall(rb"GLIBCXX_(\d+\.\d+(?:\.\d+)?)\x00", library.read_bytes())
    return max((tuple(map(int, value.split(b"."))) for value in versions), default=())


def prepare_desktop_runtime() -> None:
    """Prepare the Mac loopback server or select the newer Linux libstdc++.

    Mac's local HTTP server must not depend on reverse DNS before listening.

    Conda Python's ELF RPATH can select its old libstdc++ even with no
    LD_LIBRARY_PATH. Loading the system library first fixes host dlopen calls;
    LD_PRELOAD gives QtWebEngine's child processes the same library. This is
    scoped to this desktop process and its children, never the user's shell.
    """
    if sys.platform == "darwin":
        from webview import http

        # pywebview 6.2.1 starts this server asynchronously, before listening.
        # A slow DNS lookup otherwise makes WKWebView's first navigation fail.
        # Replace only its WSGI class; retain Bottle routing and bridge endpoints.
        http.WSGIServer = _LoopbackWSGIServer
        return
    if sys.platform != "linux" or getattr(sys, "frozen", False):
        return
    base = Path(sys.base_prefix)
    conda_library = base / "lib" / "libstdc++.so.6"
    if not (base / "conda-meta").is_dir() or not conda_library.is_file():
        return
    preload = os.environ.get("LD_PRELOAD", "")
    if "libstdc++" in preload:
        # An explicit user-selected runtime takes precedence.
        return
    multiarch = sysconfig.get_config_var("MULTIARCH")
    candidates = [Path("/usr/lib64/libstdc++.so.6")]
    if multiarch:
        candidates.insert(0, Path("/usr/lib") / multiarch / "libstdc++.so.6")
    system_library = next((path for path in candidates if path.is_file()), None)
    if system_library is None or system_library.resolve() == conda_library.resolve():
        return
    try:
        if _glibcxx_version(system_library) <= _glibcxx_version(conda_library):
            return
        ctypes.CDLL(str(system_library), mode=ctypes.RTLD_GLOBAL)
    except OSError as error:
        raise RuntimeError(
            "Cannot initialize the system C++ runtime for Qt. Recreate the virtual "
            "environment with uv-managed Python instead of Conda Python."
        ) from error
    os.environ["LD_PRELOAD"] = " ".join(filter(None, (str(system_library), preload)))
    print("UARC: using system libstdc++ for Conda desktop rendering.", file=sys.stderr)
