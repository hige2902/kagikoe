"""4 入口の整理：Watcher.speak_text（文字列を受け取って読む入口）のテスト。サーバーもクリップボードも使わない。"""

import unittest
from unittest import mock

from kagikoe import app
from kagikoe.app import Watcher


class FakeSpeaker:
    """stop と add の呼ばれ方だけを記録する。"""

    def __init__(self, log):
        self.log = log
        self.added = []

    def stop(self):
        self.log.append("stop")

    def add(self, sentences):
        self.log.append("add")
        self.added.append(list(sentences))


class EntryTests(unittest.TestCase):
    def setUp(self):
        self.log = []
        self.reports = []
        self.sp = FakeSpeaker(self.log)

    def make(self, **kw):
        return Watcher(self.sp, lambda c, m: self.reports.append((c, m)), **kw)

    def test_bracketed_text_is_spoken(self):
        w = self.make()
        self.assertTrue(w.speak_text("「こんにちは。」"))
        self.assertEqual(self.sp.added, [["こんにちは。"]])
        self.assertEqual(self.reports, [("green", "1文を読み上げます")])

    def test_text_without_brackets_is_not_spoken(self):
        w = self.make()
        self.assertFalse(w.speak_text("こんにちは。"))
        self.assertEqual(self.log, [])
        self.assertEqual(self.reports, [("yellow", "「」が無いので読みません")])

    def test_full_mode_speaks_whole_text(self):
        w = self.make()
        self.assertTrue(w.speak_text("こんにちは。", full=True))
        self.assertEqual(self.sp.added, [["こんにちは。"]])
        self.assertEqual(self.reports, [("green", "全文：1文を読み上げます")])

    def test_full_mode_symbols_only_is_not_spoken(self):
        w = self.make()
        self.assertFalse(w.speak_text("***", full=True))
        self.assertEqual(self.log, [])
        self.assertEqual(self.reports, [("yellow", "読める文字が無いので読みません")])

    def test_full_none_follows_watcher_setting_on(self):
        w = self.make(full_text=True)
        self.assertTrue(w.speak_text("こんにちは。"))
        self.assertEqual(self.reports, [("green", "全文：1文を読み上げます")])

    def test_full_none_follows_watcher_setting_off(self):
        w = self.make(full_text=False)
        self.assertFalse(w.speak_text("こんにちは。"))
        self.assertEqual(self.reports, [("yellow", "「」が無いので読みません")])

    def test_explicit_full_overrides_watcher_setting(self):
        w = self.make(full_text=True)
        self.assertFalse(w.speak_text("こんにちは。", full=False))
        self.assertEqual(self.reports, [("yellow", "「」が無いので読みません")])

    def test_duplicate_is_not_spoken_again(self):
        w = self.make()
        self.assertTrue(w.speak_text("「こんにちは。」"))
        self.assertFalse(w.speak_text("「こんにちは。」"))
        self.assertEqual(self.sp.added, [["こんにちは。"]])
        self.assertEqual(self.log, ["stop", "add"])  # 重複では、いまの読み上げを止めない
        self.assertEqual(
            self.reports,
            [("green", "1文を読み上げます"), ("gray", "同じ内容なので読みません")],
        )

    def test_interrupt_stops_before_add(self):
        w = self.make(interrupt=True)
        w.speak_text("「こんにちは。」")
        self.assertEqual(self.log, ["stop", "add"])

    def test_no_interrupt_only_adds(self):
        w = self.make(interrupt=False)
        w.speak_text("「こんにちは。」")
        self.assertEqual(self.log, ["add"])

    def test_unreadable_text_does_not_interrupt(self):
        w = self.make(interrupt=True)
        w.speak_text("こんにちは。")
        self.assertEqual(self.log, [])

    def test_options_reach_extract_sentences(self):
        with mock.patch.object(app, "extract_sentences", return_value=["x。"]) as m:
            self.make(emoji=True, full_text=True).speak_text("t")
            m.assert_called_with("t", emoji=True, full=True)
            self.make(emoji=False, full_text=False).speak_text("t", full=True)
            m.assert_called_with("t", emoji=False, full=True)

    def test_text_never_appears_in_reports(self):
        w = self.make()
        w.speak_text("「秘密の本文です。」")
        w.speak_text("「秘密の本文です。」")
        w.speak_text("秘密の本文です。")
        self.assertTrue(self.reports)
        self.assertFalse(any("秘密" in m for _, m in self.reports))


if __name__ == "__main__":
    unittest.main()
# END_OF_TEST_ENTRY
