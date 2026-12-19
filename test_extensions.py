import hashlib
import json
import tempfile
import threading
import unittest

import requests
import zipfile
from pathlib import Path
from unittest.mock import Mock, patch

import content
import loaders
from installer import Installer, Cancelled, save
from launcher import Launcher


class ExtensionTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.home = Path(d.name).resolve()
        self.app = Launcher(self.home)
        self.app.cfg.update(root=str(self.home / "game"), isolate=False)
        self.job = Installer(self.app._root, Mock(), threading.Event())
        self.v = dict(id="n", base="1.21.1", kind="NeoForge", loader="21.1.268")
        self.pack = self.home / "demo.zip"
        save(self.job.root / "versions/n/n.json", dict(id="n", spruceLoader="NeoForge",
                                                        spruceVersion="21.1.268", mainClass="main"))

    def test_theme(self):
        r = self.app.call("save", dict(color="#aaccee", shade=40))
        self.assertNotIn("error", r)
        self.assertEqual(Launcher(self.home).cfg["shade"], 40)
        self.assertIn("error", self.app.call("save", dict(color="invalid", shade=0)))

    def test_loader_selection(self):
        job = Mock()
        job.load.return_value = {"promos":{"1.21.1-latest":"53", "1.21.1-recommended":"52"}}
        self.assertEqual(loaders.resolve(job, "Forge", "1.21.1"), "52")
        job.load.return_value = {"versions":["21.1.1", "21.1.2-beta", "21.10.3"]}
        self.assertEqual(loaders.resolve(job, "NeoForge", "1.21.1"), "21.1.1")
        self.assertEqual(loaders.neo_prefix("26.4"), "26.4.0.")
        with self.assertRaises(ValueError):
            loaders.resolve(job, "NeoForge", "1.21.1", "21.2.1")

    def test_zip_names(self):
        for name in ["../evil", "mods/../escape", "mods/C:escape", "config/NUL.txt", "/absolute",
                     "mods/plugin.jar:stream", "config/start.cmd", "config\\..\\a", "a. /b"]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                content.pack_entry(name)

    def test_drop_preview_requires_confirmation(self):
        pack = self.home / "测试 包.MRPACK"
        with zipfile.ZipFile(pack, "w") as z:
            z.writestr("modrinth.index.json", json.dumps(dict(
                game="minecraft", formatVersion=1, name="测试包", files=[],
                dependencies={"minecraft": "1.21.1", "neoforge": "21.1.268"})))
            z.writestr("overrides/config/demo.txt", "demo")
        self.app._install = Mock(return_value="n")
        preview = self.app.call("packPreview", pack)["value"]
        self.assertEqual(preview["loader"], "21.1.268")
        self.assertFalse(preview["local"])
        self.app._install.assert_not_called()
        result = self.app.call("importPack")["value"]
        self.app._install.assert_called_once_with(unittest.mock.ANY, "1.21.1", "neoforge", "21.1.268")
        folder = self.app._dir(result["cfg"]["selected"])
        self.assertEqual((folder / "config/demo.txt").read_text(), "demo")

    def test_failed_drop_clears_previous_plan(self):
        self.app._scan()
        with zipfile.ZipFile(self.pack, "w") as z:
            z.writestr("config/settings.txt", "test")
        self.assertTrue(self.app.call("packPreview", self.pack)["value"]["local"])
        self.pack.write_bytes(b"bad archive")
        self.assertIn("损坏", self.app.call("packPreview", self.pack)["error"])
        self.assertIn("error", self.app.call("importPack"))
        self.assertIn("error", self.app.call("packPreview", self.home))

    def test_zip_import_isolated(self):
        with zipfile.ZipFile(self.pack, "w") as z:
            z.writestr("base/config/settings.txt", "test")
            z.writestr("base/mods/demo.jar", "content")
        plan = content.inspect_pack(self.pack, self.v)
        name = content.import_pack(self.job, plan, plan["target"])
        self.app._scan()
        self.assertEqual(self.app.local[name]["kind"], "NeoForge")
        self.assertEqual(self.app._dir(name), self.job.root / "versions" / name)
        self.assertEqual((self.app._dir(name)/"mods/demo.jar").read_bytes(), b"content")
        self.assertFalse((self.job.root / "mods").exists())

    def test_cancel_pack(self):
        with zipfile.ZipFile(self.pack, "w") as z:
            z.writestr("config/settings.txt", "test")
        plan = content.inspect_pack(self.pack, self.v)
        self.job.stop.set()
        with self.assertRaises(Cancelled):
            content.import_pack(self.job, plan, "n")
        self.assertFalse(list(self.job.root.glob("versions/pack-*")))

    def test_mrpack_overrides(self):
        with zipfile.ZipFile(self.pack, "w") as z:
            z.writestr("modrinth.index.json", json.dumps(dict(game="minecraft", formatVersion=1, name="包",
                       dependencies={"minecraft":"1.21.1", "neoforge":"21.1.268"},
                       files=[dict(env=dict(client="unsupported"))])))
            z.writestr("overrides/config/a.txt", "old")
            z.writestr("client-overrides/config/a.txt", "client")
        plan = content.inspect_pack(self.pack, None)
        self.assertEqual(plan["kind"], "neoforge")
        name = content.import_pack(self.job, plan, "n")
        self.assertEqual((self.job.root / "versions" / name / "config/a.txt").read_bytes(), b"client")

    def test_mod_dependencies(self):
        def version(pid, dependencies):
            return dict(project_id=pid, id=pid+"01", version_type="release", game_versions=["1.21.1"],
                        loaders=["neoforge"], dependencies=[dict(dependency_type="required", project_id=k)
                                                           for k in dependencies],
                        files=[dict(primary=True, filename=pid+".jar", url="https://cdn.modrinth.com/"+pid,
                                    hashes=dict(sha1="a"*40))])
        self.job.load = Mock(side_effect=[[version("mod", ["api"])], [version("api", ["mod"])]])
        self.assertEqual(list(content.mod_plan(self.job, self.v, "mod")), ["mod.jar", "api.jar"])

    def test_refuse_overwrite(self):
        directory = self.home / "mods"
        directory.mkdir()
        f = directory / "test.jar"
        f.write_bytes(b"keep")
        with self.assertRaises(ValueError):
            content.add_mods(self.job, directory, {"test.jar":{"sha1":hashlib.sha1(b"new").hexdigest()}})
        self.assertEqual(f.read_bytes(), b"keep")

    def test_pack_forgecdn_fallback(self):
        urls = ["https://mediafilez.forgecdn.net/files/1/2/test.jar",
                "https://edge.forgecdn.net/files/1/2/test.jar"]
        sha = hashlib.sha1(b"test").hexdigest()
        spec = content.file_spec(dict(downloads=urls, hashes=dict(sha1=sha)), pack=True)
        with patch("installer.session") as http:
            get = http.return_value.get
            response = get.return_value.__enter__.return_value
            response.status_code = 200
            response.headers = {"Content-Length": "4"}
            response.iter_content.side_effect = [requests.ConnectionError(), [b"test"]]
            self.job.download("test.jar", spec)
            self.assertEqual([c.args for c in get.call_args_list], [(url,) for url in urls])
        self.assertEqual((self.job.root / "test.jar").read_bytes(), b"test")
        for url in ["http://edge.forgecdn.net/x", "https://edge.forgecdn.net.example.org/x"]:
            with self.assertRaises(ValueError):
                content.file_spec(dict(downloads=[url], hashes=dict(sha1=sha)), pack=True)
        with self.assertRaises(ValueError):
            content.file_spec(dict(downloads=urls), pack=True)

    def test_untrusted_source(self):
        with self.assertRaises(ValueError):
            content.file_spec(dict(downloads=["https://example.org/mod"], hashes=dict(sha1="f"*40)))
