"""読み上げキュー：直列再生、次の1件だけ先読み、停止で全取消。"""

import threading
import time
from collections import deque
from concurrent.futures import CancelledError, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass, field, replace

from . import tts
from .config import DEFAULT_PRESET, PRESETS, Settings

# 生成待ちの表示（秒）
SLOW_SEC = 3.0
LONG_SEC = 30.0
POLL_SEC = 0.25

_WAIT_MESSAGES = {
    1: ("green", "生成中"),
    2: ("green", "生成中（初回は読み込みで遅いことがあります）"),
    3: ("yellow", "生成に時間がかかっています（継続中）"),
}


@dataclass
class _Item:
    sentence: str = field(repr=False)  # 本文は print しても出さない
    future: Future | None = None
    t_submit: float = 0.0  # 生成リクエストを出した時刻
    t_start: float = 0.0  # 生成が実際に始まった時刻（待ち時間の表示に使う）
    settings: Settings | None = None  # この文を積んだ時点の設定（None ならいまの設定）
    voice_gen: int | None = None  # この文を積んだ時点の声の世代（None ならいまの世代）


class Speaker:
    def __init__(self, settings: Settings, report):
        self._settings = settings
        self._report = report
        self._fallback = False  # プリセットの声が使えないとき、今までの声で続ける
        self._voice_gen = 0  # 声を切り替えるたびに増える（古い声の失敗が、新しい声を汚さないための目印）
        if settings.preset != DEFAULT_PRESET:
            report("gray", f"声のプリセット: {settings.preset}")
        self._cond = threading.Condition()
        self._pending: deque[_Item] = deque()
        self._gen = 0  # 停止のたびに増える。古い結果を捨てる目印
        self._quit = False
        # サーバーは同時生成1件なので、生成も1本ずつ
        self._executor = ThreadPoolExecutor(max_workers=1)
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _synth(self, item: _Item) -> bytes:
        item.t_start = time.monotonic()
        sentence = item.sentence
        with self._cond:
            settings = item.settings or self._settings
            current = item.voice_gen is None or item.voice_gen == self._voice_gen
            use_fallback = self._fallback and current
        try:
            return tts.synthesize(settings, sentence, fallback=use_fallback)
        except (tts.TtsVoiceError, tts.TtsServerFault) as first:
            if settings.preset == DEFAULT_PRESET or use_fallback:
                raise
            # プリセットの声（参照音声）が使えない。今までの声で、同じ文を読み直す
            try:
                wav = tts.synthesize(settings, sentence, fallback=True)
            except tts.TtsError:
                raise first  # 今までの声でも失敗する＝サーバー側の問題。元のエラーを知らせる
            with self._cond:
                sticky = item.voice_gen is None or item.voice_gen == self._voice_gen
                if sticky:
                    self._fallback = True
            if sticky:  # 古い声の文は、この1文だけ今までの声で読み、状態は変えない
                self._report(
                    "yellow",
                    "参照音声が使えません。今までの声で続けます",
                )
            return wav

    def _submit(self, item: _Item) -> None:
        item.t_submit = time.monotonic()
        item.future = self._executor.submit(self._synth, item)

    def _prefetch_locked(self) -> None:
        """次の1件だけ、先に生成を始める。"""
        if self._pending and self._pending[0].future is None:
            self._submit(self._pending[0])

    def add(self, sentences: list[str]) -> None:
        with self._cond:
            for s in sentences:
                self._pending.append(_Item(s, settings=self._settings, voice_gen=self._voice_gen))
            self._prefetch_locked()
            self._cond.notify_all()

    @property
    def preset(self) -> str:
        return self._settings.preset

    @property
    def preset_names(self) -> tuple:
        others = sorted(n for n in PRESETS if n != DEFAULT_PRESET)
        return (DEFAULT_PRESET, *others)

    def set_preset(self, name: str) -> None:
        """声のプリセットを切り替える。次に積む文から反映し、いまの読み上げと積み済みの文は止めない。"""
        if name not in PRESETS:
            raise ValueError(f"未知のプリセット: {name}")
        with self._cond:
            retry = name == self._settings.preset
            if retry and not self._fallback:
                return  # 同じ声のまま（フォールバック中だけは、選び直しを再試行として扱う）
            self._settings = replace(self._settings, preset=name)
            self._voice_gen += 1
            self._fallback = False
            # 積み済みの同じプリセットの文は、新しい世代に付け替える。声は同じなので、旧声のまま終わる原則には触れない。
            # 付け替えないと、再試行後も失敗が続くとき、文ごとに無駄な再試行を繰り返し、黄の通知も出ない
            for item in self._pending:
                if item.settings is not None and item.settings.preset == name:
                    item.voice_gen = self._voice_gen
        if retry:
            self._report("gray", f"声のプリセット: {name}（もう一度試します）")
        else:
            self._report("gray", f"声のプリセット: {name}（次のコピーから）")

    def stop(self) -> None:
        with self._cond:
            self._gen += 1
            for item in self._pending:
                if item.future is not None:
                    item.future.cancel()
            self._pending.clear()
        tts.stop()

    def shutdown(self) -> None:
        with self._cond:
            self._quit = True
            self._cond.notify_all()
        self.stop()
        self._executor.shutdown(wait=False, cancel_futures=True)

    def _fail(self, gen: int, color: str, message: str) -> None:
        """この回の残りを捨てて、原因を知らせる（停止後の古い失敗は無視）。"""
        with self._cond:
            if gen != self._gen:
                return
            for item in self._pending:
                if item.future is not None:
                    item.future.cancel()
            self._pending.clear()
        self._report(color, message)

    def _await(self, item: _Item, gen: int):
        """生成の完了を待つ。待たされている間だけ状態を表示する。停止されたら None。"""
        fut = item.future
        shown = 0
        while True:
            done, _ = wait([fut], timeout=POLL_SEC)
            if done:
                return fut
            with self._cond:
                if gen != self._gen or self._quit:
                    return None
            waited = time.monotonic() - item.t_start if item.t_start else 0.0
            level = 3 if waited > LONG_SEC else 2 if waited > SLOW_SEC else 1
            if level > shown:
                shown = level
                self._report(*_WAIT_MESSAGES[level])

    def _run(self) -> None:
        while True:
            with self._cond:
                while not self._pending and not self._quit:
                    self._cond.wait()
                if self._quit:
                    return
                gen = self._gen
                item = self._pending.popleft()
                if item.future is None:
                    self._submit(item)
                self._prefetch_locked()
            fut = self._await(item, gen)
            if fut is None:
                continue
            try:
                wav = fut.result()
            except CancelledError:
                continue
            except tts.TtsBusy as e:
                self._fail(gen, "yellow", str(e))
                continue
            except tts.TtsError as e:
                self._fail(gen, "red", str(e))
                continue
            except Exception as e:  # 想定外。本文は含めず、種類だけ出す
                self._fail(gen, "red", f"想定外のエラー（{type(e).__name__}）")
                continue
            with self._cond:
                if gen != self._gen or self._quit:
                    continue
            self._report("green", "読み上げ中")
            try:
                tts.play(wav)
            except tts.TtsError as e:
                self._fail(gen, "red", str(e))
                continue
            with self._cond:
                idle = not self._pending and gen == self._gen
            if idle:
                self._report("gray", "待機中")
