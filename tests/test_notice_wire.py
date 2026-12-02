import contextlib
import io
import unittest

from kagikoe import gui, speaker
from kagikoe.config import parse_args

IDLE = "\u5f85\u6a5f\u4e2d"


def parse(argv):
    with contextlib.redirect_stderr(io.StringIO()):
        return parse_args(argv)


class ConfigTests(unittest.TestCase):
    def test_default_is_off(self):
        self.assertEqual(parse([]).notice_hold, 0.0)

    def test_value(self):
        self.assertEqual(parse(["--notice-hold", "3"]).notice_hold, 3.0)
        self.assertEqual(parse(["--notice-hold", "0.5"]).notice_hold, 0.5)

    def test_out_of_range(self):
        for v in ("-1", "61", "nan"):
            with self.assertRaises(SystemExit):
                parse(["--notice-hold", v])


class StateNoticeTests(unittest.TestCase):
    def test_green_is_state(self):
        self.assertTrue(gui._is_state_notice("green", "x"))

    def test_idle_is_state(self):
        self.assertTrue(gui._is_state_notice("gray", IDLE))

    def test_wait_messages_are_states(self):
        for color, message in speaker._WAIT_MESSAGES.values():
            self.assertTrue(gui._is_state_notice(color, message))

    def test_events_are_not_states(self):
        self.assertFalse(gui._is_state_notice("gray", "dup"))
        self.assertFalse(gui._is_state_notice("yellow", "no-text"))

    def test_idle_text_exists_in_speaker_source(self):
        with open(speaker.__file__, encoding="utf-8-sig") as f:
            self.assertIn(IDLE, f.read())


if __name__ == "__main__":
    unittest.main()
# END_OF_TEST_NOTICE_WIRE
