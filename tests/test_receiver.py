"""5-3a：受け口（receiver.py）と、起動引数（config.py）のテスト。

127.0.0.1 の空きポート（ポート 0）で、実際に受け口を動かす。Irodori のサーバーもクリップボードも使わない。
"""

import contextlib
import http.client
import io
import json
import socket
import unittest

from kagikoe.config import Settings, parse_args
from kagikoe.receiver import MAX_BODY, MAX_TEXT, RATE_PER_SEC, TOKEN_HEADER, Receiver

TOKEN = "test-token-0123456789abcdef"
ORIGIN = "chrome-extension://abcdefghijklmnopabcdefghijklmnop"


class FakeWatcher:
    """speak_text の呼ばれ方だけを記録する。"""

    def __init__(self):
        self.calls = []

    def speak_text(self, text, full=None, *, interrupt=None, dedupe=True):
        self.calls.append((text, full, interrupt, dedupe))
        return True


def request(port, method="POST", path="/speak", body=None, raw=None, headers=None):
    """受け口へ要求を送り、状態の番号を返す。headers の値が None なら、その項目を外す。"""
    h = {"Content-Type": "application/json", TOKEN_HEADER: TOKEN}
    for k, v in (headers or {}).items():
        if v is None:
            h.pop(k, None)
        else:
            h[k] = v
    if raw is not None:
        data = raw
    elif body is not None:
        data = json.dumps(body).encode("utf-8")
    else:
        data = None
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.request(method, path, body=data, headers=h)
        resp = conn.getresponse()
        resp.read()
        return resp.status
    finally:
        conn.close()


