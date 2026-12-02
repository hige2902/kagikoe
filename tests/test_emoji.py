import random
import re
import unicodedata
import unittest

from kagikoe.app import Watcher
from kagikoe.config import Settings, parse_args
from kagikoe.text import EMOJI, extract_sentences

HAND = "\U0001F92D"
BREATH = "\U0001F62E\u200d\U0001F4A8"  # 😮‍💨（結合文字でつないだ形）
SMILE = "\U0001F642"  # 一覧に無い絵文字

# ---- 変更前の処理の写し（既定オフが「今までと完全に同じ」ことを確かめる基準） ----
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


def old_extract(text):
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


PIECES = [
    "うん", "ほんと！？", "Ｂｅｖｅｌ", "**強調**", "`code`", "https://example.com",
    SMILE, "★", "♪", "\n", "。", "!", "?", "、", "…", "ー", "ABC123", "①", " ",
    "「", "」", "\u200d", "\ufe0f",
]


def samples(pieces, n=3000, seed=0):
    rnd = random.Random(seed)
    for _ in range(n):
        body = "".join(rnd.choice(pieces) for _ in range(rnd.randint(1, 8)))
        yield "前「" + body + "」後"


class EmojiOffTests(unittest.TestCase):
    def test_default_is_off(self):
        self.assertEqual(extract_sentences(f"「うん{HAND}。」"), ["うん。"])

    def test_off_matches_old_implementation(self):
        pieces = PIECES + list(EMOJI)
        for text in samples(pieces):
            self.assertEqual(extract_sentences(text), old_extract(text), ascii(text))
            self.assertEqual(
                extract_sentences(text, emoji=False), old_extract(text), ascii(text)
            )

    def test_all_45_dropped_when_off(self):
        for e in EMOJI:
            with self.subTest(e=ascii(e)):
                self.assertEqual(extract_sentences(f"「うん{e}。」"), ["うん。"])


class EmojiOnTests(unittest.TestCase):
    def test_list_has_45_unique(self):
        self.assertEqual(len(EMOJI), 45)
        self.assertEqual(len(set(EMOJI)), 45)

    def test_forms_survive_nfkc(self):
        for e in EMOJI:
            with self.subTest(e=ascii(e)):
                self.assertEqual(unicodedata.normalize("NFKC", e), e)

    def test_all_45_kept_when_on(self):
        for e in EMOJI:
            with self.subTest(e=ascii(e)):
                self.assertEqual(
                    extract_sentences(f"「うん{e}。」", emoji=True), [f"うん{e}。"]
                )

    def test_vs16_less_form_normalized(self):
        self.assertEqual(
            extract_sentences("「うん\u23f8。」", emoji=True), ["うん\u23f8\ufe0f。"]
        )
        self.assertEqual(
            extract_sentences("「うん\U0001F32C。」", emoji=True),
            ["うん\U0001F32C\ufe0f。"],
        )

    def test_longest_match_zwj(self):
        self.assertEqual(
            extract_sentences(f"「うん{BREATH}。」", emoji=True), [f"うん{BREATH}。"]
        )

    def test_unlisted_part_of_sequence_dropped(self):
        # 😮 は一覧にあるが、💨 は単独では一覧に無い（結合文字が無ければ 😮 だけ残る）
        self.assertEqual(
            extract_sentences("「うん\U0001F62E\U0001F4A8。」", emoji=True),
            ["うん\U0001F62E。"],
        )

    def test_other_symbols_still_dropped_when_on(self):
        self.assertEqual(
            extract_sentences(f"「うん{SMILE}★♪。」", emoji=True), ["うん。"]
        )

    def test_emoji_only_quote_unread(self):
        self.assertEqual(extract_sentences(f"「{HAND}{HAND}」", emoji=True), [])

    def test_emoji_after_period_is_lost(self):
        # 句点の後ろの絵文字は次の断片になり、読まれない（運用は「句点の前」）
        self.assertEqual(extract_sentences(f"「うん。{HAND}」", emoji=True), ["うん。"])

    def test_repeated_emoji_kept(self):
        self.assertEqual(
            extract_sentences(f"「うん{HAND * 3}。」", emoji=True), [f"うん{HAND * 3}。"]
        )

    def test_on_does_not_change_non_emoji_text(self):
        for text in samples(PIECES, seed=1):
            self.assertEqual(
                extract_sentences(text, emoji=True),
                extract_sentences(text, emoji=False),
                ascii(text),
            )


class ConfigTests(unittest.TestCase):
    def test_settings_default_off(self):
        self.assertFalse(Settings().emoji)

    def test_parse_args_default_off(self):
        self.assertFalse(parse_args([]).emoji)

    def test_parse_args_flag_on(self):
        self.assertTrue(parse_args(["--emoji"]).emoji)


class WatcherTests(unittest.TestCase):
    def test_default_off(self):
        w = Watcher(None, lambda color, msg: None)
        self.assertFalse(w.emoji)

    def test_settable(self):
        w = Watcher(None, lambda color, msg: None, emoji=True)
        self.assertTrue(w.emoji)
        w.emoji = False
        self.assertFalse(w.emoji)


if __name__ == "__main__":
    unittest.main()
# END_OF_TEST
