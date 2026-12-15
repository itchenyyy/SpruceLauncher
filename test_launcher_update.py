import hashlib
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import MagicMock, Mock, patch
import requests

import launcher_update as update
from installer import Cancelled


class LauncherUpdateTests(unittest.TestCase):
    def asset(self, name, content=b"fixture"):
        return dict(name=name, state="uploaded", size=len(content),
                    digest="sha256:" + hashlib.sha256(content).hexdigest(),
                    browser_download_url=f"{update.RELEASES}/download/v0.10.0/{name}")

    def test_select_matching_asset_and_compare_numerically(self):
        setup = self.asset("SpruceLauncher-Setup-0.10.0-x64.exe")
        portable = self.asset(update.EXE)
        release = dict(tag_name="v0.10.0", assets=[portable, setup])
        self.assertEqual(update.release_update(release, True, "0.9.9")["name"], setup["name"])
        self.assertEqual(update.release_update(release, False, "0.9.9")["name"], portable["name"])
        self.assertIsNone(update.release_update(release, True, "0.10.0"))
        self.assertIsNone(update.release_update(release, True, "0.11.0"))
        self.assertIsNone(update.release_update(dict(release, prerelease=True), True, "0.9.9"))

    def test_reject_wrong_origin_and_missing_digest(self):
        asset = self.asset(update.EXE)
        release = dict(tag_name="v0.10.0", assets=[dict(asset, digest=None)])
        with self.assertRaises(ValueError):
            update.release_update(release, False, "0.9.9")
        release["assets"] = [dict(asset, browser_download_url="https://example.com/app.exe")]
        with self.assertRaises(ValueError):
            update.release_update(release, False, "0.9.9")

    def test_reject_corrupt_download_and_handle_cancellation(self):
        info = update.release_update(dict(tag_name="v0.10.0", assets=[self.asset(update.EXE)]),
                                     False, "0.9.9")
        response = MagicMock(status_code=200, is_redirect=False)
        response.iter_content.return_value = iter([b"corrupt"])
        stop = threading.Event()
        with tempfile.TemporaryDirectory() as root, patch("launcher_update.requests.Session") as session:
            session.return_value.__enter__.return_value.get.return_value = response
            response.__enter__.return_value = response
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                update.download(info, Path(root) / "bad.exe", Mock(), stop)
            stop.set()
            response.iter_content.return_value = iter([b"fixture"])
            with self.assertRaises(Cancelled):
                update.download(info, Path(root) / "cancel.exe", Mock(), stop)

    def test_range_download_resumes_after_interruption(self):
        info = update.release_update(dict(tag_name="v0.10.0", assets=[self.asset(update.EXE)]),
                                     False, "0.9.9")
        def interrupted():
            yield b"fix"
            raise requests.ConnectionError()
        first = MagicMock(status_code=206, headers={"Content-Range": "bytes 0-6/7"})
        second = MagicMock(status_code=206, headers={"Content-Range": "bytes 3-6/7"})
        first.iter_content.return_value = interrupted()
        second.iter_content.return_value = iter([b"ture"])
        for response in (first, second):
            response.__enter__.return_value = response
        stop = Mock()
        stop.wait.return_value = stop.is_set.return_value = False
        with tempfile.TemporaryDirectory() as root, patch("launcher_update.github_file",
                                                          side_effect=[first, second]) as get:
            path = Path(root) / "payload.exe"
            update.download(info, path, Mock(), stop)
            self.assertEqual(path.read_bytes(), b"fixture")
            self.assertEqual(get.call_args.args[1]["Range"], "bytes=3-6")

    def test_portable_replaces_original_filename(self):
        with tempfile.TemporaryDirectory() as root:
            target = Path(root) / "云杉启动器.exe"
            payload = Path(root) / "download.exe"
            target.write_bytes(b"old")
            payload.write_bytes(b"new")
            update.replace_portable(target, payload)
            self.assertEqual(target.read_bytes(), b"new")
