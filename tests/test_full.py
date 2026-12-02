import random
import re
import unicodedata
import unittest
from types import SimpleNamespace
from unittest import mock

from kagikoe import app
from kagikoe.app import Watcher
from kagikoe.clipboard import Kind
from kagikoe.config import parse_args
from kagikoe.text import extract_sentences

EMO = "\U0001F606"  # 許可リストにある絵文字

# ---- 変更前の処理の写し（既定が「今までと完全に同じ」ことを確かめる基準） ----
_OLD_QUOTE = re.compile(r"「([^「」]*)」")
_OLD_URL = re.compile(r"https?://\S+")
_OLD_SPLIT = re.compile(r"(?<=[。!?])(?![。!?])")
_OLD_DROP = set("*#\\/@&\"'`")
_OLD_KEEP = {"Pd", "Po", "Mc"}


def _old_clean_line(line):
    kept = []
    for ch in line:
        if ch.isspace():
            kept.append(" ")
            continue
        if ch in _OLD_DROP:
            continue
        cat = unicodedata.category(ch)
        if cat[0] in "LN" or cat in _OLD_KEEP:
            kept.append(ch)
    return " ".join("".join(kept).split())


def _old_extract(text):
    result = []
    for body in _OLD_QUOTE.findall(text):
        body = unicodedata.normalize("NFKC", body)
        body = _OLD_URL.sub(" ", body)
        for line in body.splitlines():
            line = _old_clean_line(line)
            for piece in _OLD_SPLIT.split(line):
                piece = piece.strip()
                if any(ch.isalnum() for ch in piece):
                    result.append(piece)
    return result


_ALPHABET = list("「」「」。!?!?、あいうABC123 \n\t*#-~") + [
    "http://x.y/z",
    "\U0001F606",
    "\u3000",
    "\uff01",
    "\uff1f",
    "\uff5e",
    "\u301c",
]


class TestDefaultUnchanged(unittest.TestCase):
    def test_random_default_matches_old(self):
        rng = random.Random(20261111)
        for _ in range(3000):
            s = "".join(rng.choice(_ALPHABET) for _ in range(rng.randint(0, 40)))
            self.assertEqual(extract_sentences(s), _old_extract(s), repr(s))
            self.assertEqual(extract_sentences(s, False, False), _old_extract(s), repr(s))


class TestFull(unittest.TestCase):
    def test_plain_text(self):
        self.assertEqual(
            extract_sentences("今日は晴れ。明日は雨。", full=True),
            ["今日は晴れ。", "明日は雨。"],
        )
        self.assertEqual(extract_sentences("今日は晴れ。明日は雨。"), [])

    def test_quotes_fall_away(self):
        out = extract_sentences("彼は言った。「行くよ。」そして去った。", full=True)
        self.assertEqual(out, ["彼は言った。", "行くよ。", "そして去った。"])

    def test_markdown_marks_dropped(self):
        out = extract_sentences("## 見出し\n**強調**です。\n- 項目", full=True)
        self.assertEqual(len(out), 3)
        self.assertEqual(out, ["見出し", "強調です。", "- 項目"])  # 先頭の「-」が残るのは、現状の仕様

    def test_url_dropped(self):
        out = extract_sentences("見て https://example.com/a です。", full=True)
        self.assertEqual(out, ["見て です。"])

    def test_symbols_only(self):
        self.assertEqual(extract_sentences("***\n###", full=True), [])

    def test_emoji_combos(self):
        text = EMO + "いいね。"
        self.assertEqual(extract_sentences(text, emoji=True, full=True), [EMO + "いいね。"])
        self.assertEqual(extract_sentences(text, emoji=False, full=True), ["いいね。"])
        q = "「" + text + "」"
        self.assertEqual(extract_sentences(q, emoji=True), [EMO + "いいね。"])
        self.assertEqual(extract_sentences(q, emoji=False), ["いいね。"])


