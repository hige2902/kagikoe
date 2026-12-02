import unittest

from kagikoe.reply_stream import ReplyStreams
from kagikoe.stream_split import LQ, RQ

A, B = "\u3042", "\u3044"


def make():
    calls = []

    def speak(text, full, interrupt):
        calls.append((text, full, interrupt))
        return True

    return ReplyStreams(speak, lambda: False, clock=lambda: 0.0), calls


class SecondTabTests(unittest.TestCase):
    def test_repeated_new_reply_does_not_rearm_interrupt(self):
        rs, calls = make()
        rs.feed("r1", 0, LQ + A + RQ, new_reply=True)
        rs.feed("r1", 0, LQ + A + RQ, new_reply=True)  # a second tab, same reply
        rs.feed("r1", 3, LQ + B + RQ)
        self.assertEqual([c[2] for c in calls], [True, False])

    def test_a_different_reply_still_interrupts(self):
        rs, calls = make()
        rs.feed("r1", 0, LQ + A + RQ, new_reply=True)
        rs.feed("r2", 0, LQ + B + RQ, new_reply=True)
        self.assertEqual([c[2] for c in calls], [True, True])

    def test_reset_with_new_reply_still_works(self):
        rs, calls = make()
        rs.feed("r1", 0, LQ + A + RQ, new_reply=True)
        rs.feed("r1", 0, LQ + B + RQ, new_reply=True, reset=True)
        self.assertEqual([c[2] for c in calls], [True, True])


if __name__ == "__main__":
    unittest.main()
# END_OF_TEST_FRESH
