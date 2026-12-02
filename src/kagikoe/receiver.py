"""自動読み上げの受け口。127.0.0.1 だけで待ち受け、拡張から文を受け取って読み上げに渡す。

窓口は POST /speak と POST /stop の2つだけ（読み取りの窓口は作らない）。
本文と合言葉は、ログにも通知にも出さない。標準ライブラリのみ。
"""

import hmac
import http.server
import json
import socketserver
import sys
import threading
import time

from .config import ALLOWED_HOST
from .reply_stream import ReplyStreams

MAX_BODY = 16 * 1024  # 本文の大きさの上限（バイト）
MAX_TEXT = 4000  # text の長さの上限（文字）
MAX_REPLY_ID = 128
SETTLE_TICK_SEC = 0.5  # how often idle tails are checked
MAX_OFFSET = 10_000_000
RATE_PER_SEC = 10  # 1秒あたりの受け付け件数の上限
NOTICE_GAP_SEC = 5.0  # 同じ種類の拒否の通知を出す間隔
TOKEN_HEADER = "X-Kagikoe-Token"

_NOTICES = {
    "host": "受け口：宛先が違う要求を断りました",
    "origin": "受け口：許可していない送信元の要求を断りました",
    "token": "受け口：合言葉が違う要求を断りました",
    "rate": "受け口：頻度の上限を超えたので断りました",
    "size": "受け口：大きすぎる要求を断りました",
    "format": "受け口：形式の違う要求を断りました",
    "cut": "受け口：受信が途中で切れました",
}


class _Server(http.server.ThreadingHTTPServer):
    allow_reuse_address = False  # Windows では、使用中のポートに重ねて開けてしまうので使わない
    daemon_threads = True

    def server_bind(self):
        # HTTPServer の標準の処理は、名前の逆引きで待たされることがあるので使わない
        socketserver.TCPServer.server_bind(self)
        self.server_name = ALLOWED_HOST
        self.server_port = self.server_address[1]

    def handle_error(self, request, client_address):
        # 標準の処理は、例外の内容を標準エラーに出す。切断（OSError）は黙って無視し、それ以外は種類だけ知らせる
        et = sys.exc_info()[0]
        if et is not None and not issubclass(et, OSError):
            self.receiver._report("red", f"受け口：想定外のエラー（{et.__name__}）")


class _Handler(http.server.BaseHTTPRequestHandler):
    server_version = "kagikoe"
    sys_version = ""
    timeout = 5  # 遅い接続に、スレッドを占有されないため

    def log_message(self, format, *args):
        pass  # 標準のログは出さない（本文・合言葉を、どこにも出さないため）

    def send_error(self, code, message=None, explain=None):
        self._finish(code)  # 標準のエラーページは使わない（本文なし）

    def _drain(self):
        """本文を読み捨てる（読まずに閉じると、相手に応答が届かないことがあるため）。"""
        headers = getattr(self, "headers", None)
        if headers is None:
            return
        try:
            n = int(headers.get("Content-Length") or 0)
        except ValueError:
            return
        if 0 < n <= MAX_BODY + 1:
            try:
                self.rfile.read(n)
            except OSError:
                pass

    def _finish(self, code):
        if not getattr(self, "_consumed", False):
            self._drain()
        try:
            self.send_response(code)
            self.send_header("Content-Length", "0")
            self.send_header("Connection", "close")
            self.end_headers()
        except OSError:
            pass  # 相手がすでに切れている
        self.close_connection = True

    def _method_not_allowed(self):
        self._finish(405)

    do_GET = do_HEAD = do_PUT = do_DELETE = do_PATCH = do_OPTIONS = _method_not_allowed

    def do_POST(self):
        self._consumed = False
        rc = self.server.receiver
        try:
            code = self._process(rc)
        except Exception as e:  # 本文は含めず、種類だけ出す
            rc._report("red", f"受け口：想定外のエラー（{type(e).__name__}）")
            code = 500
        if code is None:  # 受信が途中で切れた。応答は返せないので、閉じるだけ
            self.close_connection = True
            return
        self._finish(code)

    def _differential(self, rc, data, text, new_reply) -> int:
        reply_id = data.get("reply_id")
        offset = data.get("offset")
        reset = data.get("reset", False)
        ok = (
            isinstance(reply_id, str)
            and 0 < len(reply_id) <= MAX_REPLY_ID
            and isinstance(offset, int)
            and not isinstance(offset, bool)
            and 0 <= offset <= MAX_OFFSET
            and isinstance(text, str)
            and len(text) <= MAX_TEXT
            and isinstance(new_reply, bool)
            and isinstance(reset, bool)
            and (bool(text) or reset)
        )
        if not ok:
            return rc._deny("format", 400)
        rc._feed(reply_id, offset, text, new_reply, reset)
        return 204

    def _process(self, rc) -> int | None:
        port = self.server.server_address[1]
        host = (self.headers.get("Host") or "").lower()
        if host not in (f"{ALLOWED_HOST}:{port}", f"localhost:{port}"):
            return rc._deny("host", 403)
        origin = self.headers.get("Origin")
        if origin is not None and origin not in rc._origins:
            return rc._deny("origin", 403)
        sent = (self.headers.get(TOKEN_HEADER) or "").encode("utf-8")
        if not hmac.compare_digest(sent, rc._token):
            return rc._deny("token", 403)
        path = self.path.split("?", 1)[0]
        if path not in ("/speak", "/stop"):
            return rc._deny("format", 404)
        if not rc._allow_rate():
            return rc._deny("rate", 429)
        if path == "/stop":
            rc._streams.clear()
            rc._on_stop()
            return 204
        if self.headers.get_content_type() != "application/json":
            return rc._deny("format", 415)
        try:
            n = int(self.headers.get("Content-Length") or "")
        except ValueError:
            return rc._deny("format", 411)
        if n < 0 or n > MAX_BODY:
            return rc._deny("size", 413)
        try:
            raw = self.rfile.read(n)
        except OSError:  # 途中で切れた、または遅すぎた（相手の問題）。応答は返さない
            self._consumed = True
            rc._deny("cut", 0)
            return None
        self._consumed = True
        if len(raw) != n:  # 申告より少ないところで、相手が閉じた（切れた扱いにそろえる）
            rc._deny("cut", 0)
            return None
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            return rc._deny("format", 400)
        if not isinstance(data, dict):
            return rc._deny("format", 400)
        text = data.get("text")
        new_reply = data.get("new_reply", False)
        if "offset" in data or "reply_id" in data or "reset" in data:
            return self._differential(rc, data, text, new_reply)
        if not isinstance(text, str) or not text or len(text) > MAX_TEXT or not isinstance(new_reply, bool):
            return rc._deny("format", 400)
        rc._speak(text, new_reply)
        return 204


