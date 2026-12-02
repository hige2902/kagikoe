import unittest

from kagikoe.app import Watcher

A = "\u3042"
S = "\u3002"
LQ = "\u300c"
RQ = "\u300d"


class FakeSpeaker:
    def __init__(self):
        self.added = []
        self.stops = 0

    def add(self, sentences):
        self.added.append(list(sentences))

    def stop(self):
        self.stops += 1

    def __getattr__(self, name):
        return lambda *a, **k: None


class NotifyUnreadableTests(unittest.TestCase):
    def make(self, interrupt=False):
        self.colors = []
        self.sp = FakeSpeaker()
        return Watcher(
            self.sp,
            lambda c, m: self.colors.append(c),
            emoji=False,
            full_text=False,
            interrupt=interrupt,
        )

    def test_default_notifies_in_default_mode(self):
        w = self.make()
        self.assertFalse(w.speak_text("x", full=False, dedupe=False))
        self.assertEqual(self.colors, ["yellow"])
        self.assertEqual(self.sp.added, [])

    def test_default_notifies_in_full_mode(self):
        w = self.make()
        self.assertFalse(w.speak_text("   ", full=True, dedupe=False))
        self.assertEqual(self.colors, ["yellow"])

    def test_silent_in_default_mode(self):
        w = self.make()
        r = w.speak_text("x", full=False, dedupe=False, notify_unreadable=False)
        self.assertFalse(r)
        self.assertEqual(self.colors, [])
        self.assertEqual(self.sp.added, [])

    def test_silent_in_full_mode(self):
        w = self.make()
        r = w.speak_text("   ", full=True, dedupe=False, notify_unreadable=False)
        self.assertFalse(r)
        self.assertEqual(self.colors, [])
        self.assertEqual(self.sp.added, [])

    def test_readable_still_speaks_with_flag_false(self):
        w = self.make()
        r = w.speak_text(LQ + A + S + RQ, full=False, dedupe=False, notify_unreadable=False)
        self.assertTrue(r)
        self.assertEqual(len(self.sp.added), 1)
        self.assertEqual(self.colors, ["green"])

    def test_interrupt_only_when_readable(self):
        w = self.make(interrupt=True)
        w.speak_text("x", full=False, dedupe=False, notify_unreadable=False)
        self.assertEqual(self.sp.stops, 0)
        w.speak_text(LQ + A + S + RQ, full=False, dedupe=False, notify_unreadable=False)
        self.assertEqual(self.sp.stops, 1)


if __name__ == "__main__":
    unittest.main()
# END_OF_TEST_NOTIFY
