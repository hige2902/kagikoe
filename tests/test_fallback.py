import unittest
from unittest import mock

from kagikoe import speaker as sp
from kagikoe import tts
from kagikoe.config import Settings


class FallbackTests(unittest.TestCase):
    def setUp(self):
        self.reports = []
        self.speaker = None

    def tearDown(self):
        if self.speaker is not None:
            self.speaker.shutdown()

    def make(self, preset):
        self.speaker = sp.Speaker(
            Settings(preset=preset), lambda color, msg: self.reports.append(color)
        )
        return self.speaker

    def test_500_falls_back_and_sticks(self):
        calls = []

        def fake(settings, sentence, fallback=False):
            calls.append(fallback)
            if not fallback:
                raise tts.TtsServerFault("500")
            return b"wav"

        s = self.make("sample")
        with mock.patch.object(tts, "synthesize", fake):
            self.assertEqual(s._synth(sp._Item("文")), b"wav")
            self.assertEqual(s._synth(sp._Item("文")), b"wav")
        self.assertEqual(calls, [False, True, True])
        self.assertEqual(self.reports.count("yellow"), 1)

    def test_both_fail_reports_original_error(self):
        def fake(settings, sentence, fallback=False):
            if fallback:
                raise tts.TtsBusy("503")
            raise tts.TtsServerFault("500")

        s = self.make("sample")
        with mock.patch.object(tts, "synthesize", fake):
            with self.assertRaises(tts.TtsServerFault):
                s._synth(sp._Item("文"))
        self.assertEqual(self.reports.count("yellow"), 0)

    def test_default_preset_does_not_fall_back(self):
        calls = []

        def fake(settings, sentence, fallback=False):
            calls.append(fallback)
            raise tts.TtsServerFault("500")

        s = self.make("default")
        with mock.patch.object(tts, "synthesize", fake):
            with self.assertRaises(tts.TtsServerFault):
                s._synth(sp._Item("文"))
        self.assertEqual(calls, [False])

    def test_503_does_not_fall_back(self):
        calls = []

        def fake(settings, sentence, fallback=False):
            calls.append(fallback)
            raise tts.TtsBusy("503")

        s = self.make("sample")
        with mock.patch.object(tts, "synthesize", fake):
            with self.assertRaises(tts.TtsBusy):
                s._synth(sp._Item("文"))
        self.assertEqual(calls, [False])


if __name__ == "__main__":
    unittest.main()
