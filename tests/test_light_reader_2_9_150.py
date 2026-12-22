"""2.9.150: the built-in photo / handwriting reader: what it accepts, and that it never decides a doubtful figure."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import nanza_paths  # noqa: F401
import light_reader
import neural_reader


class Rules(unittest.TestCase):
    def test_arabic_amounts_use_the_comma_as_decimal(self):
        for written, amount in (("1250,50", "1250.50"), ("1,250,50", "1250.50"), ("1,250,000", "1250000"), ("89,500,000", "89500000"), ("720,0", "720.0"),
                                ("18/10/2026", "18/10/2026"), ("45", "45")):
            with self.subTest(written=written): self.assertEqual(light_reader.plain_amount(written), amount)

    def test_the_alphabet_of_the_digits_is_decided_by_the_page(self):
        latin = {"text": "1250.00", "number": True, "latin": ("1250.00", .99), "arabic": ("12", .95)}
        arabic = {"text": "VCo", "number": False, "latin": ("7", .4), "arabic": ("7250,50", .98)}
        self.assertFalse(light_reader._in_arabic_digits([latin, latin])); self.assertTrue(light_reader._in_arabic_digits([arabic, arabic]))
        self.assertFalse(light_reader._in_arabic_digits([latin, latin, arabic]))

    def enhanced(self, total):
        class Reader:
            LightReaderError = light_reader.LightReaderError; doubtful_fields = staticmethod(light_reader.doubtful_fields)
            @staticmethod
            def read(_path):
                rows = [("Invoice No: A-77", 0), ("Date: 12/03/2026", 1), ("Currency: USD", 2), ("Subtotal: 1000.00", 3), ("VAT: 110.00", 4), (f"Grand Total: {total}", 5)]
                return [{"texts": [t for t, _ in rows], "scores": [.99] * 6, "boxes": [[0, y * 50, 400, y * 50 + 30] for _, y in rows], "doubtful": [total]}]
        return neural_reader.enhance("photo.jpg", {"text": "", "notes": ""}, Reader)

    def test_a_doubtful_figure_is_left_for_the_user(self):
        result = self.enhanced("1170.00")
        self.assertEqual(result["subtotal"], 1000.0); self.assertIsNone(result["total"])
        self.assertTrue(any("total" in w and "1170.0" in w for w in result["review_warnings"]))

    def test_figures_that_add_up_confirm_each_other(self):
        self.assertEqual(self.enhanced("1110.00")["total"], 1110.0)

    def test_a_failure_keeps_the_first_reading(self):
        class Broken:
            LightReaderError = light_reader.LightReaderError
            @staticmethod
            def read(_path): raise light_reader.LightReaderError("no picture")
        result = neural_reader.enhance("photo.jpg", {"text": "x", "total": 5.0}, Broken)
        self.assertEqual(result["total"], 5.0); self.assertIn("no picture", " ".join(result["review_warnings"]))


@unittest.skipUnless(light_reader.ready(), "onnxruntime or the models are not installed")
class Reading(unittest.TestCase):
    def test_a_photo_of_a_page_is_read(self):
        from PIL import Image, ImageDraw, ImageFont
        fonts = nanza_paths.ROOT / "Assets" / "fonts"; font = next(iter(sorted(fonts.rglob("*.ttf"))), None)
        if font is None: self.skipTest("no font")
        picture = Image.new("RGB", (1200, 900), "white"); draw = ImageDraw.Draw(picture); face = ImageFont.truetype(str(font), 44)
        for y, text in ((60, "Invoice No: 48213"), (160, "Date: 17/04/2026"), (260, "Currency: USD"), (460, "Subtotal: 2350.00"), (560, "VAT 11%: 258.50"), (660, "Grand Total: 2608.50")):
            draw.text((80, y), text, font=face, fill="black")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "photo.png"; picture.save(path)
            text = neural_reader.reading_text(light_reader.read(path)[0])
        for part in ("48213", "17/04/2026", "2350.00", "2608.50"): self.assertIn(part, text)

    def test_a_blank_page_gives_nothing(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "blank.png"; Image.new("RGB", (800, 600), "white").save(path)
            self.assertEqual(light_reader.read(path)[0]["texts"], [])


if __name__ == "__main__":
    unittest.main()
