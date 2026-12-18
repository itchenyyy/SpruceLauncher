"""Download progress and rolling speed checks without external network access."""
import hashlib
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import MagicMock, patch

import requests

from installer import Installer, Cancelled
from launcher import Launcher
from transfers import Transfers


class TransferTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.now = 0
        self.track = Transfers(lambda: self.now)
        self.stop = threading.Event()
        self.job = Installer(self.home, lambda *args: None, self.stop, self.track)

    def test_parallel_and_idle(self):
        with self.track.file("one") as first, self.track.file("two") as second:
            self.now = 1
            self.track.add(first, 1024)
            self.track.add(second, 2048)
            snap = self.track.snapshot()
            self.assertEqual(snap["speed"], 3072)
            self.assertEqual([i["speed"] for i in snap["active"]], [1024, 2048])
            self.now = 3.1
            self.assertEqual(self.track.snapshot()["speed"], 0)
            self.track.add(second, 1024)
            self.assertEqual(snap["active"][1]["received"], 2048)
        snap = self.track.snapshot()
        self.assertEqual(snap["active"], [])
        self.assertEqual(snap["received"], 4096)
        self.assertEqual(len(snap["recent"]), 2)

    def test_stream_retry_cache_and_status(self):
        app = Launcher(self.home)
        app.transfers = self.track
        app._report("安装游戏资源")
        def interrupted():
            yield b"bad"
            raise requests.ConnectionError()
        def success():
            yield b"ab"
            stats = app.call("status")["value"]["task"]["network"]
            row = stats["active"][0]
            self.assertEqual(row["name"], "sounds/test.ogg")
            self.assertEqual((row["received"], row["size"]), (2, 3))
            self.assertEqual(stats["received"], 5)
            self.assertNotIn("secret", str(stats))
            yield b"c"
        spec = dict(url="https://example.org/file?key=secret", display="sounds/test.ogg",
                    sha1=hashlib.sha1(b"abc").hexdigest())
        response = MagicMock(headers={"Content-Length": "3"})
        response.__enter__.return_value = response
        response.iter_content.side_effect = [interrupted(), success()]
        with patch("installer.session") as http, patch.object(self.stop, "wait"):
            http.return_value.get.return_value = response
            self.job.download("assets/abc", spec)
            self.job.download("assets/abc", spec)
            self.assertEqual(http.return_value.get.call_count, 2)
        self.assertEqual(self.track.snapshot()["received"], 6)
        self.assertEqual(self.track.snapshot()["recent"][0]["received"], 3)

    def test_cancel_unknown_length(self):
        def chunks():
            yield b"data"
            self.assertIsNone(self.track.snapshot()["active"][0]["size"])
            self.stop.set()
            yield b"ignored"
        with patch("installer.session") as http:
            response = http.return_value.get.return_value.__enter__.return_value
            response.headers = {}
            response.iter_content.return_value = chunks()
            with self.assertRaises(Cancelled):
                self.job.fetch("https://example.org/sample.bin")
        self.assertEqual(self.track.snapshot()["active"], [])
        self.assertEqual(self.track.snapshot()["recent"], [])
