"""Release metadata stays in sync without running a release."""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class VersionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        for name in (
            "scripts/update-version",
            "data/belleprose.spec",
            "data/ch.lkmc.Belleprose.metainfo.xml",
            "extension/metadata.json",
        ):
            target = self.root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, target)

    def run_script(self, version):
        return subprocess.run(
            [sys.executable, "scripts/update-version", version],
            cwd=self.root,
            capture_output=True,
            text=True,
        )

    def extension_version(self):
        return json.loads((self.root / "extension/metadata.json").read_text())["version"]

    def test_release_bump_updates_all_three_versions(self):
        result = self.run_script("1.2.3")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Version: 1.2.3\n", (self.root / "data/belleprose.spec").read_text())
        self.assertIn(
            '<release version="1.2.3"',
            (self.root / "data/ch.lkmc.Belleprose.metainfo.xml").read_text(),
        )
        self.assertEqual(self.extension_version(), 1_002_003)

    def test_same_version_still_repairs_extension_metadata(self):
        path = self.root / "extension/metadata.json"
        data = json.loads(path.read_text())
        data["version"] = 2
        path.write_text(json.dumps(data))
        spec = (self.root / "data/belleprose.spec").read_text()
        version = next(line.split()[1] for line in spec.splitlines() if line.startswith("Version:"))
        result = self.run_script(version)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.extension_version(), 1006)
        self.assertEqual((self.root / "data/belleprose.spec").read_text(), spec)

    def test_invalid_or_older_version_changes_nothing(self):
        paths = [self.root / name for name in (
            "data/belleprose.spec",
            "data/ch.lkmc.Belleprose.metainfo.xml",
            "extension/metadata.json",
        )]
        before = [path.read_bytes() for path in paths]
        for version in ("0.1.5", "1.0", "1.1000.0", "1.0.1000"):
            with self.subTest(version=version):
                self.assertNotEqual(self.run_script(version).returncode, 0)
                self.assertEqual([path.read_bytes() for path in paths], before)

    def test_checked_in_extension_version_matches_package(self):
        spec = (ROOT / "data/belleprose.spec").read_text()
        version = next(line.split()[1] for line in spec.splitlines() if line.startswith("Version:"))
        major, minor, patch = map(int, version.split("."))
        self.assertEqual(
            json.loads((ROOT / "extension/metadata.json").read_text())["version"],
            major * 1_000_000 + minor * 1_000 + patch,
        )


if __name__ == "__main__":
    unittest.main()
