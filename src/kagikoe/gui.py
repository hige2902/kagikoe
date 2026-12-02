"""kagikoe ミニGUI（ランプ窓）：段階1。

ランプ（緑・黄・赤・灰）と状態文1行を出す小窓。読み上げ・抽出・キューのロジックには触れない。
report の出力先を、キューへの積み込みに差し替えるだけ（コンソールにも同じ行を出す）。
tkinter は、この入口の中でだけ読み込む（GUIが使えなくても、v1の入口は単独で動く）。
"""

import ctypes
import queue
import threading
import time
from ctypes import wintypes

from . import app
from .config import parse_args
from .receiver import Receiver
from .speaker import Speaker

# ---- 見た目の数値（設定ファイルは使わない。ここを書き換えて調整する） ----
WIN_W = 420          # 窓の幅
WIN_H = 44           # 窓の高さ
MARGIN_X = 20        # 画面の右端からの距離
TOP_Y = 140        # 画面の上端からの距離（論理ピクセル。倍率150%の実測210ピクセル）
MAX_CHARS = 26       # 状態文の最大文字数（超えたら「…」で切る）
FONT = ("Meiryo UI", 10)
POLL_MS = 100        # キューを見る間隔
LAMP = {"green": "#2ecc71", "yellow": "#f1c40f", "red": "#e74c3c", "gray": "#95a5a6"}

# ---- 通知音（読み上げ処理の黄・赤のときだけ。音量は指定できないので、短く控えめな高さにする） ----
BEEP_PATTERN = {
    "yellow": [(660, 100)],
    "red": [(440, 120), (440, 120)],
}
BEEP_MIN_GAP = 2.0   # 続けて鳴らさない間隔（秒）

GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000

_u32 = ctypes.WinDLL("user32", use_last_error=True)
_u32.GetParent.argtypes = [wintypes.HWND]
_u32.GetParent.restype = wintypes.HWND
_u32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
_u32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
_u32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
_u32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
_u32.SetWindowPos.argtypes = [
    wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT,
]
_u32.SetWindowPos.restype = wintypes.BOOL
HWND_BOTTOM = 1
SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE = 0x0001, 0x0002, 0x0010
HWND_TOPMOST = wintypes.HWND(-1)
_u32.GetForegroundWindow.argtypes = []
_u32.GetForegroundWindow.restype = wintypes.HWND
_u32.SetForegroundWindow.argtypes = [wintypes.HWND]
_u32.SetForegroundWindow.restype = wintypes.BOOL


def _make_gui_report(console, ui_q):
    """コンソールへ今までと同じ行を出し、同じ内容をキューにも積む。"""

    def report(color: str, message: str) -> None:
        try:
            console(color, message)
        except Exception:
            pass
        ui_q.put(("lamp", color, message))

    return report


def _no_activate(root) -> bool:
    """クリックしても、フォーカスを奪わない窓にする。失敗したら False。"""
    try:
        root.update_idletasks()
        child = root.winfo_id()
        hwnd = _u32.GetParent(child) or child
        style = _u32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
        _u32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, style | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW)
        return True
    except Exception:
        return False


_beep_lock = threading.Lock()
_beep_last = [0.0]


def _beep_worker(color: str) -> None:
    """通知音を鳴らす。別スレッドで呼ぶこと（Beep は鳴り終わるまで戻らない）。
    読み上げの再生（PlaySound）とは別の経路なので、読み上げを止めない見込み。"""
    if not _beep_lock.acquire(blocking=False):
        return
    try:
        if time.monotonic() - _beep_last[0] < BEEP_MIN_GAP:
            return
        import winsound
        for i, (freq, ms) in enumerate(BEEP_PATTERN.get(color, [])):
            if i:
                time.sleep(0.06)
            winsound.Beep(freq, ms)
        _beep_last[0] = time.monotonic()
    except Exception:
        pass
    finally:
        _beep_lock.release()


def _system_dpi() -> int:
    """システムの表示倍率（96で100%、144で150%）。取れなければ96。"""
    try:
        return int(_u32.GetDpiForSystem()) or 96
    except Exception:
        return 96


def _set_dpi_aware() -> None:
    """文字を鮮明にする（システムDPI対応）。失敗しても続ける。tk より前に呼ぶこと。"""
    try:
        ctypes.WinDLL("shcore").SetProcessDpiAwareness(1)
    except Exception:
        try:
            _u32.SetProcessDPIAware()
        except Exception:
            pass