class TestArgs(unittest.TestCase):
    def test_defaults(self):
        s = parse_args([])
        self.assertFalse(s.full_text)
        self.assertTrue(s.interrupt)

    def test_flags(self):
        s = parse_args(["--full-text", "--no-interrupt"])
        self.assertTrue(s.full_text)
        self.assertFalse(s.interrupt)


class _FakeSpeaker:
    def __init__(self):
        self.calls = []

    def add(self, sentences):
        self.calls.append(("add", list(sentences)))

    def stop(self):
        self.calls.append(("stop",))


def _handle(watcher, text, kind="text"):
    clip = SimpleNamespace(kind=kind, text=text)
    with mock.patch.object(app.clipboard, "read_clipboard", return_value=clip):
        watcher._handle()


class TestWatcher(unittest.TestCase):
    def setUp(self):
        self.sp = _FakeSpeaker()
        self.reports = []

    def make(self, **kw):
        return Watcher(self.sp, lambda c, m: self.reports.append((c, m)), **kw)

    def test_default_interrupts_then_adds(self):
        _handle(self.make(), "「こんにちは。」")
        self.assertEqual(self.sp.calls, [("stop",), ("add", ["こんにちは。"])])

    def test_no_interrupt_only_adds(self):
        _handle(self.make(interrupt=False), "「こんにちは。」")
        self.assertEqual(self.sp.calls, [("add", ["こんにちは。"])])

    def test_default_ignores_text_without_quotes(self):
        _handle(self.make(), "こんにちは。")
        self.assertEqual(self.sp.calls, [])
        self.assertEqual(self.reports[-1][0], "yellow")

    def test_full_reads_plain_text(self):
        _handle(self.make(full_text=True), "こんにちは。")
        self.assertEqual(self.sp.calls, [("stop",), ("add", ["こんにちは。"])])
        self.assertTrue(self.reports[-1][1].startswith("全文："))

    def test_full_symbols_only_does_not_interrupt(self):
        _handle(self.make(full_text=True), "***")
        self.assertEqual(self.sp.calls, [])
        self.assertEqual(self.reports[-1][0], "yellow")

    def test_duplicate_does_not_interrupt(self):
        w = self.make()
        _handle(w, "「こんにちは。」")
        _handle(w, "「こんにちは。」")
        self.assertEqual(self.sp.calls, [("stop",), ("add", ["こんにちは。"])])
        self.assertEqual(self.reports[-1][0], "gray")

    def test_consecutive_interrupts(self):
        w = self.make()
        _handle(w, "「一つ目です。」")
        _handle(w, "「二つ目です。」")
        self.assertEqual(
            self.sp.calls,
            [("stop",), ("add", ["一つ目です。"]), ("stop",), ("add", ["二つ目です。"])],
        )

    def test_duplicate_after_window_is_read_again(self):
        clock = [0.0]
        w = self.make()
        with mock.patch.object(app.time, "monotonic", side_effect=lambda: clock[0]):
            _handle(w, "「こんにちは。」")
            clock[0] = 5.0
            _handle(w, "「こんにちは。」")
            clock[0] = 11.0
            _handle(w, "「こんにちは。」")
        self.assertEqual(
            self.sp.calls,
            [("stop",), ("add", ["こんにちは。"]), ("stop",), ("add", ["こんにちは。"])],
        )

    def test_non_text_returns_quietly(self):
        w = self.make()
        _handle(w, "", kind=Kind.NO_TEXT)
        self.assertEqual(self.sp.calls, [])
        self.assertEqual(self.reports, [])

    def test_marked_copy_is_not_read(self):
        w = self.make()
        _handle(w, "「こんにちは。」", kind=Kind.MARKED)
        self.assertEqual(self.sp.calls, [])
        self.assertEqual(self.reports[-1][0], "gray")

    def test_busy_clipboard_reports_yellow(self):
        w = self.make()
        with mock.patch.object(app.time, "sleep"):
            _handle(w, "「こんにちは。」", kind=Kind.BUSY)
        self.assertEqual(self.sp.calls, [])
        self.assertEqual(self.reports[-1][0], "yellow")


if __name__ == "__main__":
    unittest.main()
# END_OF_TEST
