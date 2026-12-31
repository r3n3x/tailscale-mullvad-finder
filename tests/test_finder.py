"""Offline tests. Never select real exits, open a GUI, or read a user's database."""
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import exit_benchmark as bench
import measurements
import regions


class ResultsTests(unittest.TestCase):
    def test_connection_labels(self):
        a, b = "1.1.1.1", "8.8.8.8"
        self.assertEqual(measurements.match(a, a), "Same IP")
        self.assertEqual(measurements.match(a, b), "Different IP")
        self.assertEqual(measurements.match(None, None), "Unknown")
        data = {"Self": {"Addrs": [a + ":1000", "192.168.1.2:4000"]}}
        self.assertEqual(bench.public_ipv4(data), a)
        data["Self"]["Addrs"].append(b + ":2000")
        self.assertIsNone(bench.public_ipv4(data))

    def test_latest_measurement(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(measurements, "DB", Path(tmp)/"db"):
            measurements.save_speed("test", 42, 20, None)
            measurements.save_speed("test", 11, 10, None)
            self.assertEqual(measurements.load()[0][4], 42)
            for i in range(4):
                measurements.remember_download(bench.DIRECT, i, 100+i, None)
            self.assertEqual(len(measurements.recent()), 3)
            self.assertEqual(len(measurements.load()), 1)

    def test_region_fallback(self):
        self.assertEqual(regions.region_for("np", "test"), "Asia")
        self.assertEqual(regions.region_for("", "sg-test"), "Asia")
        self.assertEqual(regions.region_for("", "zz-test"), "Other / unknown")


class RouteTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.one = bench.Exit("one", "100.65.0.1", "a", True, True)
        self.two = bench.Exit("two", "100.65.0.2", "b", True, True)
        self.current = self.one
        self.cancel = threading.Event()
        self.fail_restore = False
        mocks = patch.multiple(
            bench, STORE=root, JOURNAL=root/"pending.json",
            snapshot=lambda: (self.current, {}, {"two": self.two}),
            original=lambda: self.current, select=self.select, verify=self.verify,
            run=self.block_external, transfer=lambda cancel: 42)
        mocks.start()
        self.addCleanup(mocks.stop)

    @staticmethod
    def block_external(*args, **kwargs):
        raise AssertionError("Unexpected external command")

    def select(self, ip):
        if self.fail_restore and ip == self.one.ip:
            raise RuntimeError("Simulated restore failure")
        self.current = {node.ip: node for node in (self.one, self.two, bench.DIRECT)}[ip]

    def verify(self, node):
        self.assertEqual(node, self.current)

    def compare(self):
        return bench.compare(["two"], self.cancel, lambda _: None)

    def test_restore_after_comparison(self):
        for start in (self.one, bench.DIRECT):
            self.current = start
            self.assertEqual(self.compare()[1], {"two": 42})
            self.assertEqual(self.current, start)
            self.assertFalse(bench.JOURNAL.exists())

    def test_cancel(self):
        with patch.object(bench, "transfer", side_effect=InterruptedError):
            self.assertFalse(self.compare()[1])
        self.assertEqual(self.current, self.one)

    def test_failed_download(self):
        with patch.object(bench, "transfer", side_effect=RuntimeError("timeout")):
            self.assertIn("two", self.compare()[2])
        self.assertEqual(self.current, self.one)

    def test_recovery(self):
        self.fail_restore = True
        with self.assertRaisesRegex(RuntimeError, "restoration"):
            self.compare()
        self.assertTrue(bench.JOURNAL.exists())
        self.fail_restore = False
        bench.recover(self.one)
        self.assertEqual(self.current, self.one)
        self.assertFalse(bench.JOURNAL.exists())

    def test_direct_ping_exception(self):
        with self.assertRaisesRegex(ValueError, "test failure"):
            with bench.direct_ping(self.cancel, lambda _: None):
                self.assertEqual(self.current, bench.DIRECT)
                raise ValueError("test failure")
        self.assertEqual(self.current, self.one)

    def test_stale_selection(self):
        with self.assertRaises(RuntimeError):
            bench.disconnect(self.two)
        self.assertEqual(self.current, self.one)
