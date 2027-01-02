import struct
import unittest
from pathlib import Path


class IconTests(unittest.TestCase):
    def test_desktop_icons_have_their_named_size_and_alpha(self):
        for size in (16, 24, 32, 48, 64, 96, 128, 192, 256, 512):
            with self.subTest(size=size):
                data = (Path(__file__).parents[1] / f"data/icons/{size}x{size}.png").read_bytes()
                self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
                self.assertEqual(data[12:16], b"IHDR")
                width, height, depth, color_type = struct.unpack(">IIBB", data[16:26])
                self.assertEqual((width, height), (size, size))
                self.assertEqual(depth, 8)
                self.assertEqual(color_type, 6)  # RGBA, including the transparent tile margin


if __name__ == "__main__":
    unittest.main()
