import unittest

from kagikoe.reply_stream import ReplyStreams
from kagikoe.stream_split import LQ, RQ

A, B, C = "\u3042", "\u3044", "\u3046"
S = "\u3002"


def make(full=True, returns=None, **kw):
    calls = []
    t = [0.0]
    mode = [full]
    rets = list(returns or [])

    def speak(text, f, interrupt):
        calls.append((text, f, interrupt))
        return rets.pop(0) if rets else True

    rs = ReplyStreams(speak, lambda: mode[0], clock=lambda: t[0], **kw)
    return rs, calls, t, mode


class InterruptTests(unittest.TestCase):
    def test_default_mode_closed_segment(self):
        rs, calls, t, mode = make(full=False)
        rs.feed("r1", 0, LQ + A + RQ, new_reply=True)
        self.assertEqual(calls, [(LQ + A + RQ, False, True)])

    def test_pending_kept_until_speaking_starts(self):
        rs, calls, t, mode = make(full=False, returns=[False, True])
        rs.feed("r1", 0, LQ + A + RQ, new_reply=True)
        rs.feed("r1", 3, LQ + B + RQ)
        rs.feed("r1", 6, LQ + C + RQ)
        self.assertEqual([c[2] for c in calls], [True, True, False])

    def test_no_interrupt_without_new_reply(self):
        rs, calls, t, mode = make(full=False)
        rs.feed("r1", 0, LQ + A + RQ)
        self.assertEqual(calls, [(LQ + A + RQ, False, False)])

    def test_new_reply_clears_pending_of_others(self):
        rs, calls, t, mode = make(full=True, returns=[False])
        rs.feed("r1", 0, A + S + B, new_reply=True)
        self.assertEqual(calls[0], (A + S, True, True))
        rs.feed("r2", 0, "x", new_reply=True)
        rs.feed("r1", 3, C + S + A)
        self.assertEqual(calls[1], (C + S, True, False))


class ModeTests(unittest.TestCase):
    def test_mode_is_fixed_at_first_delta(self):
        rs, calls, t, mode = make(full=False)
        rs.feed("r1", 0, LQ + A)
        mode[0] = True
        rs.feed("r1", 2, RQ)
        self.assertEqual(calls, [(LQ + A + RQ, False, False)])
        rs.feed("r2", 0, A + S + B)
        self.assertEqual(calls[1], (A + S, True, False))

    def test_mode_is_read_once_per_reply(self):
        n = [0]

        def mode():
            n[0] += 1
            return True

        rs = ReplyStreams(lambda text, f, i: True, mode, clock=lambda: 0.0)
        rs.feed("r1", 0, A)
        rs.feed("r1", 1, B)
        self.assertEqual(n[0], 1)
        rs.feed("r2", 0, A)
        self.assertEqual(n[0], 2)


class FeedTests(unittest.TestCase):
    def test_segments_are_joined_into_one_call(self):
        rs, calls, t, mode = make(full=True)
        rs.feed("r1", 0, A + S + B + S + C)
        self.assertEqual(calls, [(A + S + "\n" + B + S, True, False)])

    def test_duplicate_delta_is_ignored(self):
        rs, calls, t, mode = make(full=True)
        rs.feed("r1", 0, A + S + B)
        rs.feed("r1", 0, A + S + B)
        self.assertEqual(len(calls), 1)

    def test_empty_text_without_reset_creates_nothing(self):
        rs, calls, t, mode = make()
        rs.feed("r9", 0, "")
        self.assertEqual(rs.count, 0)
        self.assertEqual(calls, [])

    def test_bad_arguments(self):
        rs, calls, t, mode = make()
        with self.assertRaises(ValueError):
            rs.feed("", 0, "x")
        with self.assertRaises(ValueError):
            rs.feed("r1", 0, None)
        with self.assertRaises(ValueError):
            rs.feed("r1", -1, "x")


class ResetTests(unittest.TestCase):
    def test_reset_starts_over(self):
        rs, calls, t, mode = make(full=True)
        rs.feed("r1", 0, A + S + B)
        rs.feed("r1", 0, C + S + A, reset=True)
        self.assertEqual([c[0] for c in calls], [A + S, B, C + S])

    def test_reset_keeps_pending_interrupt(self):
        rs, calls, t, mode = make(full=True, returns=[False])
        rs.feed("r1", 0, A + S + B, new_reply=True)
        rs.feed("r1", 0, C + S + A, reset=True)
        self.assertEqual(calls[1], (B, True, True))
        self.assertEqual(calls[2], (C + S, True, False))

    def test_reset_with_empty_text_is_allowed(self):
        rs, calls, t, mode = make(full=True)
        rs.feed("r1", 0, A + S + B)
        rs.feed("r1", 0, "", reset=True)
        self.assertEqual(rs.count, 1)
        rs.feed("r1", 0, C + S + A)
        self.assertEqual([c[0] for c in calls], [A + S, B, C + S])


class SettleTests(unittest.TestCase):
    def test_tick_flushes_after_settle(self):
        rs, calls, t, mode = make(full=True)
        rs.feed("r1", 0, A + S + B)
        t[0] = 1.0
        self.assertEqual(rs.tick(), 0)
        self.assertEqual(len(calls), 1)
        t[0] = 1.5
        self.assertEqual(rs.tick(), 1)
        self.assertEqual(calls[1], (B, True, False))
        self.assertEqual(rs.tick(), 0)

    def test_tick_does_nothing_in_default_mode(self):
        rs, calls, t, mode = make(full=False)
        rs.feed("r1", 0, LQ + A)
        t[0] = 10.0
        self.assertEqual(rs.tick(), 0)
        self.assertEqual(calls, [])

    def test_new_delta_restarts_the_wait(self):
        rs, calls, t, mode = make(full=True)
        rs.feed("r1", 0, A + S + B)
        t[0] = 1.0
        rs.feed("r1", 3, C)
        t[0] = 2.0
        self.assertEqual(rs.tick(), 0)
        t[0] = 2.6
        self.assertEqual(rs.tick(), 1)
        self.assertEqual(calls[1], (B + C, True, False))

    def test_new_reply_drops_other_tail_unread(self):
        rs, calls, t, mode = make(full=True)
        rs.feed("r1", 0, A + S + B)
        rs.feed("r2", 0, C + S + A, new_reply=True)
        t[0] = 10.0
        self.assertEqual(rs.tick(), 1)
        texts = [c[0] for c in calls]
        self.assertEqual(texts, [A + S, C + S, A])
        self.assertNotIn(B, "".join(texts))


class LifetimeTests(unittest.TestCase):
    def test_idle_streams_expire(self):
        rs, calls, t, mode = make(full=True)
        rs.feed("r1", 0, A + S + B)
        t[0] = 301.0
        self.assertEqual(rs.tick(), 0)
        self.assertEqual(rs.count, 0)

    def test_max_streams(self):
        rs, calls, t, mode = make(full=True, max_streams=2)
        for rid in ("r1", "r2", "r3"):
            rs.feed(rid, 0, A)
        self.assertEqual(rs.count, 2)

    def test_clear(self):
        rs, calls, t, mode = make(full=True)
        rs.feed("r1", 0, A)
        rs.clear()
        self.assertEqual(rs.count, 0)


if __name__ == "__main__":
    unittest.main()
# END_OF_TEST_REPLY_STREAM
