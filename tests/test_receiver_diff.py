import http.client
import json
import unittest

from kagikoe.receiver import MAX_TEXT, TOKEN_HEADER, Receiver

TOKEN = "test-token-0123456789abcdef"
ORIGIN = "chrome-extension://abcdefghijklmnopabcdefghijklmnop"
A, B, C = "\u3042", "\u3044", "\u3046"
S = "\u3002"
LQ, RQ = "\u300c", "\u300d"


class FakeWatcher:
    def __init__(self, full_text=False, returns=None):
        self.calls = []
        self.full_text = full_text
        self._returns = list(returns or [])

    def speak_text(self, text, full=None, *, interrupt=None, dedupe=True, notify_unreadable=True):
        self.calls.append((text, full, interrupt, dedupe, notify_unreadable))
        return self._returns.pop(0) if self._returns else True


def request(port, path="/speak", body=None, headers=None):
    h = {"Content-Type": "application/json", TOKEN_HEADER: TOKEN}
    for k, v in (headers or {}).items():
        if v is None:
            h.pop(k, None)
        else:
            h[k] = v
    data = json.dumps(body).encode("utf-8") if body is not None else None
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.request("POST", path, body=data, headers=h)
        resp = conn.getresponse()
        resp.read()
        return resp.status
    finally:
        conn.close()


class Base(unittest.TestCase):
    def setUp(self):
        self.reports = []
        self.stops = []
        self.rc = None

    def start(self, **kw):
        self.watcher = FakeWatcher(**kw)
        self.rc = Receiver(
            self.watcher,
            lambda: self.stops.append(1),
            lambda c, m: self.reports.append((c, m)),
            TOKEN,
            0,
            (ORIGIN,),
        )
        self.rc.start()
        self.port = self.rc.port

    def tearDown(self):
        if self.rc is not None:
            self.rc.stop()

    def post(self, body, **kw):
        return request(self.port, body=body, **kw)

    def delta(self, rid, offset, text, **extra):
        body = {"reply_id": rid, "offset": offset, "text": text}
        body.update(extra)
        return self.post(body)


class LegacyTests(Base):
    def test_legacy_unchanged(self):
        self.start()
        self.assertEqual(self.post({"text": "x", "new_reply": True}), 204)
        self.assertEqual(self.watcher.calls, [("x", False, True, False, True)])


class DifferentialTests(Base):
    def test_default_mode_closed_segment(self):
        self.start()
        self.assertEqual(self.delta("r1", 0, LQ + A + RQ, new_reply=True), 204)
        self.assertEqual(self.watcher.calls, [(LQ + A + RQ, False, True, False, False)])

    def test_unclosed_tail_waits(self):
        self.start()
        self.assertEqual(self.delta("r1", 0, LQ + A), 204)
        self.assertEqual(self.watcher.calls, [])
        self.assertEqual(self.delta("r1", 2, RQ), 204)
        self.assertEqual(self.watcher.calls, [(LQ + A + RQ, False, False, False, False)])

    def test_full_mode_sentence(self):
        self.start(full_text=True)
        self.assertEqual(self.delta("r1", 0, A + S + B), 204)
        self.assertEqual(self.watcher.calls, [(A + S, True, False, False, False)])
        self.assertEqual(self.delta("r1", 3, C), 204)
        self.assertEqual(len(self.watcher.calls), 1)

    def test_pending_interrupt(self):
        self.start(returns=[False])
        self.delta("r1", 0, LQ + A + RQ, new_reply=True)
        self.delta("r1", 3, LQ + B + RQ)
        self.delta("r1", 6, LQ + C + RQ)
        self.assertEqual([c[2] for c in self.watcher.calls], [True, True, False])

    def test_reset_with_empty_text(self):
        self.start(full_text=True)
        self.delta("r1", 0, A + S + B)
        self.assertEqual(self.delta("r1", 0, "", reset=True), 204)
        self.assertEqual(len(self.watcher.calls), 2)
        self.delta("r1", 0, C + S + A)
        self.assertEqual(self.watcher.calls[2][0], C + S)

    def test_reset_with_text(self):
        self.start(full_text=True)
        self.delta("r1", 0, A + S + B)
        self.assertEqual(self.delta("r1", 0, C + S + A, reset=True), 204)
        self.assertEqual([c[0] for c in self.watcher.calls], [A + S, B, C + S])

    def test_stop_clears_state(self):
        self.start(full_text=True)
        self.delta("r1", 0, A + S + B)
        self.assertEqual(len(self.watcher.calls), 1)
        self.assertEqual(request(self.port, path="/stop"), 204)
        self.assertEqual(self.stops, [1])
        self.delta("r1", 0, A + S + B)
        self.assertEqual(len(self.watcher.calls), 2)

    def test_mode_is_fixed_per_reply(self):
        self.start(full_text=False)
        self.delta("r1", 0, LQ + A + RQ)
        self.watcher.full_text = True
        self.delta("r1", 3, LQ + B + RQ)
        self.assertEqual(self.watcher.calls[1][1], False)
        self.delta("r2", 0, A + S + B)
        self.assertEqual(self.watcher.calls[2], (A + S, True, False, False, False))


class RejectionTests(Base):
    def check_all(self, bodies):
        self.start()
        for body in bodies:
            self.assertEqual(self.post(body), 400, msg=repr(body)[:80])
        self.assertEqual(self.watcher.calls, [])

    def test_bad_bodies_1(self):
        self.check_all(
            [
                {"reply_id": "r1", "text": "x"},
                {"offset": 0, "text": "x"},
                {"reply_id": "r1", "offset": -1, "text": "x"},
                {"reply_id": "r1", "offset": True, "text": "x"},
                {"reply_id": "r1", "offset": 1.5, "text": "x"},
                {"reply_id": "r1", "offset": 10000001, "text": "x"},
                {"reply_id": "", "offset": 0, "text": "x"},
                {"reply_id": "r" * 129, "offset": 0, "text": "x"},
            ]
        )

    def test_bad_bodies_2(self):
        self.check_all(
            [
                {"reply_id": 5, "offset": 0, "text": "x"},
                {"reply_id": "r1", "offset": 0, "text": ""},
                {"reply_id": "r1", "offset": 0, "text": "x" * (MAX_TEXT + 1)},
                {"reply_id": "r1", "offset": 0, "text": "x", "new_reply": "x"},
                {"reply_id": "r1", "offset": 0, "text": "x", "reset": 1},
                {"reply_id": "r1", "offset": 0, "text": 5},
                {"text": "x", "reset": True},
            ]
        )

    def test_auth_still_applies(self):
        self.start()
        body = {"reply_id": "r1", "offset": 0, "text": LQ + A + RQ}
        self.assertEqual(self.post(body, headers={TOKEN_HEADER: None}), 403)
        self.assertEqual(self.post(body, headers={"Origin": "chrome-extension://zzz"}), 403)
        self.assertEqual(self.watcher.calls, [])

    def test_reports_do_not_contain_text_or_id(self):
        self.start()
        self.assertEqual(self.post({"reply_id": "ridsecret", "offset": -1, "text": "secretword"}), 400)
        self.assertTrue(self.reports)
        for _color, message in self.reports:
            self.assertNotIn("secretword", message)
            self.assertNotIn("ridsecret", message)


if __name__ == "__main__":
    unittest.main()
# END_OF_TEST_RECEIVER_DIFF
