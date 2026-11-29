"""Images sent for description fit the private GPU gateway's limits (4 MiB; PNG/JPEG/GIF/WebP)."""
import io
import os
import unittest

from PIL import Image

from app.api import model_tasks
from app.api import repository


def encoded(image, fmt):
    out = io.BytesIO()
    image.save(out, fmt)
    return out.getvalue()


class VisionRenditionTests(unittest.TestCase):
    def test_limits_match_the_gateway(self):
        self.assertEqual(repository._VISION_IMAGE_BYTES, model_tasks.MAX_IMAGE_BYTES)

    def test_an_image_that_fits_is_sent_unchanged(self):
        data = encoded(Image.new("RGB", (64, 48), "white"), "PNG")
        self.assertEqual(repository.vision_rendition(data), (data, None))

    def test_an_oversized_scan_is_sent_as_a_reduced_jpeg(self):
        noise = Image.frombytes("RGB", (2600, 2000), os.urandom(2600 * 2000 * 3))
        data = encoded(noise, "PNG")
        self.assertGreater(len(data), repository._VISION_IMAGE_BYTES)
        sent, rendition = repository.vision_rendition(data)
        self.assertLessEqual(len(sent), model_tasks.MAX_IMAGE_BYTES)
        self.assertTrue(sent.startswith(b"\xff\xd8\xff"))
        self.assertEqual(rendition["reason"], "size")
        self.assertEqual(rendition["original_size"], [2600, 2000])
        self.assertLessEqual(max(rendition["sent_size"]), 2048)

    def test_an_unsupported_format_is_converted(self):
        data = encoded(Image.new("L", (300, 200), 128), "TIFF")
        sent, rendition = repository.vision_rendition(data)
        self.assertTrue(sent.startswith(b"\xff\xd8\xff"))
        self.assertEqual(rendition["reason"], "format")

    def test_unreadable_bytes_go_as_before_unless_too_large(self):
        small = b"not an image" * 10
        self.assertEqual(repository.vision_rendition(small), (small, None))
        self.assertEqual(repository.vision_rendition(b"x" * (repository._VISION_IMAGE_BYTES + 1)), (None, None))


if __name__ == "__main__":
    unittest.main()
