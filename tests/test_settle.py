import http.client
import json
import time
import unittest

import kagikoe.receiver as rmod
from kagikoe.receiver import TOKEN_HEADER, Receiver

TOKEN = "test-token-0123456789abcdef"
A, B = "\u3042", "\u3044"
S = "\u3002"
LQ = "\u300c"


class FakeWatcher:
    def __init__(self, full_text=False):
        self.calls = []
        self.full_text = full_text

    def speak_text(self, text, full=None, *, interrupt=None, dedupe=True, notify_unreadable=True):
        self.calls.append((text, full, interrupt, dedupe, notify_unreadable))
        return True


def post(port, body):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.request(
            "POST",
            "/speak",
            body=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json", TOKEN_HEADER: TOKEN},
        )
        resp = conn.getresponse()
        resp.read()
        return resp.status
    finally:
        conn.close()


def wait_until(cond, timeout=3.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.02)
    return cond()


class SettleTests(unittest.TestCase):
    def setUp(self):
        self._old_tick = rmod.SETTLE_TICK_SEC
        rmod.SETTLE_TICK_SEC = 0.02
        self.reports = []
        self.rc = None

    def tearDown(self):
        rmod.SETTLE_TICK_SEC = self._old_tick
        if self.rc is not None:
            self.rc.stop()

    def start(self, full_text):
        self.watcher = FakeWatcher(full_text=full_text)
        self.rc = Receiver(
            self.watcher,
            lambda: None,
            lambda c, m: self.reports.append((c, m)),
            TOKEN,
            0,
            (),
        )
        self.rc.start()
        self.rc._streams._settle_sec = 0.05

    def feed(self, rid, offset, text):
        return post(self.rc.port, {"reply_id": rid, "offset": offset, "text": text})

    def test_full_mode_flushes_last_sentence(self):
        self.start(True)
        self.assertEqual(self.feed("r1", 0, A + S + B), 204)
        self.assertTrue(wait_until(lambda: len(self.watcher.calls) >= 2))
        self.assertEqual(self.watcher.calls[0][0], A + S)
        self.assertEqual(self.watcher.calls[1], (B, True, False, False, False))

    def test_default_mode_never_reads_unclosed_tail(self):
        self.start(False)
        self.assertEqual(self.feed("r1", 0, LQ + A), 204)
        time.sleep(0.3)
        self.assertEqual(self.watcher.calls, [])

    def test_stop_ends_the_thread(self):
        self.start(True)
        th = self.rc._settle_thread
        self.assertTrue(th.is_alive())
        self.rc.stop()
        self.assertFalse(th.is_alive())
        self.assertIsNone(self.rc._settle_thread)

    def test_restart_keeps_settling(self):
        self.start(True)
        self.rc.stop()
        self.rc.start()
        self.assertEqual(self.feed("r2", 0, A + S + B), 204)
        self.assertTrue(wait_until(lambda: len(self.watcher.calls) >= 2))
        self.assertEqual(self.watcher.calls[1][0], B)

    def test_double_start_keeps_one_thread(self):
        self.start(True)
        first = self.rc._settle_thread
        self.rc.start()
        self.assertIs(self.rc._settle_thread, first)

    def test_exception_reports_kind_only(self):
        self.start(True)

        def boom():
            raise RuntimeError("secretword")

        self.rc._streams.tick = boom
        self.assertTrue(wait_until(lambda: len(self.reports) >= 1))
        color, message = self.reports[0]
        self.assertEqual(color, "red")
        self.assertIn("RuntimeError", message)
        self.assertNotIn("secretword", message)


if __name__ == "__main__":
    unittest.main()
# END_OF_TEST_SETTLE
