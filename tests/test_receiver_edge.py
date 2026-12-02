"""5-3a レビュー反映：受け口の端の経路（chunked、/stop の認証、再起動、途中で切れた送信、時間切れ）のテスト。"""

import http.client
import json
import socket
import unittest
from unittest import mock

from kagikoe import receiver
from kagikoe.receiver import TOKEN_HEADER, Receiver

TOKEN = "test-token-0123456789abcdef"
CUT_NOTICE = ("yellow", "受け口：受信が途中で切れました")


class FakeWatcher:
    def __init__(self):
        self.calls = []

    def speak_text(self, text, full=None, *, interrupt=None, dedupe=True):
        self.calls.append((text, full, interrupt, dedupe))
        return True


def request(port, path="/speak", body=None, raw=None, headers=None):
    """POST を送り、状態の番号を返す。headers の値が None なら、その項目を外す。"""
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
        conn.request("POST", path, body=data, headers=h)
        resp = conn.getresponse()
        resp.read()
        return resp.status
    finally:
        conn.close()


def exchange(port, payload, half_close=False, timeout=5):
    """生の通信を送り、閉じられるまでの応答をすべて返す（応答なしなら空）。"""
    with socket.create_connection(("127.0.0.1", port), timeout=timeout) as s:
        s.sendall(payload)
        if half_close:
            s.shutdown(socket.SHUT_WR)
        data = b""
        while True:
            chunk = s.recv(4096)
            if not chunk:
                return data
            data += chunk


def head(port, extra):
    """/speak への要求の頭の部分。extra は、改行（CRLF）で終わる追加のヘッダー。"""
    return (
        f"POST /speak HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n"
        f"Content-Type: application/json\r\n{TOKEN_HEADER}: {TOKEN}\r\n{extra}\r\n"
    ).encode("ascii")


def status_of(data):
    return int(data.split(b" ", 2)[1]) if data else None


class EdgeTests(unittest.TestCase):
    def setUp(self):
        self.reports = []
        self.stops = []
        self.watcher = FakeWatcher()
        self.rc = self.make()
        self.addCleanup(self.rc.stop)
        self.rc.start()
        self.port = self.rc.port

    def make(self, port=0):
        return Receiver(
            self.watcher,
            lambda: self.stops.append(1),
            lambda c, m: self.reports.append((c, m)),
            TOKEN,
            port,
            (),
        )

    def test_chunked_without_length_is_411(self):
        data = exchange(self.port, head(self.port, "Transfer-Encoding: chunked\r\n"))
        self.assertEqual(status_of(data), 411)
        self.assertEqual(self.watcher.calls, [])

    def test_stop_requires_token(self):
        self.assertEqual(request(self.port, path="/stop", raw=b"", headers={TOKEN_HEADER: None}), 403)
        self.assertEqual(request(self.port, path="/stop", raw=b"", headers={TOKEN_HEADER: "wrong"}), 403)
        self.assertEqual(self.stops, [])  # 止める関数は、呼ばれない
        self.assertEqual(request(self.port, path="/stop", raw=b""), 204)
        self.assertEqual(self.stops, [1])

    def test_restart_on_the_same_port(self):
        with socket.socket() as s:  # 空いているポートの番号だけを借りる
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        rc = self.make(port=port)
        self.addCleanup(rc.stop)
        for _ in range(3):
            rc.start()
            self.assertTrue(rc.running)
            self.assertEqual(request(port, body={"text": "x"}), 204)
            rc.stop()
            self.assertFalse(rc.running)
        self.assertEqual(len(self.watcher.calls), 3)

    def test_body_shorter_than_declared_is_cut(self):
        payload = head(self.port, "Content-Length: 100\r\n") + b'{"text":'
        data = exchange(self.port, payload, half_close=True)
        self.assertEqual(data, b"")  # 応答は返さず、閉じる
        self.assertEqual(self.reports, [CUT_NOTICE])
        self.assertEqual(self.watcher.calls, [])
        self.assertEqual(request(self.port, body={"text": "x"}), 204)  # そのあとも動く

    def test_stalled_body_times_out_as_cut(self):
        payload = head(self.port, "Content-Length: 100\r\n") + b'{"text":'
        with mock.patch.object(receiver._Handler, "timeout", 0.5):  # 受け口側の制限を短くする
            data = exchange(self.port, payload)  # 送信を止めたまま、閉じられるのを待つ
        self.assertEqual(data, b"")
        self.assertEqual(self.reports, [CUT_NOTICE])
        self.assertEqual(self.watcher.calls, [])
        self.assertEqual(request(self.port, body={"text": "x"}), 204)


if __name__ == "__main__":
    unittest.main()
# END_OF_TEST_RECEIVER_EDGE
