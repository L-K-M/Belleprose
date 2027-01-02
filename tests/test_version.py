import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/update-version"


class UpdateVersionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        for folder in ("data", "extension"):
            (self.root / folder).mkdir()
        (self.root / "data/belleprose.spec").write_text(
            "Name: belleprose\nVersion: 0.1.6\n"
        )
        (self.root / "data/ch.lkmc.Belleprose.metainfo.xml").write_text(
            "<component><releases>\n"
            '    <release version="0.1.6" date="2026-12-27"/>\n'
            "</releases></component>\n"
        )
        (self.root / "extension/metadata.json").write_text(
            json.dumps({"uuid": "belleprose@lkmc.ch", "version": 2}, indent=2) + "\n"
        )

    def run_version(self, version):
        return subprocess.run(
            [sys.executable, str(SCRIPT), version],
            cwd=self.root,
            capture_output=True,
            text=True,
        )

    def test_bump_updates_spec_appstream_and_extension_version(self):
        result = self.run_version("0.2.1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Version: 0.2.1\n", (self.root / "data/belleprose.spec").read_text())
        self.assertIn(
            '<release version="0.2.1"',
            (self.root / "data/ch.lkmc.Belleprose.metainfo.xml").read_text(),
        )
        metadata = json.loads((self.root / "extension/metadata.json").read_text())
        self.assertEqual(metadata["version"], 2001)

    def test_same_version_repairs_stale_extension_metadata(self):
        result = self.run_version("0.1.6")
        self.assertEqual(result.returncode, 0, result.stderr)
        metadata = json.loads((self.root / "extension/metadata.json").read_text())
        self.assertEqual(metadata["version"], 1006)
        self.assertEqual(
            (self.root / "data/ch.lkmc.Belleprose.metainfo.xml").read_text().count("<release "),
            1,
        )

    def test_rejects_old_versions_and_colliding_components(self):
        for version in ("0.1.5", "0.1.1000"):
            with self.subTest(version=version):
                result = self.run_version(version)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(
                    json.loads((self.root / "extension/metadata.json").read_text())["version"],
                    2,
                )


if __name__ == "__main__":
    unittest.main()
