import gzip
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import finder_info as info


class FinderInfoTests(TestCase):
    def test_country_boundaries(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "sample.gz"
            path.write_bytes(gzip.compress(b"0.0.0.0,0.255.255.255,ZZ\n1.0.0.0,1.0.0.255,AU\n1.0.1.0,1.0.1.255,JP\n"))
            self.assertEqual(info.lookup(path, "1.0.0.255"), "Oceania")
            self.assertEqual(info.lookup(path, "1.0.1.0"), "Asia")
            self.assertIsNone(info.lookup(path, "1.0.2.0"))

    def test_unavailable_wan(self):
        with patch.object(info.subprocess, "run") as run:
            self.assertIsNone(info.recommend(None))
            self.assertIsNone(info.recommend("192.168.0.1"))
            run.assert_not_called()

    def test_main_is_not_a_release(self):
        with patch.object(info, "github", side_effect=[None, {"sha": "f"*40}]):
            self.assertEqual(info.latest()["latest"], "No stable release")

    def test_version_order(self):
        for local, tag, expected in [
            ("1.1.0-beta.1", "v1.1.0", "Update available"),
            ("1.9.1", "v1.10.0", "Update available"),
            ("1.9.1", "1.9.1", "Up to date"),
            ("2.0.0-beta.1", "v1.9.1", "Local build ahead of release"),
        ]:
            with patch.object(info, "VERSION", local), patch.object(info, "github", return_value={"tag_name":tag}):
                self.assertEqual(info.latest()["status"], expected)
