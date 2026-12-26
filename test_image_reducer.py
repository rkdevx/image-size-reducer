"""Tests for image_reducer.py — run with:  python3 -m unittest test_image_reducer -v

Author: Radhakrishan
"""

import os
import random
import tempfile
import unittest

from PIL import Image

import image_reducer
from image_reducer import reduce_image


def make_photo(path, size=(800, 600), fmt=None):
    """A noisy image that does not compress to nothing."""
    rng = random.Random(42)
    img = Image.new("RGB", size)
    img.putdata([(rng.randrange(256), rng.randrange(256), rng.randrange(256))
                 for _ in range(size[0] * size[1])])
    img.save(path, format=fmt, quality=95)
    return path


class TestImageReducer(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.photo = make_photo(os.path.join(self.dir, "photo.jpg"))

    def test_reduces_to_target_kb(self):
        result = reduce_image(self.photo, target_kb=50)
        self.assertLessEqual(result.final_kb, 50)
        self.assertGreater(result.final_kb, 25)  # close to target, not crushed

    def test_target_in_mb(self):
        result = reduce_image(self.photo, target_mb=0.05)  # ~51 KB
        self.assertLessEqual(result.final_kb, 0.05 * 1024)

    def test_small_target_still_fits(self):
        result = reduce_image(self.photo, target_kb=10)
        self.assertLessEqual(result.final_kb, 10)

    def test_already_small_is_copied_unchanged(self):
        small = make_photo(os.path.join(self.dir, "small.jpg"), size=(40, 30))
        result = reduce_image(small, target_kb=500)
        self.assertIsNone(result.quality)
        self.assertAlmostEqual(result.final_kb, result.original_kb)

    def test_all_input_formats(self):
        for ext, fmt in [("png", "PNG"), ("webp", "WEBP"), ("bmp", "BMP"),
                         ("tiff", "TIFF"), ("gif", "GIF")]:
            src = make_photo(os.path.join(self.dir, f"in.{ext}"),
                             size=(400, 300), fmt=fmt)
            result = reduce_image(src, target_kb=40, output_format="jpg")
            self.assertLessEqual(result.final_kb, 40, ext)
            with Image.open(result.output_path) as img:
                self.assertEqual(img.format, "JPEG", ext)

    def test_output_format_choice(self):
        for ext, fmt in [("jpg", "JPEG"), ("png", "PNG"), ("webp", "WEBP"),
                         ("bmp", "BMP"), ("tiff", "TIFF"), ("gif", "GIF")]:
            out = os.path.join(self.dir, f"out.{ext}")
            result = reduce_image(self.photo, target_kb=200,
                                  output_path=out, output_format=ext)
            self.assertLessEqual(result.final_kb, 200, ext)
            with Image.open(out) as img:
                self.assertEqual(img.format, fmt, ext)

    def test_heic_avif_plugin_behaviour(self):
        # With plugins installed these convert; without, the error must
        # name the exact pip install instead of crashing obscurely.
        for ext, ok, pkg in [("heic", image_reducer._HEIF_OK, "pillow-heif"),
                             ("avif", image_reducer._AVIF_OK, "pillow-avif-plugin")]:
            if ok:
                out = os.path.join(self.dir, f"out.{ext}")
                result = reduce_image(self.photo, target_kb=100,
                                      output_path=out, output_format=ext)
                self.assertLessEqual(result.final_kb, 100, ext)
            else:
                with self.assertRaises(RuntimeError) as ctx:
                    reduce_image(self.photo, target_kb=100, output_format=ext)
                self.assertIn(pkg, str(ctx.exception))

    def test_bad_arguments_rejected(self):
        with self.assertRaises(ValueError):
            reduce_image(self.photo, target_kb=0)
        with self.assertRaises(ValueError):
            reduce_image(self.photo)  # no target at all
        with self.assertRaises(ValueError):
            reduce_image(self.photo, target_kb=10, target_mb=1)  # both
        with self.assertRaises(ValueError):
            reduce_image(self.photo, target_kb=10, output_format="xyz")


if __name__ == "__main__":
    unittest.main()
