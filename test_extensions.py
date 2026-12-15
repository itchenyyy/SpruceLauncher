import hashlib
import json
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path
from unittest.mock import Mock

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

    def test_untrusted_source(self):
        with self.assertRaises(ValueError):
            content.file_spec(dict(downloads=["https://example.org/mod"], hashes=dict(sha1="f"*40)))
