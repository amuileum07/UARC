"""A WebView2 browser that never answers is replaced once; a working one is kept."""

import subprocess
import sys
import unittest
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch

from app import webview_recovery
from app.webview_recovery import restart_stalled_webview


class Hook:
    def __init__(self):
        self.calls = []

    def __iadd__(self, call):
        self.calls.append(call)
        return self


def fake_window():
    return SimpleNamespace(
        events=SimpleNamespace(
            initialized=Hook(),
            response_received=Event(),
            before_load=Event(),
            closed=Event(),
        )
    )


class WebviewRecoveryTests(unittest.TestCase):
    def watch(self, window, replace=lambda window: window.events.before_load.set()):
        order = []

        def record(window):
            order.append("replace")
            replace(window)

        with (
            patch.object(webview_recovery, "sys", SimpleNamespace(platform="win32")),
            patch.object(webview_recovery.faulthandler, "dump_traceback"),
            patch.object(
                webview_recovery,
                "_end_browser_processes",
                side_effect=lambda: order.append("end") or 1,
            ),
            patch.object(webview_recovery, "_replace_browser", side_effect=record),
            self.assertLogs(webview_recovery._LOGGER, "DEBUG") as logs,
        ):
            webview_recovery._LOGGER.debug("start")
            restart_stalled_webview(window, seconds=0.05)
            with patch.object(webview_recovery, "Thread") as thread:
                window.events.initialized.calls[0]()
            thread.call_args.kwargs["target"]()
        return order, " ".join(logs.output)

    def test_a_silent_browser_is_ended_and_replaced(self):
        order, logs = self.watch(fake_window())
        self.assertEqual(order, ["end", "replace"])
        self.assertIn("answered after the restart", logs)

    def test_a_second_stall_is_reported_and_not_repeated(self):
        order, logs = self.watch(fake_window(), replace=lambda _: None)
        self.assertEqual(order, ["end", "replace"])
        self.assertIn("ERROR", logs)

    def test_an_answering_or_closed_window_is_left_alone(self):
        # A slow page has already sent data, so its browser works.
        for name in ("response_received", "before_load", "closed"):
            window = fake_window()
            getattr(window.events, name).set()
            with self.subTest(event=name):
                self.assertEqual(self.watch(window)[0], [])

    def test_other_platforms_are_not_watched(self):
        window = fake_window()
        with patch.object(webview_recovery, "sys", SimpleNamespace(platform="linux")):
            restart_stalled_webview(window)
        self.assertEqual(window.events.initialized.calls, [])

    @unittest.skipUnless(sys.platform == "win32", "Windows process list")
    def test_only_own_browser_processes_are_ended(self):
        child = subprocess.Popen([sys.executable, "-c", "input()"], stdin=-1)
        try:
            self.assertEqual(webview_recovery._end_browser_processes(), 0)
            self.assertIsNone(child.poll())
        finally:
            child.kill()
            child.communicate()

    @unittest.skipUnless(sys.platform == "win32", "pywebview's Windows backend")
    def test_pywebview_still_has_the_parts_that_are_replaced(self):
        import inspect

        from webview.platforms import edgechromium, winforms

        self.assertEqual(
            list(inspect.signature(edgechromium.EdgeChrome.__init__).parameters),
            ["self", "form", "window", "cache_dir"],
        )
        source = inspect.getsource(winforms.BrowserView.BrowserForm.__init__)
        self.assertIn("self.webview = self.browser.webview", source)


if __name__ == "__main__":
    unittest.main()
