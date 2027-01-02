import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class VersionTests(unittest.TestCase):
    def run_update(self, old, new):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for folder in ("data", "extension", "scripts"):
                (root / folder).mkdir()
            (root / "data/belleprose.spec").write_text(f"Version: {old}\n")
            (root / "data/ch.lkmc.Belleprose.metainfo.xml").write_text(
                '<component><releases></releases></component>'
            )
            (root / "extension/metadata.json").write_text(
                (ROOT / "extension/metadata.json").read_text()
            )
            (root / "scripts/update-version").write_text(
                (ROOT / "scripts/update-version").read_text()
            )
            result = subprocess.run(
                [sys.executable, "scripts/update-version", new],
                cwd=root,
                capture_output=True,
                text=True,
            )
            files = {
                name: (root / name).read_text()
                for name in (
                    "data/belleprose.spec",
                    "data/ch.lkmc.Belleprose.metainfo.xml",
                    "extension/metadata.json",
                )
            }
            return result, files

    def test_release_bump_updates_shell_extension_version(self):
        result, files = self.run_update("0.1.6", "0.1.7")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(files["extension/metadata.json"])["version"], 1007)
        self.assertIn("Version: 0.1.7", files["data/belleprose.spec"])
        self.assertIn('version="0.1.7"', files["data/ch.lkmc.Belleprose.metainfo.xml"])

    def test_extension_version_orders_patch_and_minor_releases(self):
        for old, new, expected in (
            ("0.1.9", "0.1.10", 1010),
            ("0.1.10", "0.2.0", 2000),
            ("0.2.0", "1.0.0", 1_000_000),
        ):
            with self.subTest(old=old, new=new):
                result, files = self.run_update(old, new)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(json.loads(files["extension/metadata.json"])["version"], expected)

    def test_invalid_release_does_not_touch_metadata(self):
        for old, new in (("0.1.6", "0.1.5"), ("0.1.6", "0.1.1000")):
            with self.subTest(old=old, new=new):
                result, files = self.run_update(old, new)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(
                    files["extension/metadata.json"],
                    (ROOT / "extension/metadata.json").read_text(),
                )


if __name__ == "__main__":
    unittest.main()
