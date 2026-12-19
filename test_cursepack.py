import hashlib
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import Mock, patch

import content
import curseforge
from installer import Cancelled, Installer, save
from launcher import Launcher


class CursePackTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.app = Launcher(self.root)
        self.app.cfg["root"] = str(self.root / "game")
        self.app._install = Mock(return_value="base")
        self.pack = self.root / "整合包.zip"
        self.manifest = dict(manifestType="minecraftModpack", manifestVersion=1, name="Pack",
                             minecraft=dict(version="1.20.1", modLoaders=[dict(id="forge-47.4.6", primary=True)]),
                             overrides="custom", files=[dict(projectID=11, fileID=22, required=True),
                                                        dict(projectID=33, fileID=44, required=False)])
        self.project = dict(id=11, name="Demo", classId=6, gameId=432, allowModDistribution=True)
        self.file = dict(id=22, modId=11, fileName="demo.jar",
                         downloadUrl="https://mediafilez.forgecdn.net/files/1/2/demo.jar",
                         hashes=[dict(algo=1, value=hashlib.sha1(b"file").hexdigest())])
        self.client = curseforge.CurseForge("test-only")
        self.job = Installer(self.root, Mock(), self.app.stop)

    def preview(self):
        with zipfile.ZipFile(self.pack, "w") as z:
            z.writestr("manifest.json", json.dumps(self.manifest))
            z.writestr("custom/hotai/test.json", "{}")
            z.writestr("custom/minemenu/test.txt", "item")
        return self.app.call("packPreview", self.pack)

    def test_preview_and_missing_key(self):
        result = self.preview()["value"]
        self.assertEqual((result["kind"], result["loader"], result["curseFiles"], result["count"]),
                         ("forge", "47.4.6", 1, 3))
        with patch("curseforge.get_key", return_value=""):
            self.assertIn("密钥", self.app.call("importPack")["error"])
        self.app._install.assert_not_called()

    def test_pinned_install(self):
        self.preview()
        save(self.app._root / "versions/base/base.json", dict(id="base", mainClass="main"))
        with patch("curseforge.get_key", return_value="test-only"), patch("curseforge.session") as http,                 patch("installer.session") as download:
            http.return_value.request.side_effect = [
                Mock(status_code=200, **{"json.return_value": {"data": [item]}})
                for item in (self.project, self.file)]
            response = download.return_value.get.return_value.__enter__.return_value
            response.status_code = 200
            response.headers = {"Content-Length": "4"}
            response.iter_content.return_value = [b"file"]
            result = self.app.call("importPack")["value"]
            calls = http.return_value.request.call_args_list
            self.assertEqual([c.kwargs["json"] for c in calls], [{"modIds": [11]}, {"fileIds": [22]}])
            self.assertTrue(all(c.args[0] == "POST" and not c.kwargs["allow_redirects"] for c in calls))
            self.assertEqual(download.return_value.get.call_args.args, (self.file["downloadUrl"],))
        self.assertEqual(self.app._install.call_args.args[1:], ("1.20.1", "forge", "47.4.6"))
        folder = self.app._dir(result["cfg"]["selected"])
        self.assertEqual((folder / "mods/demo.jar").read_bytes(), b"file")
        self.assertEqual((folder / "hotai/test.json").read_text(), "{}")
        self.assertEqual((folder / "minemenu/test.txt").read_text(), "item")

    def test_bad_manifest(self):
        for change in (dict(overrides="../config"), dict(manifestVersion=2),
                       dict(files=[dict(projectID=11, fileID=-1)])):
            with self.subTest(change=change), self.assertRaises(ValueError):
                content.curseforge_manifest(dict(self.manifest, **change))

    def test_missing_or_disallowed(self):
        for mod, item in [(self.project, {}), (dict(self.project, allowModDistribution=False), self.file),
                          (self.project, dict(self.file, modId=99)), (self.project, dict(self.file, hashes=[])),
                          (self.project, dict(self.file, downloadUrl="https://example.org/x.jar"))]:
            self.client._request = Mock(side_effect=[dict(data=[mod]), dict(data=[item] if item else [])])
            with self.assertRaisesRegex(ValueError, "11/22"):
                self.client.pack_files(self.job, {22: 11})

    def test_cancel_before_network(self):
        self.app.stop.set()
        self.client._request = Mock()
        with self.assertRaises(Cancelled):
            self.client.pack_files(self.job, {22: 11})
        self.client._request.assert_not_called()