class ReceiverTests(unittest.TestCase):
    def setUp(self):
        self.reports = []
        self.stops = []
        self.watcher = FakeWatcher()
        self.rc = self.make()
        self.rc.start()
        self.port = self.rc.port

    def tearDown(self):
        self.rc.stop()

    def make(self, origins=(ORIGIN,), token=TOKEN, port=0):
        return Receiver(
            self.watcher,
            lambda: self.stops.append(1),
            lambda c, m: self.reports.append((c, m)),
            token,
            port,
            origins,
        )

    def post(self, **kw):
        return request(self.port, **kw)

    # ---- 正しい要求 ----

    def test_speak_ok(self):
        self.assertEqual(self.post(body={"text": "「こんにちは。」", "new_reply": True}), 204)
        self.assertEqual(self.watcher.calls, [("「こんにちは。」", False, True, False)])

    def test_new_reply_defaults_to_false(self):
        self.assertEqual(self.post(body={"text": "x"}), 204)
        self.assertEqual(self.watcher.calls, [("x", False, False, False)])

    def test_stop_ok(self):
        self.assertEqual(self.post(path="/stop", raw=b""), 204)
        self.assertEqual(self.stops, [1])
        self.assertEqual(self.watcher.calls, [])

    def test_allowed_origin_ok(self):
        self.assertEqual(self.post(body={"text": "x"}, headers={"Origin": ORIGIN}), 204)

    def test_localhost_host_ok(self):
        self.assertEqual(self.post(body={"text": "x"}, headers={"Host": f"localhost:{self.port}"}), 204)

    # ---- 拒否 ----

    def test_missing_or_wrong_token_is_403(self):
        self.assertEqual(self.post(body={"text": "x"}, headers={TOKEN_HEADER: None}), 403)
        self.assertEqual(self.post(body={"text": "x"}, headers={TOKEN_HEADER: TOKEN + "x"}), 403)
        self.assertEqual(self.post(body={"text": "x"}, headers={TOKEN_HEADER: TOKEN[:-1]}), 403)
        self.assertEqual(self.watcher.calls, [])

    def test_wrong_host_is_403(self):
        for host in ("evil.example", f"evil.example:{self.port}", "127.0.0.1:1", "127.0.0.1"):
            self.assertEqual(self.post(body={"text": "x"}, headers={"Host": host}), 403, host)
        self.assertEqual(self.watcher.calls, [])

    def test_wrong_origin_is_403(self):
        for origin in ("https://evil.example", "null", "chrome-extension://zzzz", ORIGIN + "/"):
            self.assertEqual(self.post(body={"text": "x"}, headers={"Origin": origin}), 403, origin)
        self.assertEqual(self.watcher.calls, [])

    def test_origin_without_allow_list_is_403(self):
        rc = self.make(origins=())
        rc.start()
        try:
            self.assertEqual(request(rc.port, body={"text": "x"}, headers={"Origin": ORIGIN}), 403)
            # Origin が無い（ブラウザ以外の）要求は、合言葉だけで通す
            self.assertEqual(request(rc.port, body={"text": "x"}), 204)
        finally:
            rc.stop()

    def test_other_methods_are_405(self):
        for method in ("GET", "HEAD", "PUT", "DELETE", "OPTIONS"):
            self.assertEqual(self.post(method=method, path="/speak"), 405, method)
        self.assertEqual(self.post(method="GET", path="/", headers={TOKEN_HEADER: None}), 405)
        self.assertEqual(self.watcher.calls, [])

    def test_unknown_path_is_404(self):
        self.assertEqual(self.post(path="/other", body={"text": "x"}), 404)

    def test_wrong_content_type_is_415(self):
        self.assertEqual(self.post(body={"text": "x"}, headers={"Content-Type": "text/plain"}), 415)
        self.assertEqual(self.post(body={"text": "x"}, headers={"Content-Type": None}), 415)
        self.assertEqual(self.watcher.calls, [])

    def test_broken_json_is_400(self):
        self.assertEqual(self.post(raw=b"{not json"), 400)
        self.assertEqual(self.post(raw=b"\xff\xfe"), 400)
        self.assertEqual(self.post(raw=b""), 400)
        self.assertEqual(self.watcher.calls, [])

    def test_bad_fields_are_400(self):
        bad = [
            {},
            {"text": ""},
            {"text": 123},
            {"text": "x", "new_reply": "yes"},
            {"text": "x", "new_reply": 1},
            ["x"],
            "x",
            {"text": "a" * (MAX_TEXT + 1)},
        ]
        for body in bad:
            self.assertEqual(self.post(body=body), 400, repr(body)[:40])
        self.assertEqual(self.watcher.calls, [])

    def test_too_large_is_413(self):
        self.assertEqual(self.post(raw=b"a" * (MAX_BODY + 1)), 413)
        self.assertEqual(self.watcher.calls, [])

    def test_rate_limit_is_429(self):
        statuses = [self.post(path="/stop", raw=b"") for _ in range(RATE_PER_SEC + 1)]
        self.assertEqual(statuses[:RATE_PER_SEC], [204] * RATE_PER_SEC)
        self.assertEqual(statuses[-1], 429)

    # ---- 通知 ----

    def test_denial_is_reported_once_and_without_secrets(self):
        wrong = "wrong-token-SECRET-0123456789"
        for _ in range(2):
            self.assertEqual(self.post(body={"text": "秘密の本文です"}, headers={TOKEN_HEADER: wrong}), 403)
        self.assertEqual(self.reports, [("yellow", "受け口：合言葉が違う要求を断りました")])
        joined = "".join(m for _, m in self.reports)
        for secret in (TOKEN, wrong, "秘密"):
            self.assertNotIn(secret, joined)

    def test_success_makes_no_report(self):
        self.assertEqual(self.post(body={"text": "秘密の本文です"}), 204)
        self.assertEqual(self.reports, [])

    # ---- 開閉 ----

    def test_stop_closes_the_port(self):
        self.assertTrue(self.rc.running)
        self.rc.stop()
        self.assertFalse(self.rc.running)
        with self.assertRaises(OSError):
            socket.create_connection(("127.0.0.1", self.port), timeout=2).close()
        self.rc.stop()  # 2回目は、何もしない

    def test_second_receiver_on_same_port_fails(self):
        other = self.make(port=self.port)
        with self.assertRaises(OSError):
            other.start()
        self.assertFalse(other.running)

    def test_start_twice_is_harmless(self):
        self.rc.start()
        self.assertEqual(self.post(body={"text": "x"}), 204)

    def test_empty_token_is_rejected(self):
        with self.assertRaises(ValueError):
            self.make(token="")


class ConfigTests(unittest.TestCase):
    def fails(self, argv):
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                parse_args(argv)

    def test_defaults_keep_receiver_unavailable(self):
        s = parse_args([])
        self.assertEqual((s.token, s.recv_port, s.allow_origins), ("", 8765, ()))
        self.assertEqual(Settings().token, "")

    def test_valid_arguments(self):
        other = "chrome-extension://bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
        s = parse_args(
            ["--token", "a" * 16, "--recv-port", "9000", "--allow-origin", ORIGIN, "--allow-origin", other]
        )
        self.assertEqual((s.token, s.recv_port, s.allow_origins), ("a" * 16, 9000, (ORIGIN, other)))

    def test_short_token_is_rejected(self):
        self.fails(["--token", "a" * 15])

    def test_bad_port_is_rejected(self):
        self.fails(["--recv-port", "0"])
        self.fails(["--recv-port", "70000"])

    def test_bad_origin_is_rejected(self):
        for o in ("https://example.com", ORIGIN + "/", "abc"):
            self.fails(["--allow-origin", o])

    def test_repr_does_not_show_token(self):
        s = parse_args(["--token", "SECRET-SECRET-SECRET"])
        self.assertNotIn("SECRET", repr(s))


if __name__ == "__main__":
    unittest.main()
# END_OF_TEST_RECEIVER
