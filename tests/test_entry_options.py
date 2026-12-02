"""5-2：speak_text の interrupt・dedupe の指定と、ロックのテスト。サーバーもクリップボードも使わない。"""

import threading
import time
import unittest

from kagikoe.app import Watcher


class FakeSpeaker:
    """stop と add の呼ばれ方だけを記録する。stop_delay があれば、stop の中で待つ。"""

    def __init__(self, stop_delay=0.0):
        self.log = []
        self.added = []
        self.stop_delay = stop_delay

    def stop(self):
        self.log.append("stop")
        if self.stop_delay:
            time.sleep(self.stop_delay)

    def add(self, sentences):
        self.log.append("add")
        self.added.append(list(sentences))


class EntryOptionTests(unittest.TestCase):
    def setUp(self):
        self.reports = []

    def make(self, speaker, **kw):
        return Watcher(speaker, lambda c, m: self.reports.append((c, m)), **kw)

    def test_interrupt_true_overrides_watcher_false(self):
        sp = FakeSpeaker()
        w = self.make(sp, interrupt=False)
        self.assertTrue(w.speak_text("「こんにちは。」", interrupt=True))
        self.assertEqual(sp.log, ["stop", "add"])

    def test_interrupt_false_overrides_watcher_true(self):
        sp = FakeSpeaker()
        w = self.make(sp, interrupt=True)
        self.assertTrue(w.speak_text("「こんにちは。」", interrupt=False))
        self.assertEqual(sp.log, ["add"])

    def test_dedupe_false_speaks_same_text_again_and_does_not_record(self):
        sp = FakeSpeaker()
        w = self.make(sp, interrupt=False)
        t = "「うん。」"
        self.assertTrue(w.speak_text(t, dedupe=False))
        self.assertTrue(w.speak_text(t, dedupe=False))
        self.assertEqual(len(sp.added), 2)
        self.assertTrue(w.speak_text(t))  # 記録に入っていないので、重複にならない
        self.assertFalse(w.speak_text(t))  # ここで初めて記録され、重複になる
        self.assertEqual(len(sp.added), 3)
        self.assertEqual(self.reports[-1], ("gray", "同じ内容なので読みません"))

    def test_dedupe_false_still_skips_unreadable_text(self):
        sp = FakeSpeaker()
        w = self.make(sp)
        self.assertFalse(w.speak_text("こんにちは。", dedupe=False))
        self.assertEqual(sp.log, [])
        self.assertEqual(self.reports, [("yellow", "「」が無いので読みません")])

    def test_concurrent_calls_do_not_interleave_stop_and_add(self):
        sp = FakeSpeaker(stop_delay=0.05)
        w = self.make(sp, interrupt=True)
        results = []

        def call(text):
            results.append(w.speak_text(text))

        threads = [
            threading.Thread(target=call, args=(t,))
            for t in ("「一つ目です。」", "「二つ目です。」")
        ]
        for th in threads:
            th.start()
        for th in threads:
            th.join(5)
        self.assertFalse(any(th.is_alive() for th in threads))
        self.assertEqual(results, [True, True])
        self.assertEqual(sp.log, ["stop", "add", "stop", "add"])


if __name__ == "__main__":
    unittest.main()
# END_OF_TEST_ENTRY_OPTIONS
