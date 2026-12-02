"""3-c：声のプリセット切替（Speaker.set_preset）のテスト。サーバーは使わない。"""

import threading
import time
import unittest
from unittest import mock

from kagikoe import speaker as sp
from kagikoe import tts
from kagikoe.config import PRESETS, Settings


def wait_until(pred, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if pred():
            return True
        time.sleep(0.01)
    return False


def make_item(speaker, text="文"):
    """add() が積むときと同じ形（その時点の設定と声の世代を持つ文）を作る。"""
    return sp._Item(text, settings=speaker._settings, voice_gen=speaker._voice_gen)


def fault_unless_fallback(calls):
    """プリセットの声では500、今までの声（fallback=True）では成功する偽物。"""

    def fake(settings, sentence, fallback=False):
        calls.append(fallback)
        if not fallback:
            raise tts.TtsServerFault("500")
        return b"wav"

    return fake


class PresetSwitchTests(unittest.TestCase):
    def setUp(self):
        self.reports = []
        self.speaker = None

    def tearDown(self):
        if self.speaker is not None:
            self.speaker.shutdown()

    def make(self, preset="default", **kw):
        self.speaker = sp.Speaker(
            Settings(preset=preset, **kw), lambda color, msg: self.reports.append((color, msg))
        )
        return self.speaker

    def colors(self):
        return [c for c, _ in self.reports]

    # ---- 同期のテスト（_synth を直接呼ぶ） ----

    def test_unknown_name_raises_and_keeps_state(self):
        s = self.make("default")
        self.reports.clear()
        gen = s._voice_gen
        with self.assertRaises(ValueError):
            s.set_preset("nope")
        self.assertEqual(s.preset, "default")
        self.assertEqual(s._voice_gen, gen)
        self.assertEqual(self.reports, [])

    def test_same_name_in_normal_state_does_nothing(self):
        s = self.make("sample")
        self.reports.clear()
        gen = s._voice_gen
        s.set_preset("sample")
        self.assertEqual(s._voice_gen, gen)
        self.assertEqual(self.reports, [])

    def test_switch_changes_preset_and_reports_gray(self):
        s = self.make("default")
        self.reports.clear()
        s.set_preset("sample")
        self.assertEqual(s.preset, "sample")
        self.assertEqual(s._voice_gen, 1)
        self.assertEqual(self.reports, [("gray", "声のプリセット: sample（次のコピーから）")])

    def test_switch_keeps_other_settings(self):
        s = self.make("default", voice="v1", caption="c1", emoji=True)
        s.set_preset("sample")
        self.assertEqual((s._settings.voice, s._settings.caption, s._settings.emoji), ("v1", "c1", True))

    def test_preset_names(self):
        s = self.make("default")
        self.assertEqual(s.preset_names[0], "default")
        self.assertEqual(set(s.preset_names), set(PRESETS))

    def test_synth_uses_settings_the_item_was_queued_with(self):
        s = self.make("default")
        before = make_item(s, "前")
        s.set_preset("sample")
        after = make_item(s, "後")
        seen = []

        def fake(settings, sentence, fallback=False):
            seen.append((sentence, settings.preset, fallback))
            return b"wav"

        with mock.patch.object(tts, "synthesize", fake):
            s._synth(before)
            s._synth(after)
        self.assertEqual(seen, [("前", "default", False), ("後", "sample", False)])

    def test_old_generation_failure_does_not_touch_state(self):
        s = self.make("sample")
        old = make_item(s)
        s.set_preset("default")
        self.reports.clear()
        calls = []
        with mock.patch.object(tts, "synthesize", fault_unless_fallback(calls)):
            self.assertEqual(s._synth(old), b"wav")
        self.assertEqual(calls, [False, True])  # その1文だけ今までの声で読む
        self.assertFalse(s._fallback)
        self.assertNotIn("yellow", self.colors())

    def test_retry_after_fallback_clears_and_reports(self):
        s = self.make("sample")
        calls = []
        with mock.patch.object(tts, "synthesize", fault_unless_fallback(calls)):
            s._synth(make_item(s))
        self.assertTrue(s._fallback)
        gen = s._voice_gen
        self.reports.clear()
        s.set_preset("sample")
        self.assertFalse(s._fallback)
        self.assertEqual(s._voice_gen, gen + 1)
        self.assertEqual(self.reports, [("gray", "声のプリセット: sample（もう一度試します）")])
        ok_calls = []

        def ok(settings, sentence, fallback=False):
            ok_calls.append(fallback)
            return b"wav"

        with mock.patch.object(tts, "synthesize", ok):
            s._synth(make_item(s))
        self.assertEqual(ok_calls, [False])

    def test_failure_after_retry_sticks_again(self):
        s = self.make("sample")
        calls = []
        with mock.patch.object(tts, "synthesize", fault_unless_fallback(calls)):
            s._synth(make_item(s))
            s.set_preset("sample")
            self.reports.clear()
            s._synth(make_item(s))
        self.assertEqual(calls, [False, True, False, True])
        self.assertTrue(s._fallback)
        self.assertEqual(self.colors().count("yellow"), 1)

    # ---- スレッドを使うテスト（add() 経由。1文目の生成を止めて、キューの状態を作る） ----

    def test_switch_applies_from_next_add_and_does_not_stop(self):
        s = self.make("sample")
        gate = threading.Event()
        calls = []

        def fake(settings, sentence, fallback=False):
            calls.append((sentence, settings.preset, fallback))
            if sentence == "a":
                gate.wait(5)
            return b"wav"

        with mock.patch.object(tts, "synthesize", fake), mock.patch.object(tts, "play", lambda wav: None):
            s.add(["a", "b", "c"])
            self.assertTrue(wait_until(lambda: len(calls) == 1))
            with mock.patch.object(tts, "stop") as stop_mock:
                s.set_preset("default")
            stop_mock.assert_not_called()  # いまの読み上げは止めない
            s.add(["d"])
            gate.set()
            self.assertTrue(wait_until(lambda: ("gray", "待機中") in self.reports))
        self.assertEqual(
            calls,
            [("a", "sample", False), ("b", "sample", False), ("c", "sample", False), ("d", "default", False)],
        )

    def test_retry_retargets_queued_items(self):
        s = self.make("sample")
        s._fallback = True  # すでにフォールバック中の状態を作る
        gate = threading.Event()
        calls = []

        def fake(settings, sentence, fallback=False):
            calls.append((sentence, fallback))
            if sentence == "a":
                gate.wait(5)
            if not fallback:
                raise tts.TtsServerFault("500")
            return b"wav"

        with mock.patch.object(tts, "synthesize", fake), mock.patch.object(tts, "play", lambda wav: None):
            s.add(["a", "b", "c"])
            self.assertTrue(wait_until(lambda: calls == [("a", True)]))
            self.reports.clear()
            s.set_preset("sample")  # 再試行（積み済みの b と c は、新しい世代に付け替わる）
            gate.set()
            self.assertTrue(wait_until(lambda: ("gray", "待機中") in self.reports))
        # b の最初の失敗で再固定され、c は最初から今までの声になる
        self.assertEqual(calls, [("a", True), ("b", False), ("b", True), ("c", True)])
        self.assertEqual(self.colors().count("yellow"), 1)
        self.assertTrue(s._fallback)


if __name__ == "__main__":
    unittest.main()
# END_OF_TEST_PRESET
