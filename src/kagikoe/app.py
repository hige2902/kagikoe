"""クリップボード監視・ホットキー・状態表示をつなぐ本体。"""

import ctypes
import hashlib
import threading
import time
from ctypes import wintypes

from . import clipboard
from .clipboard import Kind
from .config import Settings
from .speaker import Speaker
from .text import extract_sentences

user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
user32.RegisterHotKey.restype = wintypes.BOOL
user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
user32.UnregisterHotKey.restype = wintypes.BOOL
user32.PeekMessageW.argtypes = [
    ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT, wintypes.UINT,
]
user32.PeekMessageW.restype = wintypes.BOOL

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
kernel32.CreateMutexW.restype = wintypes.HANDLE
ERROR_ALREADY_EXISTS = 183
_MUTEX_NAME = "Local\\kagikoe-v1-single-instance"
_mutex = None  # 終了まで、ハンドルを持ち続ける


def _acquire_single_instance() -> bool:
    """すでに起動していたら False。作れないときは止めずに True。"""
    global _mutex
    _mutex = kernel32.CreateMutexW(None, False, _MUTEX_NAME)
    if not _mutex:
        return True
    return ctypes.get_last_error() != ERROR_ALREADY_EXISTS


MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x4000
WM_HOTKEY = 0x0312
PM_REMOVE = 0x0001
# 修飾キー3つ（Ctrl+Alt+Shift）＋文字
MODS = MOD_CONTROL | MOD_ALT | MOD_SHIFT | MOD_NOREPEAT
HOTKEYS = {
    1: ("停止 Ctrl+Alt+Shift+S", 0x53),
    2: ("監視オン/オフ Ctrl+Alt+Shift+M", 0x4D),
    3: ("終了 Ctrl+Alt+Shift+Q", 0x51),
}

POLL_SEC = 0.2
DEDUPE_SEC = 10.0  # 同じ内容の二重読みを防ぐ時間

_COLORS = {"green": ("緑", "32"), "yellow": ("黄", "33"), "red": ("赤", "31"), "gray": ("灰", "90")}


def _enable_vt() -> bool:
    """コンソールで色を使えるようにする。失敗したら色なしで続ける。"""
    try:
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.GetStdHandle.argtypes = [wintypes.DWORD]
        k.GetStdHandle.restype = wintypes.HANDLE
        k.GetConsoleMode.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        k.GetConsoleMode.restype = wintypes.BOOL
        k.SetConsoleMode.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        k.SetConsoleMode.restype = wintypes.BOOL
        h = k.GetStdHandle(-11 & 0xFFFFFFFF)
        mode = wintypes.DWORD()
        if not k.GetConsoleMode(h, ctypes.byref(mode)):
            return False
        return bool(k.SetConsoleMode(h, mode.value | 0x0004))
    except Exception:
        return False


def _make_report():
    lock = threading.Lock()
    vt = _enable_vt()

    def report(color: str, message: str) -> None:
        label, code = _COLORS[color]
        tag = f"\x1b[{code}m[{label}]\x1b[0m" if vt else f"[{label}]"
        with lock:
            print(f"{time.strftime('%H:%M:%S')} {tag} {message}", flush=True)

    return report


