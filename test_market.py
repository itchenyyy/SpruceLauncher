import hashlib
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import aliases
import content
import curseforge
import market
import updates
from installer import Installer
from launcher import Launcher


class MarketTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.home = Path(d.name).resolve()
        self.job = Installer(self.home, Mock(), threading.Event())
        self.info = dict(kind="Fabric", base="1.21.1")
        self.cf = curseforge.CurseForge("test-only")
        self.mod = dict(name="Sodium", slug="sodium", id=123, summary="demo", authors=[dict(name="Test")],
                        isAvailable=True, allowModDistribution=True, downloadCount=100)
        self.jar = dict(id=456,modId=123,displayName="demo",fileName="demo.jar",fileDate="2026-03-10",
                        releaseType=1,isAvailable=True,downloadUrl="https://edge.forgecdn.net/files/demo.jar",
                        hashes=[dict(algo=1,value="a"*40)],gameVersions=["Fabric","1.21.1"])
        self.r = dict(data=[self.mod],pagination=dict(totalCount=1))

    def test_full_catalog_and_alias(self):
        with patch("market.mr_get",return_value=dict(hits=[],total_hits=80694)) as get:
            result=market.search(self.home,"机械动力",source="mr",offset=80000)
            self.assertTrue(result["more"])
            self.assertEqual(get.call_args.kwargs["offset"],80000)
            self.assertEqual(get.call_args.kwargs["query"],"Create")
            self.assertNotIn("versions:", get.call_args.kwargs["facets"])
        self.assertEqual(aliases.translate("钠",aliases.names()),"Sodium")

    def test_aggregate(self):
        mr = dict(title="Sodium",slug="sodium",project_id="MR",author="Test",downloads=110)
        with patch("market.get_key",return_value="test"),patch("market.mr_search",return_value=([mr],1)), \
             patch.object(curseforge.CurseForge,"get",return_value=self.r) as get:
            result=market.search(self.home,"钠",game="1.21.1",loader="fabric",sort="downloads")
            self.assertEqual(len(result["hits"]),1)
            self.assertEqual(len(result["hits"][0]["projects"]),2)
            self.assertEqual(result["totals"],{"mr":1,"cf":1})
            self.assertEqual(get.call_args.kwargs["modLoaderType"],4)
            self.assertEqual(get.call_args.kwargs["sortField"],6)

    def test_cf_unavailable(self):
        with patch("market.get_key",return_value="test"),patch("market.mr_search",return_value=([],0)), \
             patch.object(curseforge.CurseForge,"get",side_effect=ValueError("unavailable")):
            result=market.search(self.home)
            self.assertEqual(result["totals"],{"mr":0})
            self.assertTrue(result["warnings"])

    def test_cf_plan(self):
        dep=dict(self.jar,modId=89,id=90,fileName="dep.jar")
        with patch.object(self.cf,"project",return_value=self.mod),patch.object(self.cf,"versions",
             side_effect=[([dict(self.jar,dependencies=[dict(relationType=3,modId=89)])],1),([dep],1)]):
            files=self.cf.plan(self.job,self.info,123,"456")
            self.assertEqual(list(files),["demo.jar","dep.jar"])
            self.assertEqual(files["dep.jar"]["cf"],89)
            self.assertEqual(files["demo.jar"]["title"],"Sodium")
            self.assertEqual(files["dep.jar"]["version_label"],"demo")

    def test_cf_permission(self):
        with patch.object(self.cf,"project",return_value=dict(self.mod,allowModDistribution=False)):
            with self.assertRaises(ValueError):
                self.cf.plan(self.job,self.info,123)

    def test_cf_bad_host(self):
        bad=dict(self.jar,downloadUrl="https://example.org/x.jar")
        with patch.object(self.cf,"project",return_value=self.mod),patch.object(self.cf,"versions",return_value=([bad],1)):
            with self.assertRaises(ValueError):
                self.cf.plan(self.job,self.info,123)

    def test_protected_key(self):
        app=Launcher(self.home)
        key="my-test-only-value"
        with patch.object(curseforge.CurseForge,"get",return_value={"data":{}}):
            response=app.call("sourceSettings",dict(key=key,autoMods=True))
        self.assertTrue(response["value"]["hasCF"])
        self.assertEqual(curseforge.get_key(self.home),key)
        self.assertNotIn(key,str(response))
        for f in self.home.iterdir():
            self.assertNotIn(key.encode(),f.read_bytes())
        curseforge.save_key(self.home,"")

    def test_modrinth_pin(self):
        self.job.load=Mock(return_value=dict(project_id="other"))
        with self.assertRaises(ValueError):
            content.mod_plan(self.job,self.info,"sodium","ABC123")

    def test_dependency_preview_matches_install_status(self):
        folder = self.home / "mods"
        folder.mkdir()
        (folder / "fabric-api.jar").write_bytes(b"present")
        (folder / "library.jar.disabled").write_bytes(b"disabled")
        digest = hashlib.sha1(b"present").hexdigest()
        files = {
            "main.jar": dict(project_id="MAIN", version_label="1.2", sha1=digest),
            "fabric-api.jar": dict(project_id="API", version_label="2.0", sha1=digest),
            "library.jar": dict(project_id="LIB", version_label="3.0", sha1=digest),
        }
        self.job.load = Mock(return_value=[
            dict(id="MAIN", title="Main Mod"), dict(id="API", title="Fabric API"),
            dict(id="LIB", title="Support Library"),
        ])
        preview = content.mod_preview(self.job, folder, files)
        self.assertEqual((preview["main"]["title"],preview["main"]["status"]),
                         ("Main Mod","download"))
        self.assertEqual([(mod["title"],mod["version"],mod["status"]) for mod in preview["dependencies"]],
                         [("Fabric API","2.0","installed"),("Support Library","3.0","disabled")])
        (folder / "fabric-api.jar").write_bytes(b"other version")
        self.assertEqual(content.mod_preview(self.job, folder, files)["dependencies"][0]["status"],
                         "conflict")
        with self.assertRaisesRegex(ValueError, "同名文件"):
            content.add_mods(self.job, folder, files)

    def test_changed_jar(self):
        folder=self.home/"mods"
        folder.mkdir()
        (folder/"old.jar").write_bytes(b"changed")
        with patch.object(Installer,"batch"),self.assertRaises(ValueError):
            content.add_mods(self.job,folder,{},("old.jar","0"*40))
        self.assertEqual((folder/"old.jar").read_bytes(),b"changed")

    def test_update_rollback(self):
        folder=self.home/"mods"
        folder.mkdir()
        (folder/"old.jar").write_bytes(b"old")
        digest=hashlib.sha1(b"old").hexdigest()
        with patch.object(Installer,"batch"),self.assertRaises(OSError):
            content.add_mods(self.job,folder,{"new.jar":{"sha1":"f"*40}},("old.jar",digest))
        self.assertEqual((folder/"old.jar").read_bytes(),b"old")

    def test_ignore_downgrade(self):
        (self.home/"test.jar").write_bytes(b"demo")
        sha=hashlib.sha1(b"demo").hexdigest()
        def mock_post(route,data):
            return {sha:dict(project_id="X",date_published="2026" if route=="version_files" else "2025")}
        with patch("updates.post",side_effect=mock_post):
            result=updates.check(self.home,self.home,self.info)
            self.assertEqual(result["recognized"],1)
            self.assertFalse(result["items"])
