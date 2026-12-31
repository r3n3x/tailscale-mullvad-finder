"""Exercise the local controller without switching a real exit or opening a window."""
from types import SimpleNamespace
import queue
import threading
import time
import unittest
from unittest.mock import patch

import desktop


class DesktopTests(unittest.TestCase):
    def test_ping_measurement(self):
        current = desktop.bench.DIRECT
        snapshot = (current, {"sample": ()}, {}, None)
        controller = SimpleNamespace(stop=threading.Event(), api=SimpleNamespace(probe=lambda _: (8,3)), progress=lambda text:None)
        with patch.object(desktop.bench, "snapshot", return_value=snapshot), patch.object(desktop.store,"save") as save:
            result = desktop.Controller.ping(controller, {"sample":"test"},False)
        self.assertEqual(result["replied"],1)
        self.assertEqual(save.call_args.args[0][0][4:6], (8,3))

    def test_stale_disconnect(self):
        controller = SimpleNamespace(node=desktop.bench.Exit("new","", "new", True, True))
        with patch.object(desktop.bench, "disconnect") as disconnect:
            desktop.Controller.action(controller,"disconnect",{"name":"old"})
            disconnect.assert_not_called()

    def test_quit_during_test_finishes(self):
        controller = desktop.Controller.alloc().init()
        controller.js = lambda *args: None
        controller.results = lambda: None
        controller.inbox = queue.Queue()
        controller.stop = threading.Event()
        controller.ready = controller.busy = controller.checking = True
        controller.closing = False
        controller.preview = None
        controller.timer = desktop.NSTimer.timerWithTimeInterval_target_selector_userInfo_repeats_(
            .01, controller, "tick:", None, True)
        self.addCleanup(controller.timer.invalidate)
        replies = []
        app = SimpleNamespace(replyToApplicationShouldTerminate_=replies.append)
        with patch.object(desktop.A, "NSApp", app):
            self.assertEqual(controller.applicationShouldTerminate_(None), desktop.A.NSTerminateLater)
            self.assertTrue(controller.stop.is_set())
            controller.inbox.put(("done", "Stopped", None))
            # Run only the mode AppKit uses while it waits for the reply.
            deadline = time.monotonic() + 2
            while not replies and time.monotonic() < deadline:
                desktop.NSRunLoop.currentRunLoop().runMode_beforeDate_(
                    desktop.A.NSModalPanelRunLoopMode, desktop.A.NSDate.dateWithTimeIntervalSinceNow_(.05))
        self.assertEqual(replies, [True])

    def test_stopped_download_is_not_an_error(self):
        def download(cancel):
            raise InterruptedError("Stopped")
        tasks = []
        controller = SimpleNamespace(node=desktop.bench.DIRECT, nodes={}, stop=threading.Event(),
                                     api=SimpleNamespace(download=download), start=lambda title, fn: tasks.append(fn))
        desktop.Controller.action(controller, "download", {})
        self.assertEqual(tasks[0](), "Stopped")
