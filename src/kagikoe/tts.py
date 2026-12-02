"""TTSサーバー（127.0.0.1）への送信と、再生・停止。"""

import ctypes
import io
import json
import threading
import time
import urllib.error
import urllib.request
import wave

from .config import DEFAULT_PRESET, PRESETS, Settings, check_host

TIMEOUT_SEC = 120  # 初回の読み込みを待てる長さ


class TtsError(Exception):
    """原因を表す短い文だけを持つ。読み上げる文は含めない。"""


class TtsDown(TtsError):
    """接続できない（赤）。"""


class TtsBusy(TtsError):
    """読み込み中・混雑（黄）。"""


class TtsTimeout(TtsError):
    """時間切れ（赤）。"""


class TtsVoiceError(TtsError):
    """声や参照音声を、サーバーが受け付けなかった（HTTP 400/404/422）。"""


class TtsServerFault(TtsBusy):
    """サーバーの内部エラー（HTTP 500）。表示は TtsBusy と同じ（黄）。"""


# システムのプロキシ設定は使わない（127.0.0.1へ直接つなぐ）
_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def build_payload(settings: Settings, sentence: str, fallback: bool = False) -> dict:
    """送信パラメータの組み立て。送信先ごとの違いは、将来ここに集める。

    default プリセット（と fallback）は、v1と同じ内容を送る。
    """
    payload = {
        "model": settings.model,
        "input": sentence,
        "response_format": "wav",
    }
    irodori = {}
    if settings.preset != DEFAULT_PRESET and not fallback:
        preset = PRESETS[settings.preset]
        payload["voice"] = preset.voice
        irodori.update(dict(preset.options))
    else:
        payload["voice"] = settings.voice
        if settings.caption:
            irodori["caption"] = settings.caption
    if payload["voice"] == "none" and "seed" not in irodori:
        irodori["seed"] = settings.seed  # no reference voice: a fixed seed keeps the voice steady
    if irodori:
        payload["irodori"] = irodori
    return payload


def _post(settings: Settings, payload: dict) -> bytes:
    req = urllib.request.Request(
        settings.speech_url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with _opener.open(req, timeout=TIMEOUT_SEC) as r:
        return r.read()


def synthesize(settings: Settings, sentence: str, fallback: bool = False) -> bytes:
    """1文をWAVにして返す。失敗は TtsDown / TtsBusy / TtsVoiceError など。"""
    check_host(settings.host)
    payload = build_payload(settings, sentence, fallback)
    for attempt in (1, 2):
        try:
            wav = _post(settings, payload)
        except urllib.error.HTTPError as e:
            if e.code in (500, 503):
                if attempt == 1:
                    time.sleep(1.0)
                    continue
                err = TtsServerFault if e.code == 500 else TtsBusy
                raise err(f"サーバーが混雑中か読み込み中です（HTTP {e.code}）") from None
            if e.code in (400, 404, 422):
                raise TtsVoiceError(f"サーバーがエラーを返しました（HTTP {e.code}）") from None
            raise TtsError(f"サーバーがエラーを返しました（HTTP {e.code}）") from None
        except urllib.error.URLError as e:
            if isinstance(e.reason, TimeoutError):
                raise TtsTimeout("サーバーの応答がありません（時間切れ）") from None
            raise TtsDown("サーバーに接続できません（起動していますか）") from None
        except TimeoutError:
            raise TtsTimeout("サーバーの応答がありません（時間切れ）") from None
        except OSError:
            raise TtsDown("サーバーに接続できません（起動していますか）") from None
        if not wav.startswith(b"RIFF"):
            raise TtsError("サーバーの返答が音声（WAV）ではありません")
        return wav
    raise TtsBusy("サーバーが混雑中か読み込み中です")


_winmm = ctypes.WinDLL("winmm")
_winmm.PlaySoundW.argtypes = [ctypes.c_char_p, ctypes.c_void_p, ctypes.c_uint]
_winmm.PlaySoundW.restype = ctypes.c_int
_SND_ASYNC = 0x0001
_SND_NODEFAULT = 0x0002
_SND_MEMORY = 0x0004

_stop_event = threading.Event()
_current = None  # 再生中のバッファを保持する


def _duration(wav: bytes) -> float:
    try:
        with wave.open(io.BytesIO(wav)) as w:
            return w.getnframes() / w.getframerate()
    except (wave.Error, EOFError, ZeroDivisionError):
        raise TtsError("音声（WAV）の長さを読み取れません") from None


def play(wav: bytes) -> None:
    """終わるまで戻らない。止めるときは stop() を別スレッドから呼ぶ。"""
    global _current
    dur = _duration(wav)
    _stop_event.clear()
    _current = wav
    if not _winmm.PlaySoundW(wav, None, _SND_MEMORY | _SND_ASYNC | _SND_NODEFAULT):
        raise TtsError("再生を開始できません")
    _stop_event.wait(dur + 0.3)


def stop() -> None:
    _stop_event.set()
    _winmm.PlaySoundW(None, None, 0)
