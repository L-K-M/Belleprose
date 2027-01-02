import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).parents[1]
SCRIPT = ROOT / "scripts/update-version"


class UpdateVersionTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        (self.root / "data").mkdir()
        (self.root / "extension").mkdir()
        self.spec = self.root / "data/belleprose.spec"
        self.xml = self.root / "data/ch.lkmc.Belleprose.metainfo.xml"
        self.shell = self.root / "extension/metadata.json"
        self.spec.write_text("Name: belleprose\nVersion: 0.1.6\n")
        self.xml.write_text(
            '<component>\n  <releases>\n    <release version="0.1.6" date="2026-12-27"/>\n'
            "  </releases>\n</component>\n"
        )
        self.shell.write_text('{\n  "uuid": "example@test",\n  "version": 2\n}\n')

    def run_script(self, version):
        return subprocess.run(
            [sys.executable, str(SCRIPT), version],
            cwd=self.root,
            capture_output=True,
            text=True,
            check=False,
        )

    def contents(self):
        return tuple(path.read_bytes() for path in (self.spec, self.xml, self.shell))

    def test_same_version_syncs_shell_metadata_idempotently(self):
        original_spec, original_xml = self.spec.read_bytes(), self.xml.read_bytes()
        result = self.run_script("0.1.6")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(self.shell.read_text()), {"uuid": "example@test", "version": 1006})
        self.assertEqual(self.spec.read_bytes(), original_spec)
        self.assertEqual(self.xml.read_bytes(), original_xml)
        settled = self.contents()
        self.assertEqual(self.run_script("0.1.6").returncode, 0)
        self.assertEqual(self.contents(), settled)

    def test_upgrades_are_monotonic_and_do_not_duplicate_releases(self):
        result = self.run_script("0.2.0")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Version: 0.2.0", self.spec.read_text())
        self.assertEqual(json.loads(self.shell.read_text())["version"], 2000)
        self.assertEqual(self.xml.read_text().count('release version="0.2.0"'), 1)
        settled = self.contents()
        self.assertEqual(self.run_script("0.2.0").returncode, 0)
        self.assertEqual(self.contents(), settled)
        self.assertEqual(self.run_script("1.0.0").returncode, 0)
        self.assertEqual(json.loads(self.shell.read_text())["version"], 1_000_000)

    def test_lower_version_is_rejected_without_writes(self):
        settled = self.contents()
        result = self.run_script("0.1.5")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("higher version", result.stderr)
        self.assertEqual(self.contents(), settled)

    def test_malformed_and_out_of_range_versions_are_rejected_without_writes(self):
        settled = self.contents()
        for version in ("1.0", "v1.0.0", "1.0.0.0", "1.0.-1", "1.1000.0", "1000.0.0"):
            with self.subTest(version=version):
                self.assertNotEqual(self.run_script(version).returncode, 0)
                self.assertEqual(self.contents(), settled)

    def test_checkout_metadata_matches_its_package_version(self):
        spec = (ROOT / "data/belleprose.spec").read_text()
        version = re.search(r"^Version: (\d+)\.(\d+)\.(\d+)$", spec, re.M)
        self.assertIsNotNone(version)
        major, minor, patch = map(int, version.groups())
        expected = major * 1_000_000 + minor * 1_000 + patch
        metadata = json.loads((ROOT / "extension/metadata.json").read_text())
        self.assertEqual(metadata["version"], expected)


if __name__ == "__main__":
    unittest.main()
