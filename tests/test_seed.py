import contextlib
import io
import unittest

from kagikoe.config import Settings, parse_args
from kagikoe.tts import build_payload


def parse(argv):
    with contextlib.redirect_stderr(io.StringIO()):
        return parse_args(argv)


class SeedPayloadTests(unittest.TestCase):
    def test_none_voice_gets_the_seed(self):
        p = build_payload(Settings(voice="none"), "x")
        self.assertEqual(p["voice"], "none")
        self.assertEqual(p["irodori"], {"seed": 1234})

    def test_custom_seed(self):
        p = build_payload(Settings(voice="none", seed=7), "x")
        self.assertEqual(p["irodori"]["seed"], 7)

    def test_caption_and_seed_together(self):
        p = build_payload(Settings(voice="none", caption="c"), "x")
        self.assertEqual(p["irodori"], {"caption": "c", "seed": 1234})

    def test_reference_voice_gets_no_seed(self):
        p = build_payload(Settings(voice="refvoice"), "x")
        self.assertNotIn("irodori", p)

    def test_preset_voice_gets_no_seed(self):
        p = build_payload(Settings(preset="sample"), "x")
        self.assertNotIn("seed", p["irodori"])

    def test_fallback_to_none_voice_gets_the_seed(self):
        p = build_payload(Settings(voice="none", preset="sample"), "x", fallback=True)
        self.assertEqual(p["irodori"], {"seed": 1234})


class SeedArgsTests(unittest.TestCase):
    def test_default(self):
        self.assertEqual(parse([]).seed, 1234)

    def test_value(self):
        self.assertEqual(parse(["--seed", "42"]).seed, 42)
        self.assertEqual(parse(["--seed", "0"]).seed, 0)
        self.assertEqual(parse(["--seed", "2147483647"]).seed, 2147483647)

    def test_out_of_range(self):
        for v in ("-1", "2147483648", "x"):
            with self.assertRaises(SystemExit):
                parse(["--seed", v])


if __name__ == "__main__":
    unittest.main()
