import unittest

from kagikoe.notice_hold import NoticeGate


def is_state(color, message):
    return color == "green" or message == "idle"


def make(hold=3.0):
    t = [0.0]
    return NoticeGate(hold, is_state, clock=lambda: t[0]), t


EVENT_A = ("gray", "dup-a")
EVENT_B = ("gray", "dup-b")
STATE_1 = ("green", "speaking")
STATE_2 = ("gray", "idle")
RED = ("red", "error")


class DisabledTests(unittest.TestCase):
    def test_passes_everything(self):
        g, t = make(0)
        self.assertFalse(g.enabled)
        for item in (EVENT_A, STATE_1, RED, STATE_2):
            self.assertEqual(g.push(*item), item)
        self.assertIsNone(g.tick())

    def test_negative_is_disabled(self):
        g, t = make(-1)
        self.assertFalse(g.enabled)
        self.assertEqual(g.push(*EVENT_A), EVENT_A)
        self.assertEqual(g.push(*STATE_1), STATE_1)

    def test_enabled_flag(self):
        g, t = make(3.0)
        self.assertTrue(g.enabled)


class HoldTests(unittest.TestCase):
    def test_state_waits_then_latest_is_shown(self):
        g, t = make()
        self.assertEqual(g.push(*EVENT_A), EVENT_A)
        t[0] = 1.0
        self.assertIsNone(g.push(*STATE_1))
        self.assertIsNone(g.push(*STATE_2))
        t[0] = 2.9
        self.assertIsNone(g.tick())
        t[0] = 3.0
        self.assertEqual(g.tick(), STATE_2)
        self.assertIsNone(g.tick())

    def test_new_event_restarts_the_hold(self):
        g, t = make()
        g.push(*EVENT_A)
        t[0] = 1.0
        self.assertEqual(g.push(*EVENT_B), EVENT_B)
        t[0] = 2.0
        self.assertIsNone(g.push(*STATE_1))
        t[0] = 3.5
        self.assertIsNone(g.tick())
        t[0] = 4.0
        self.assertEqual(g.tick(), STATE_1)

    def test_pending_survives_a_new_event(self):
        g, t = make()
        g.push(*EVENT_A)
        t[0] = 1.0
        self.assertIsNone(g.push(*STATE_1))
        t[0] = 2.0
        self.assertEqual(g.push(*EVENT_B), EVENT_B)
        t[0] = 4.0
        self.assertIsNone(g.tick())
        t[0] = 5.0
        self.assertEqual(g.tick(), STATE_1)

    def test_red_is_immediate_and_drops_the_waiting_state(self):
        g, t = make()
        g.push(*EVENT_A)
        t[0] = 1.0
        self.assertIsNone(g.push(*STATE_1))
        t[0] = 2.0
        self.assertEqual(g.push(*RED), RED)
        t[0] = 10.0
        self.assertIsNone(g.tick())
        t[0] = 2.1
        self.assertEqual(g.push(*STATE_2), STATE_2)

    def test_state_after_the_hold_is_immediate(self):
        g, t = make()
        g.push(*EVENT_A)
        t[0] = 3.5
        self.assertEqual(g.push(*STATE_1), STATE_1)
        self.assertIsNone(g.tick())

    def test_hold_boundary(self):
        g, t = make()
        g.push(*EVENT_A)
        t[0] = 3.0
        self.assertEqual(g.push(*STATE_1), STATE_1)

    def test_tick_without_pending(self):
        g, t = make()
        self.assertIsNone(g.tick())
        g.push(*EVENT_A)
        t[0] = 5.0
        self.assertIsNone(g.tick())

    def test_pending_is_cleared_after_tick(self):
        g, t = make()
        g.push(*EVENT_A)
        t[0] = 1.0
        g.push(*STATE_1)
        t[0] = 3.0
        self.assertEqual(g.tick(), STATE_1)
        self.assertIsNone(g._pending)


if __name__ == "__main__":
    unittest.main()
# END_OF_TEST_NOTICE_HOLD
