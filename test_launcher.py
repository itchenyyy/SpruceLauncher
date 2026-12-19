import hashlib
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from accounts import offline
from installer import Cancelled, Installer, checked, save
from launcher import Launcher


class LauncherTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.app = Launcher(self.root)
        self.app.cfg.update(root=str(self.root / "game"))
        self.job = Installer(self.root, lambda *args: None, threading.Event())

    def test_uuid(self):
        self.assertEqual(offline("Steve")["uuid"], "5627dd98e6be3c21b8a8e92344183641")

    def test_profile_validation(self):
        self.assertIn("error", self.app.call("save", {"name": "x/", "demo": False}))
        self.assertIn("error", self.app.call("save", {"memory": 0}))
        self.app.call("save", {"name": "Spruce", "demo": True})
        self.assertEqual(Launcher(self.root).cfg["name"], "Spruce")

    def test_library_mod_isolation(self):
        for name in ("one", "two"):
            save(self.app._root / f"versions/{name}/{name}.json",
                 dict(id=name, mainClass="net.minecraft.client.main.Main"))
        with patch("launcher.find_java", return_value={}):
            self.app._scan()
        self.app._configure({"selected": "one"})
        mods = self.app._dir("one") / "mods"
        mods.mkdir()
        (mods / "demo.jar").write_bytes(b"test")
        self.assertEqual(self.app._mods("demo.jar"), ["demo.jar.disabled"])
        self.app._configure({"selected": "two"})
        self.assertEqual(self.app._mods(), [])
        self.app._configure({"selected": "one"})
        self.assertEqual(self.app._mods("demo.jar.disabled"), ["demo.jar"])
        self.assertEqual((mods / "demo.jar").read_bytes(), b"test")

    def test_path_guard(self):
        for path in ("../other", "C:/other", "data:stream"):
            with self.assertRaises(ValueError):
                checked(self.root, path)

    def test_cache_and_repair(self):
        spec = {"url": "https://example.invalid", "sha1": hashlib.sha1(b"abc").hexdigest()}
        with patch("installer.session") as http:
            get = http.return_value.get
            response = get.return_value.__enter__.return_value
            response.status_code = 200
            response.headers = {"Content-Length": "3"}
            response.iter_content.return_value = [b"abc"]
            self.job.download("data/a", spec)
            self.job.download("data/a", spec)
            (self.root / "data/a").write_bytes(b"corrupt")
            self.job.download("data/a", spec)
            self.assertEqual(get.call_count, 1)
            self.assertEqual((self.root / "data/a").read_bytes(), b"abc")

    def test_cancel(self):
        self.job.stop.set()
        with self.assertRaises(Cancelled):
            self.job.download("data/a", {})
        self.assertFalse((self.root / "data/a").exists())


if __name__ == "__main__":
    unittest.main()
