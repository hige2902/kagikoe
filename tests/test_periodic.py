import unittest

from kagikoe import gui
from kagikoe.periodic import Periodic


class PeriodicTests(unittest.TestCase):
    def make(self, interval=2.0):
        t = [0.0]
        return Periodic(interval, clock=lambda: t[0]), t

    def test_first_call_only_schedules(self):
        p, t = self.make()
        self.assertFalse(p.due())

    def test_due_after_interval(self):
        p, t = self.make()
        p.due()
        t[0] = 1.9
        self.assertFalse(p.due())
        t[0] = 2.0
        self.assertTrue(p.due())

    def test_next_interval_counts_from_now(self):
        p, t = self.make()
        p.due()
        t[0] = 2.0
        self.assertTrue(p.due())
        t[0] = 3.9
        self.assertFalse(p.due())
        t[0] = 4.0
        self.assertTrue(p.due())

    def test_long_pause_gives_one_due(self):
        p, t = self.make()
        p.due()
        t[0] = 100.0
        self.assertTrue(p.due())
        self.assertFalse(p.due())

    def test_zero_or_negative_is_disabled(self):
        for iv in (0, -1):
            p, t = self.make(iv)
            t[0] = 1000.0
            self.assertFalse(p.due())
            t[0] = 2000.0
            self.assertFalse(p.due())

    def test_reset(self):
        p, t = self.make()
        p.due()
        t[0] = 5.0
        p.reset()
        self.assertFalse(p.due())
        t[0] = 6.9
        self.assertFalse(p.due())
        t[0] = 7.0
        self.assertTrue(p.due())


class GuiWiringTests(unittest.TestCase):
    def test_constants(self):
        self.assertEqual(gui.TOPMOST_REASSERT_SEC, 2.0)
        self.assertIsNotNone(gui.HWND_TOPMOST)

    def test_raise_topmost_never_raises(self):
        self.assertIsNone(gui._raise_topmost(object()))


if __name__ == "__main__":
    unittest.main()