class Receiver:
    """自動読み上げの受け口。start() で開き、stop() で閉じる。合言葉が空なら作れない。"""

    def __init__(self, watcher, on_stop, report, token: str, port: int, allowed_origins=()):
        if not token:
            raise ValueError("合言葉が未指定です")
        self._watcher = watcher
        self._on_stop = on_stop  # 止める窓口で呼ぶ（読み上げを止めて、キューを空にする）
        self._report = report
        self._token = token.encode("utf-8")
        self._port = port
        self._origins = frozenset(allowed_origins)
        self._lock = threading.Lock()
        self._server = None
        self._thread = None
        self._times: list[float] = []  # 受け付けた時刻（頻度の上限）
        self._streams = ReplyStreams(self._speak_stream, self._full_mode)
        self._settle_stop = threading.Event()
        self._settle_thread = None
        self._notice_at: dict[str, float] = {}  # 種類ごとの、最後に通知した時刻

    @property
    def running(self) -> bool:
        return self._server is not None

    @property
    def port(self) -> int:
        """実際に待ち受けているポート（port=0 で作ったときは、OS が選んだ番号）。"""
        srv = self._server
        return srv.server_address[1] if srv is not None else self._port

    def start(self) -> None:
        """待ち受けを始める。ポートが使用中などで開けなければ、OSError をそのまま出す。"""
        with self._lock:
            if self._server is not None:
                return
            srv = _Server((ALLOWED_HOST, self._port), _Handler)
            srv.receiver = self
            th = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.2}, daemon=True)
            th.start()
            self._server, self._thread = srv, th
            self._settle_stop = threading.Event()
            sth = threading.Thread(target=self._settle_loop, args=(self._settle_stop,), daemon=True)
            sth.start()
            self._settle_thread = sth

    def stop(self) -> None:
        with self._lock:
            srv, th = self._server, self._thread
            self._server = self._thread = None
        if srv is None:
            return
        self._settle_stop.set()
        self._streams.clear()
        srv.shutdown()
        srv.server_close()
        if th is not None:
            th.join(timeout=2)
        sth = self._settle_thread
        self._settle_thread = None
        if sth is not None:
            sth.join(timeout=2)

    # ---- ここから下は、受け付けた要求の処理から呼ばれる ----

    def _speak(self, text: str, new_reply: bool) -> None:
        # 新しい返答の最初の文だけ前を止め、続きは積む。逐次なので、同じ文の繰り返しも落とさない
        self._watcher.speak_text(text, full=False, interrupt=new_reply, dedupe=False)

    def _settle_loop(self, stop) -> None:
        # flush the tail of a reply whose text stopped growing (full mode only)
        while not stop.wait(SETTLE_TICK_SEC):
            try:
                self._streams.tick()
            except Exception as e:  # report the kind only, never the text
                self._report("red", "\u53d7\u3051\u53e3\uff1a\u60f3\u5b9a\u5916\u306e\u30a8\u30e9\u30fc\uff08" + type(e).__name__ + "\uff09")

    def _full_mode(self) -> bool:
        return bool(getattr(self._watcher, "full_text", False))

    def _speak_stream(self, text: str, full: bool, interrupt: bool) -> bool:
        return bool(
            self._watcher.speak_text(
                text, full=full, interrupt=interrupt, dedupe=False, notify_unreadable=False
            )
        )

    def _feed(self, reply_id, offset, text, new_reply, reset) -> None:
        self._streams.feed(reply_id, offset, text, new_reply, reset)

    def _allow_rate(self) -> bool:
        now = time.monotonic()
        with self._lock:
            self._times = [t for t in self._times if now - t < 1.0]
            if len(self._times) >= RATE_PER_SEC:
                return False
            self._times.append(now)
            return True

    def _deny(self, kind: str, code: int) -> int:
        """断った種類だけをランプに知らせる（同じ種類は、数秒に1回）。本文と合言葉は出さない。"""
        now = time.monotonic()
        with self._lock:
            show = now - self._notice_at.get(kind, -1e9) >= NOTICE_GAP_SEC
            if show:
                self._notice_at[kind] = now
        if show:
            self._report("yellow", _NOTICES[kind])
        return code
