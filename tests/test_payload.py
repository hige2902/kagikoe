import unittest

from kagikoe.config import Settings
from kagikoe.tts import build_payload

V1_PAYLOAD = {
    "model": "irodori-tts",
    "input": "文",
    "voice": "refvoice",
    "response_format": "wav",
}


class PayloadTests(unittest.TestCase):
    def test_default_is_same_as_v1(self):
        self.assertEqual(build_payload(Settings(voice="refvoice"), "文"), V1_PAYLOAD)

    def test_default_with_caption(self):
        p = build_payload(Settings(voice="refvoice", caption="明るい声"), "文")
        self.assertEqual(p["irodori"], {"caption": "明るい声"})

    def test_sample_voice_and_cfg_only(self):
        p = build_payload(Settings(preset="sample"), "文")
        self.assertEqual(p["voice"], "sample")
        self.assertEqual(p["irodori"], {"cfg_scale_speaker": 5.0})

    def test_sample_fallback_is_v1(self):
        p = build_payload(Settings(preset="sample", voice="refvoice"), "文", fallback=True)
        self.assertEqual(p, V1_PAYLOAD)


if __name__ == "__main__":
    unittest.main()
