import json
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class UpdateVersionTests(unittest.TestCase):
    def test_version_bump_increments_shell_extension_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            (work / "data").mkdir()
            (work / "extension").mkdir()
            (work / "data/belleprose.spec").write_text(
                "Name: belleprose\nVersion: 0.1.6\nRelease: 1\n", encoding="utf-8"
            )
            (work / "data/ch.lkmc.Belleprose.metainfo.xml").write_text(
                "<component>\n"
                "  <releases>\n"
                '    <release version="0.1.6" date="2026-12-27"/>\n'
                "  </releases>\n"
                "</component>\n",
                encoding="utf-8",
            )
            (work / "extension/metadata.json").write_text(
                '{\n  "version": 2\n}\n', encoding="utf-8"
            )

            subprocess.run(
                ["python3", str(ROOT / "scripts/update-version"), "0.1.7"],
                cwd=work,
                check=True,
            )

            self.assertIn("Version: 0.1.7", (work / "data/belleprose.spec").read_text())
            self.assertIn(
                '<release version="0.1.7"',
                (work / "data/ch.lkmc.Belleprose.metainfo.xml").read_text(),
            )
            self.assertEqual(
                json.loads((work / "extension/metadata.json").read_text())["version"], 3
            )


if __name__ == "__main__":
    unittest.main()