def _activate_self(root) -> None:
    """メニューが外クリックや Esc で閉じるよう、メニューを出す間だけ、この窓を前面にする。
    閉じた後は、呼び出し側が元の窓へ戻す。失敗しても何もしない。"""
    try:
        child = root.winfo_id()
        own = int(_u32.GetParent(child) or child)
        _u32.SetForegroundWindow(own)
    except Exception:
        pass


def _foreground() -> int:
    """いま前面にある窓（取れなければ0）。"""
    try:
        return int(_u32.GetForegroundWindow() or 0)
    except Exception:
        return 0


def _restore_foreground(prev: int, root, console) -> None:
    """メニューを閉じた後、前面だった窓へ戻す。失敗しても何もしない。"""
    try:
        if not prev:
            return
        child = root.winfo_id()
        own = int(_u32.GetParent(child) or child)
        if prev == own:
            return
        if _foreground() == prev:
            return
        _u32.SetForegroundWindow(prev)
    except Exception:
        pass


def _send_to_back(root) -> None:
    """最前面を外した直後に、すぐ背面へ回す（フォーカスは動かさない。失敗しても何もしない）。"""
    try:
        root.update_idletasks()
        child = root.winfo_id()
        hwnd = _u32.GetParent(child) or child
        _u32.SetWindowPos(hwnd, HWND_BOTTOM, 0, 0, 0, 0, SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE)
    except Exception:
        pass


def _raise_topmost(root) -> None:
    """Re-assert the topmost position (it can be lost when another window goes fullscreen).
    Never moves focus. Does nothing when it fails."""
    try:
        child = root.winfo_id()
        hwnd = _u32.GetParent(child) or child
        _u32.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE)
    except Exception:
        pass


def _hotkey_thread(console, report, ui_q, stop: threading.Event, flag: dict) -> None:
    """ホットキーの登録と受付（現行と同じ PeekMessageW の繰り返し）を、専用スレッドで行う。"""
    registered = []
    failed = 0
    for hid, (name, vk) in app.HOTKEYS.items():
        if app.user32.RegisterHotKey(None, hid, app.MODS, vk):
            registered.append(hid)
        else:
            failed += 1
            report("red", f"ホットキーを登録できませんでした: {name}（他のソフトが使用中）")
    for hid in registered:
        console("gray", f"  {app.HOTKEYS[hid][0]}")
    if failed:
        ui_q.put(("lamp", "red", f"ホットキー登録に失敗（{failed}件）"))
    else:
        ui_q.put(("lamp", "gray", "監視中"))
    flag["ready"] = True
    msg = wintypes.MSG()
    try:
        while not stop.is_set():
            while app.user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, app.PM_REMOVE):
                if msg.message == app.WM_HOTKEY:
                    ui_q.put(("hotkey", int(msg.wParam)))
            time.sleep(0.03)
    finally:
        for hid in registered:
            app.user32.UnregisterHotKey(None, hid)


from .notice_hold import NoticeGate  # noqa: E402
from .periodic import Periodic  # noqa: E402
from .speaker import _WAIT_MESSAGES  # noqa: E402

IDLE_MESSAGE = "\u5f85\u6a5f\u4e2d"  # the idle text reported by speaker.py
_STATE_PAIRS = frozenset(_WAIT_MESSAGES.values())
TOPMOST_REASSERT_SEC = 2.0  # how often the lamp re-asserts its topmost position (seconds)
WATCH_LABEL = "クリップボードを監視"  # menu label; the check mark means clipboard watching is on


def _is_state_notice(color: str, message: str) -> bool:
    """True for state notices (generating, speaking, idle); False for events."""
    return color == "green" or message == IDLE_MESSAGE or (color, message) in _STATE_PAIRS


