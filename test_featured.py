import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import content
from launcher import Launcher


class FeaturedTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.bundled = Path(__file__).parent / "packs"
        self.index = (self.bundled / "shanju.json").read_bytes()
        self.meta = json.loads(self.index)
        self.raw = (self.bundled / f"shanju-{self.meta['version']}.mrpack").read_bytes()

    def test_download_and_cache(self):
        with patch("content._pack_bytes", side_effect=[self.index, self.raw, self.index]) as get:
            for _ in range(2):
                self.assertEqual(content.sync_featured(self.root, self.root), self.meta["sha256"])
            self.assertEqual(get.call_count, 3)
        rows, skipped = content.featured_packs([self.root, self.bundled])
        self.assertEqual(skipped, 0)
        self.assertEqual(sum(r["key"] == self.meta["sha256"] for r in rows), 1)

    def test_bad_release(self):
        for index, raw in [(self.index, b"wrong"), (json.dumps(dict(self.meta, version="../bad")), self.raw)]:
            with patch("content._pack_bytes", side_effect=[index, raw]), self.assertRaises(ValueError):
                content.sync_featured(self.root, self.root)
        self.assertFalse(list(self.root.iterdir()))

    def test_offline_preview(self):
        app = Launcher(self.root)
        (self.root / "featured").mkdir()
        (self.root / "featured/bad.mrpack").write_bytes(b"bad")
        with patch("content._pack_bytes", side_effect=OSError("offline")):
            self.assertIn("error", app.call("syncFeatured"))
            response = app.call("featuredPacks")["value"]
            self.assertGreaterEqual(response["skipped"], 1)
            self.assertIn("error", app.call("featuredPreview", str(self.root)))
            key = hashlib.sha256(self.raw).hexdigest()
            preview = app.call("featuredPreview", key)["value"]
            self.assertTrue(preview["name"].startswith("山居"))
            self.assertEqual(app.pending_pack[1]["featured"], key)
