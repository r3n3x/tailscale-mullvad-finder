"""Exercise the local controller without switching a real exit or opening a window."""
from types import SimpleNamespace
import threading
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
