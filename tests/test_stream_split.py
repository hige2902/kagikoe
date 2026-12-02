import unittest

from kagikoe.stream_split import LQ, RQ, ReplySplitter

A, B, C = "\u3042", "\u3044", "\u3046"
S = "\u3002"


class DefaultModeTests(unittest.TestCase):
    def make(self, **kw):
        return ReplySplitter(full=False, **kw)

    def test_closed_segments(self):
        s = self.make()
        out = s.feed(0, "x" + LQ + A + B + RQ + "y" + LQ + C + RQ)
        self.assertEqual(out, [LQ + A + B + RQ, LQ + C + RQ])

    def test_unclosed_is_held(self):
        s = self.make()
        self.assertEqual(s.feed(0, LQ + A), [])
        self.assertEqual(s.pos, 2)
        self.assertEqual(s.feed(2, B + RQ), [LQ + A + B + RQ])

    def test_no_brackets_gives_nothing(self):
        s = self.make()
        self.assertEqual(s.feed(0, A + S + B), [])
        self.assertEqual(s.feed(3, C + S), [])
        self.assertEqual(s.flush(), [])

    def test_duplicate_is_ignored(self):
        s = self.make()
        t = LQ + A + B + RQ
        self.assertEqual(s.feed(0, t), [t])
        self.assertEqual(s.feed(0, t), [])

    def test_partial_overlap(self):
        s = self.make()
        t = LQ + A + B + RQ
        self.assertEqual(s.feed(0, t[:3]), [])
        self.assertEqual(s.feed(1, t[1:]), [t])

    def test_gap_drops_tail(self):
        s = self.make()
        self.assertEqual(s.feed(0, LQ + A), [])
        out = s.feed(10, RQ + "x" + LQ + B + RQ)
        self.assertEqual(out, [LQ + B + RQ])

    def test_flush_discards_tail(self):
        s = self.make()
        s.feed(0, LQ + A)
        self.assertEqual(s.flush(), [])
        self.assertEqual(s.feed(2, B + RQ), [])

    def test_tail_cap(self):
        s = self.make(max_tail=10)
        self.assertEqual(s.feed(0, LQ + A * 25), [])
        self.assertEqual(s.feed(26, LQ + "x" + RQ), [LQ + "x" + RQ])


class FullModeTests(unittest.TestCase):
    def make(self, **kw):
        return ReplySplitter(full=True, **kw)

    def test_basic_and_flush(self):
        s = self.make()
        self.assertEqual(s.feed(0, A + S + B), [A + S])
        self.assertEqual(s.pos, 3)
        self.assertEqual(s.flush(), [B])

    def test_ender_is_held_until_next_char(self):
        s = self.make()
        self.assertEqual(s.feed(0, A + S), [])
        self.assertEqual(s.feed(2, B), [A + S])
        self.assertEqual(s.flush(), [B])

    def test_closers_attach_to_sentence(self):
        s = self.make()
        self.assertEqual(s.feed(0, A + S + RQ), [])
        self.assertEqual(s.feed(3, B), [A + S + RQ])

    def test_fullwidth_and_ascii_enders(self):
        s = self.make()
        text = A + "\uff01" + B + "\uff1f" + C + "!" + A + "?" + B
        out = s.feed(0, text)
        self.assertEqual(out, [A + "\uff01", B + "\uff1f", C + "!", A + "?"])
        self.assertEqual(s.flush(), [B])

    def test_newline_splits(self):
        s = self.make()
        self.assertEqual(s.feed(0, A + "\n" + B + S + "\n" + C), [A, B + S])
        self.assertEqual(s.flush(), [C])

    def test_brackets_are_ordinary_characters(self):
        s = self.make()
        out = s.feed(0, LQ + A + S + B + S + RQ + C + S)
        self.assertEqual(out, [LQ + A + S, B + S + RQ])
        self.assertEqual(s.flush(), [C + S])

    def test_no_ender_waits_for_flush(self):
        s = self.make()
        self.assertEqual(s.feed(0, A + LQ + B + RQ), [])
        self.assertEqual(s.flush(), [A + LQ + B + RQ])

    def test_blank_and_symbols_only(self):
        s = self.make()
        self.assertEqual(s.feed(0, "\n\n  "), [])
        self.assertEqual(s.flush(), [])
        s2 = self.make()
        self.assertEqual(s2.feed(0, S + S), [])
        self.assertEqual(s2.flush(), [])

    def test_tail_cap(self):
        s = self.make(max_tail=10)
        self.assertEqual(s.feed(0, A * 25), [A * 25])
        self.assertEqual(s.pos, 25)
        self.assertEqual(s.feed(25, B + S + C), [B + S])
        self.assertEqual(s.flush(), [C])


class CommonTests(unittest.TestCase):
    SAMPLES = [
        "x" + LQ + A + B + RQ + "y" + LQ + C + RQ,
        A + S + B + "\uff01" + C + "\n" + A + "?" + B + S + RQ + C,
        LQ + A + S + B + S + RQ + C + S + "\n\n" + A,
        A + LQ + B + RQ + C,
        S + S + A,
    ]

    def test_chunking_does_not_change_result(self):
        for full in (False, True):
            for text in self.SAMPLES:
                whole = ReplySplitter(full)
                a = whole.feed(0, text) + whole.flush()
                chunked = ReplySplitter(full)
                b = []
                for i, ch in enumerate(text):
                    b += chunked.feed(i, ch)
                b += chunked.flush()
                self.assertEqual(a, b)

    def test_pos_counts_characters(self):
        s = ReplySplitter(True)
        s.feed(0, A + S)
        s.feed(2, B)
        self.assertEqual(s.pos, 3)

    def test_reset(self):
        s = ReplySplitter(True)
        s.feed(0, A)
        s.reset()
        self.assertEqual(s.pos, 0)
        self.assertEqual(s.feed(0, B + S + C), [B + S])

    def test_bad_arguments(self):
        s = ReplySplitter(True)
        with self.assertRaises(ValueError):
            s.feed(-1, A)
        with self.assertRaises(ValueError):
            s.feed(0, None)

    def test_empty_delta(self):
        s = ReplySplitter(False)
        self.assertEqual(s.feed(0, ""), [])
        self.assertEqual(s.pos, 0)


if __name__ == "__main__":
    unittest.main()
# END_OF_TEST_STREAM_SPLIT
