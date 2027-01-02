"""The Shell overlay's essential underline colours stay legible in both themes."""

import re
import unittest
from pathlib import Path

CSS = (Path(__file__).resolve().parents[1] / "extension/stylesheet.css").read_text()


def luminance(colour):
    channels = [int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    channels = [
        value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4
        for value in channels
    ]
    return sum(weight * value for weight, value in zip((0.2126, 0.7152, 0.0722), channels))


def contrast(first, second):
    lighter, darker = sorted((luminance(first), luminance(second)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


class StylesheetTests(unittest.TestCase):
    def test_underlines_have_enough_contrast_on_light_and_dark_fields(self):
        selectors = {
            "grammar": r"\.belleprose-line\s*\{[^}]*background-color:\s*(#[0-9a-fA-F]{6})",
            "spelling": r"\.belleprose-spell\s*\{[^}]*background-color:\s*(#[0-9a-fA-F]{6})",
            "selected": r"\.belleprose-hit-selected\s+\.belleprose-line\s*\{[^}]*"
            r"background-color:\s*(#[0-9a-fA-F]{6})",
        }
        for name, pattern in selectors.items():
            match = re.search(pattern, CSS)
            self.assertIsNotNone(match, name)
            for background in ("#ffffff", "#242424", "#303030"):
                with self.subTest(name=name, background=background):
                    self.assertGreaterEqual(contrast(match[1], background), 3.0)


if __name__ == "__main__":
    unittest.main()
