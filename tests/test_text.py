import unittest

from kagikoe.text import extract_sentences

SMILE = "\U0001F642"


class ExtractTests(unittest.TestCase):
    def test_no_quote(self):
        self.assertEqual(extract_sentences("表と手順です。Gキーを押す。"), [])

    def test_only_quoted_part(self):
        text = "| キー | 動作 |\n|---|---|\n| G | 移動 |\n\n「Gキーで移動できます。ためしてみてね。」"
        self.assertEqual(
            extract_sentences(text),
            ["Gキーで移動できます。", "ためしてみてね。"],
        )

    def test_emoji_removed(self):
        self.assertEqual(extract_sentences(f"「やったね{SMILE}！」"), ["やったね!"])

    def test_markdown_removed(self):
        self.assertEqual(
            extract_sentences("「**ここ**を`押して`ください。」"),
            ["ここを押してください。"],
        )

    def test_url_removed(self):
        self.assertEqual(
            extract_sentences("「https://example.com を見てね。」"),
            ["を見てね。"],
        )

    def test_only_symbols(self):
        self.assertEqual(extract_sentences(f"「{SMILE}{SMILE}」"), [])

    def test_empty_quote(self):
        self.assertEqual(extract_sentences("「」"), [])

    def test_double_brackets_ignored(self):
        self.assertEqual(extract_sentences("『Bevel』を押します。"), [])

    def test_multiple_pairs(self):
        self.assertEqual(
            extract_sentences("「一つ目。」と「二つ目。」"),
            ["一つ目。", "二つ目。"],
        )

    def test_newline_splits(self):
        self.assertEqual(
            extract_sentences("「一行目\n二行目です。」"),
            ["一行目", "二行目です。"],
        )

    def test_question_exclaim_kept_together(self):
        self.assertEqual(extract_sentences("「ほんと！？」"), ["ほんと!?"])

    def test_fullwidth_alnum_normalized(self):
        self.assertEqual(
            extract_sentences("「Ｂｅｖｅｌを使うよ。」"),
            ["Bevelを使うよ。"],
        )


if __name__ == "__main__":
    unittest.main()