def run_gui(settings) -> None:
    console = app._make_report()
    if not app._acquire_single_instance():
        console("red", "すでに kagikoe が起動しています。この窓は使いません（閉じてください）")
        return
    try:
        _set_dpi_aware()
        import tkinter as tk
        root = tk.Tk()
    except Exception as e:
        console("red", f"GUIを起動できませんでした（{type(e).__name__}）。uv run kagikoe は単独で使えます")
        return

    ui_q: queue.Queue = queue.Queue()
    report = _make_gui_report(console, ui_q)
    state = {"done": False, "watch_on": True, "menu_open": False}
    gate = NoticeGate(settings.notice_hold, _is_state_notice)
    keeper = Periodic(TOPMOST_REASSERT_SEC)

    # ---- 窓 ----
    root.title("kagikoe")
    try:
        root.attributes("-toolwindow", True)
    except Exception:
        pass
    root.attributes("-topmost", True)
    root.resizable(False, False)
    dpi = _system_dpi()
    S = max(1.0, dpi / 96.0)  # 表示倍率（100%なら1.0、150%なら1.5）
    try:
        root.tk.call("tk", "scaling", dpi / 72.0)
    except Exception:
        pass

    def px(v: float) -> int:
        return int(round(v * S))

    w, h = px(WIN_W), px(WIN_H)
    x = max(0, root.winfo_screenwidth() - w - px(MARGIN_X))
    y = px(TOP_Y)
    root.geometry(f"{w}x{h}+{x}+{y}")
    canvas = tk.Canvas(root, width=px(28), height=px(28), highlightthickness=0, bd=0)
    lamp = canvas.create_oval(px(4), px(4), px(24), px(24), fill=LAMP["gray"], outline="")
    label = tk.Label(root, text="起動中", font=FONT, anchor="w")
    canvas.pack(side="left", padx=(px(10), px(6)))
    label.pack(side="left", fill="x", expand=True)

    def set_lamp(color: str, message: str) -> None:
        text = message.replace("\n", " ")
        if len(text) > MAX_CHARS:
            text = text[: MAX_CHARS - 1] + "…"
        canvas.itemconfig(lamp, fill=LAMP.get(color, LAMP["gray"]))
        label.config(text=text)

    if not _no_activate(root):
        report("yellow", "フォーカスを奪わない設定ができませんでした（窓は使えます）")

    # ---- 本体（既存のものをそのまま使う） ----
    def speech_report(color: str, message: str) -> None:
        report(color, message)
        if color in BEEP_PATTERN:  # 黄・赤のときだけ（読み上げ処理の報告のみ）
            threading.Thread(target=_beep_worker, args=(color,), daemon=True).start()

    speaker = Speaker(settings, speech_report)
    watcher = app.Watcher(
        speaker,
        report,
        emoji=settings.emoji,
        full_text=settings.full_text,
        interrupt=settings.interrupt,
    )
    # 自動読み上げの受け口（合言葉があるときだけ作る。開くのは、メニューでオンにしたときだけ）
    def stop_speaking() -> None:
        speaker.stop()
        report("gray", "停止しました（キューも空です）")

    receiver = None
    if settings.token:
        receiver = Receiver(
            watcher, stop_speaking, report, settings.token, settings.recv_port, settings.allow_origins
        )
    threading.Thread(target=watcher.loop, daemon=True).start()
    stop_hk = threading.Event()
    flag: dict = {}
    hk = threading.Thread(
        target=_hotkey_thread, args=(console, report, ui_q, stop_hk, flag), daemon=True
    )
    hk.start()
    console("gray", f"監視を開始しました（接続先 {settings.host}:{settings.port}）")

    # ---- 終了の出口（×、終了ホットキー、Ctrl+C のすべてがここを通る） ----
    def shutdown() -> None:
        stop_hk.set()
        hk.join(timeout=1.0)
        if receiver is not None:
            try:
                receiver.stop()
            except Exception:
                pass  # 閉じられなくても、あとの終了処理を続ける
        watcher.quit()
        speaker.shutdown()
        console("gray", "終了しました")

    def request_exit() -> None:
        if state["done"]:
            return
        state["done"] = True
        try:
            shutdown()
        finally:
            try:
                root.destroy()
            except Exception:
                pass

    def toggle_watch() -> None:
        on = watcher.toggle()
        state["watch_on"] = on
        watch_var.set(bool(on))
        report("gray", "監視をオンにしました" if on else "監視をオフにしました")

    # ---- 右クリックメニュー（段階2） ----
    top_var = tk.BooleanVar(value=True)
    watch_var = tk.BooleanVar(value=True)

    def apply_topmost() -> None:
        on = bool(top_var.get())
        root.attributes("-topmost", on)
        if not on:
            _send_to_back(root)

    emoji_var = tk.BooleanVar(value=bool(watcher.emoji))

    def apply_emoji() -> None:
        watcher.emoji = bool(emoji_var.get())

    full_var = tk.BooleanVar(value=bool(watcher.full_text))

    def apply_full() -> None:
        watcher.full_text = bool(full_var.get())
        root.title("kagikoe [全文]" if watcher.full_text else "kagikoe")

    if watcher.full_text:
        root.title("kagikoe [全文]")

    voice_var = tk.StringVar(value=speaker.preset)

    def apply_voice(name: str) -> None:
        try:
            speaker.set_preset(name)
        except ValueError:
            report("red", "声を切り替えられませんでした")
        voice_var.set(speaker.preset)

    auto_var = tk.BooleanVar(value=False)

    def apply_auto() -> None:
        if receiver is None:
            auto_var.set(False)
            return
        try:
            if auto_var.get():
                receiver.start()
                report("gray", f"自動読み上げをオンにしました（ポート {receiver.port}）")
            else:
                receiver.stop()
                report("gray", "自動読み上げをオフにしました")
        except OSError:
            report("red", "受け口を開けません（ポートが使用中？）")
        auto_var.set(receiver.running)

    menu = tk.Menu(root, tearoff=0)
    menu.add_checkbutton(label="最前面に表示", variable=top_var, command=apply_topmost)
    def apply_watch() -> None:
        toggle_watch()
        watch_var.set(bool(state["watch_on"]))

    menu.add_checkbutton(label=WATCH_LABEL, variable=watch_var, command=apply_watch)
    menu.add_checkbutton(label="絵文字を読む", variable=emoji_var, command=apply_emoji)
    menu.add_checkbutton(label="全文を読む", variable=full_var, command=apply_full)
    voice_menu = tk.Menu(menu, tearoff=0)
    for _name in speaker.preset_names:
        voice_menu.add_radiobutton(
            label=_name, variable=voice_var, value=_name, command=lambda n=_name: apply_voice(n)
        )
    menu.add_cascade(label="声", menu=voice_menu)
    if receiver is not None:
        menu.add_checkbutton(label="自動読み上げ（拡張から受け取る）", variable=auto_var, command=apply_auto)
    else:
        menu.add_command(label="自動読み上げ（合言葉の指定がありません）", state="disabled")
    menu.add_separator()
    menu.add_command(label="終了", command=request_exit)

    def show_menu(event) -> None:
        prev = _foreground()
        state["menu_open"] = True
        try:
            watch_var.set(bool(state["watch_on"]))
            emoji_var.set(bool(watcher.emoji))
            full_var.set(bool(watcher.full_text))
            voice_var.set(speaker.preset)
            auto_var.set(receiver is not None and receiver.running)
            _activate_self(root)
            menu.tk_popup(event.x_root, event.y_root)
        except Exception as e:  # 本文は含めず、種類だけ出す
            report("red", f"想定外のエラー（{type(e).__name__}）")
        finally:
            state["menu_open"] = False
            menu.grab_release()
            root.after(120, lambda: _restore_foreground(prev, root, console))

    root.bind("<Button-3>", show_menu)

    def on_hotkey(hid: int) -> None:
        if hid == 1:
            speaker.stop()
            report("gray", "停止しました（キューも空です）")
        elif hid == 2:
            toggle_watch()
        elif hid == 3:
            request_exit()

    def handle(item) -> None:
        try:
            if item[0] == "lamp":
                shown = gate.push(item[1], item[2])
                if shown is not None:
                    set_lamp(*shown)
            elif item[0] == "hotkey":
                on_hotkey(item[1])
        except Exception as e:  # 本文は含めず、種類だけ出す
            report("red", f"想定外のエラー（{type(e).__name__}）")

    def poll() -> None:
        try:
            while not state["done"]:
                try:
                    item = ui_q.get_nowait()
                except queue.Empty:
                    break
                handle(item)
            late = gate.tick()
            if late is not None:
                set_lamp(*late)
            if top_var.get() and not state["menu_open"] and keeper.due():
                _raise_topmost(root)
        finally:
            if not state["done"]:
                root.after(POLL_MS, poll)

    def on_callback_exception(exc, val, tb) -> None:
        if isinstance(val, KeyboardInterrupt):
            request_exit()
        else:
            report("red", f"想定外のエラー（{exc.__name__}）")

    root.report_callback_exception = on_callback_exception
    root.protocol("WM_DELETE_WINDOW", request_exit)
    root.after(POLL_MS, poll)
    try:
        root.mainloop()
    except KeyboardInterrupt:
        pass
    finally:
        request_exit()


def main() -> None:
    run_gui(parse_args())


if __name__ == "__main__":
    main()
