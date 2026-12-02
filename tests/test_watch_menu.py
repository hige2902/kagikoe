import pathlib
import unicodedata
import unittest

from kagikoe import gui

EXPECTED = [
    "KATAKANA LETTER KU",
    "KATAKANA LETTER RI",
    "KATAKANA LETTER SMALL TU",
    "KATAKANA LETTER PU",
    "KATAKANA LETTER BO",
    "KATAKANA-HIRAGANA PROLONGED SOUND MARK",
    "KATAKANA LETTER DO",
    "HIRAGANA LETTER WO",
    "CJK UNIFIED IDEOGRAPH-76E3",
    "CJK UNIFIED IDEOGRAPH-8996",
]


class WatchMenuTests(unittest.TestCase):
    def test_label_characters(self):
        self.assertEqual([unicodedata.name(c) for c in gui.WATCH_LABEL], EXPECTED)

    def test_source_wiring(self):
        text = pathlib.Path(gui.__file__).read_text(encoding="utf-8")
        self.assertIn("label=WATCH_LABEL, variable=watch_var", text)
        self.assertNotIn("watch_idx", text)
        self.assertNotIn("command=toggle_watch", text)
        self.assertGreaterEqual(text.count("watch_var.set("), 3)


if __name__ == "__main__":
    unittest.main()