class Watcher:
    def __init__(
        self,
        speaker: Speaker,
        report,
        emoji: bool = False,
        full_text: bool = False,
        interrupt: bool = True,
    ):
        self._speaker = speaker
        self._report = report
        self._on = True
        self.emoji = emoji  # 絵文字を残すか（実行中に切り替えられる）
        self.full_text = full_text  # 「」を探さず全文を読むか（実行中に切り替えられる）
        self.interrupt = interrupt  # 読み上げ中の新しいコピーで、いまの読み上げを止めて切り替えるか
        self._quit = threading.Event()
        self._recent: dict[bytes, float] = {}  # 内容のハッシュだけ（本文は持たない）
        self._speak_lock = threading.Lock()  # speak_text を、複数のスレッドから呼んでも1つずつ通す

    def toggle(self) -> bool:
        self._on = not self._on
        return self._on

    def quit(self) -> None:
        self._quit.set()

    def _is_duplicate(self, sentences: list[str]) -> bool:
        digest = hashlib.sha256("\n".join(sentences).encode("utf-8")).digest()
        now = time.monotonic()
        self._recent = {d: t for d, t in self._recent.items() if now - t < DEDUPE_SEC}
        if digest in self._recent:
            return True
        self._recent[digest] = now
        return False

    def _handle(self) -> None:
        r = clipboard.read_clipboard()
        for _ in range(10):
            if r.kind is not Kind.BUSY:
                break
            time.sleep(0.05)
            r = clipboard.read_clipboard()
        if r.kind is Kind.BUSY:
            self._report("yellow", "クリップボードが使用中で読めませんでした")
            return
        if r.kind is Kind.MARKED:
            self._report("gray", "印つきのコピーは読みません")
            return
        if r.kind is Kind.NO_TEXT:
            return  # 画像などは、何もしない
        full = self.full_text  # 実行中に切り替わっても、この回は同じモードで通す
        self.speak_text(r.text, full)

    def speak_text(
        self,
        text: str,
        full: bool | None = None,
        *,
        interrupt: bool | None = None,
        dedupe: bool = True,
        notify_unreadable: bool = True,  # False: stay silent when nothing is readable
    ) -> bool:
        """文字列を受け取って読む入口（クリップボードに依存しない）。

        読める文があり、重複でなければ、読み上げを始めて True。読めない・重複なら理由を知らせて False。
        full を省くと、呼ばれた時点の全文モードの設定を、この呼び出しの間だけ使う。
        interrupt を省くと、Watcher の設定に従う。True／False なら、この呼び出しだけ上書きする。
        dedupe=False なら、重複の判定をしない（記録にも入れない）。本文は出力しない。
        複数のスレッドから呼ばれても、判定・停止・追加は、まとめて1つずつ行う。
        """
        with self._speak_lock:
            if full is None:
                full = self.full_text
            sentences = extract_sentences(text, emoji=self.emoji, full=full)
            if not sentences:
                if not notify_unreadable:
                    return False
                if full:
                    self._report("yellow", "読める文字が無いので読みません")
                else:
                    self._report("yellow", "「」が無いので読みません")
                return False
            if dedupe and self._is_duplicate(sentences):
                self._report("gray", "同じ内容なので読みません")
                return False
            do_stop = self.interrupt if interrupt is None else interrupt
            if do_stop:
                self._speaker.stop()  # 読める新しい入力のときだけ、いまの読み上げを止めて切り替える
            label = "全文：" if full else ""
            self._report("green", f"{label}{len(sentences)}文を読み上げます")
            self._speaker.add(sentences)
            return True

    def loop(self) -> None:
        last = clipboard.sequence_number()  # 起動時にある内容は読まない
        while not self._quit.is_set():
            time.sleep(POLL_SEC)
            seq = clipboard.sequence_number()
            if seq == last:
                continue
            last = seq
            if not self._on:
                continue  # オフの間のコピーは読まない
            try:
                self._handle()
            except Exception as e:  # 本文は含めず、種類だけ出す
                self._report("red", f"想定外のエラー（{type(e).__name__}）")


def run(settings: Settings) -> None:
    report = _make_report()
    if not _acquire_single_instance():
        report("red", "すでに kagikoe が起動しています。この窓は使いません（閉じてください）")
        return
    speaker = Speaker(settings, report)
    watcher = Watcher(
        speaker,
        report,
        emoji=settings.emoji,
        full_text=settings.full_text,
        interrupt=settings.interrupt,
    )
    threading.Thread(target=watcher.loop, daemon=True).start()

    registered = []
    for hid, (name, vk) in HOTKEYS.items():
        if user32.RegisterHotKey(None, hid, MODS, vk):
            registered.append(hid)
        else:
            report("red", f"ホットキーを登録できませんでした: {name}（他のソフトが使用中）")

    report("gray", f"監視を開始しました（接続先 {settings.host}:{settings.port}）")
    for hid in registered:
        report("gray", f"  {HOTKEYS[hid][0]}")

    quitting = False
    msg = wintypes.MSG()
    try:
        while not quitting:
            while user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, PM_REMOVE):
                if msg.message != WM_HOTKEY:
                    continue
                hid = int(msg.wParam)
                if hid == 1:
                    speaker.stop()
                    report("gray", "停止しました（キューも空です）")
                elif hid == 2:
                    on = watcher.toggle()
                    report("gray", "監視をオンにしました" if on else "監視をオフにしました")
                elif hid == 3:
                    quitting = True
            time.sleep(0.03)
    except KeyboardInterrupt:
        pass
    finally:
        for hid in registered:
            user32.UnregisterHotKey(None, hid)
        watcher.quit()
        speaker.shutdown()
        report("gray", "終了しました")
