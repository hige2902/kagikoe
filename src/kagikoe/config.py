"""既定値（コード固定）と起動引数。設定ファイルは読まない。"""

import argparse
from dataclasses import dataclass, field

# 接続を許すのは、この1つだけ（外に開かない方針）
ALLOWED_HOST = "127.0.0.1"


@dataclass(frozen=True)
class Preset:
    """声のプリセット。voice はサーバーに登録した声のID、options は irodori に入れる数値。"""

    voice: str
    options: tuple = ()  # 例: (("cfg_scale_speaker", 5.0),)


DEFAULT_PRESET = "default"  # 今までの声（--voice と --caption に従う）

PRESETS = {
    DEFAULT_PRESET: Preset(voice="none"),
    # Sample: put a reference voice at voices/sample.wav of Irodori-TTS-Server,
    # then pick "sample" from the menu (or start with --preset sample).
    "sample": Preset(voice="sample", options=(("cfg_scale_speaker", 5.0),)),
}


@dataclass(frozen=True)
class Settings:
    host: str = ALLOWED_HOST
    port: int = 8088
    model: str = "irodori-tts"
    voice: str = "none"
    caption: str = ""
    preset: str = DEFAULT_PRESET
    emoji: bool = False  # 許可した絵文字を残すか（--emoji。既定はオフ）
    full_text: bool = False  # 「」を探さず全文を読むか（--full-text。既定はオフ）
    interrupt: bool = True  # 読み上げ中の新しいコピーで切り替えるか（--no-interrupt で後ろに積む）
    token: str = field(default="", repr=False)  # 自動読み上げの受け口の合言葉（未指定なら受け口は使えない。表示しない）
    notice_hold: float = 0.0  # seconds an event notice stays on the lamp (0: off)
    seed: int = 1234  # random seed, sent only when the voice is "none" (no reference voice)
    recv_port: int = 8765  # 自動読み上げの受け口のポート
    allow_origins: tuple = ()  # 受け口が許可する送信元（拡張の Origin）

    @property
    def speech_url(self) -> str:
        return f"http://{self.host}:{self.port}/v1/audio/speech"

    @property
    def health_url(self) -> str:
        return f"http://{self.host}:{self.port}/health"


def check_host(host: str) -> str:
    """127.0.0.1 以外は拒否する。"""
    if host != ALLOWED_HOST:
        raise ValueError(f"接続先は {ALLOWED_HOST} だけです（指定: {host}）")
    return host


def parse_args(argv=None) -> Settings:
    """起動引数だけから設定を作る。ファイルは読まない。"""
    d = Settings()
    p = argparse.ArgumentParser(
        prog="kagikoe",
        description="クリップボードの「」の中だけを、イロドリTTSで読み上げる",
    )
    p.add_argument("--host", default=d.host, help="接続先（127.0.0.1 のみ可）")
    p.add_argument("--port", type=int, default=d.port, help="TTSサーバーのポート")
    p.add_argument(
        "--preset",
        default=DEFAULT_PRESET,
        choices=sorted(PRESETS),
        help="声のプリセット（既定: default）",
    )
    p.add_argument(
        "--voice",
        default=d.voice,
        help="今までの声の名前（default の声。プリセットの声が使えないときの代わりにもなる）",
    )
    p.add_argument("--caption", default=d.caption, help="声の指示文（default のときだけ）")
    p.add_argument(
        "--seed",
        type=int,
        default=d.seed,
        help="random seed used only when the voice is none (0-2147483647); the same seed gives nearly the same voice, another seed gives another voice",
    )
    p.add_argument(
        "--emoji",
        action="store_true",
        help="イロドリTTSの絵文字（45種）を残して感情表現に使う（既定はオフ）",
    )
    p.add_argument(
        "--full-text",
        action="store_true",
        help="「」を探さず、コピーした全文を読む（既定はオフ）",
    )
    p.add_argument(
        "--no-interrupt",
        action="store_true",
        help="読み上げ中の新しいコピーで切り替えず、後ろに積む（従来の動き）",
    )
    p.add_argument(
        "--token",
        default=d.token,
        help="自動読み上げの受け口の合言葉（16文字以上。未指定なら受け口は使えない）",
    )
    p.add_argument(
        "--notice-hold",
        type=float,
        default=d.notice_hold,
        help="seconds an event notice stays on the lamp (0: off, default 0)",
    )
    p.add_argument(
        "--recv-port",
        type=int,
        default=d.recv_port,
        help="自動読み上げの受け口のポート（既定: 8765）",
    )
    p.add_argument(
        "--allow-origin",
        action="append",
        default=[],
        help="受け口が許可する送信元（拡張の Origin。例: chrome-extension://<ID>。複数指定できる）",
    )
    a = p.parse_args(argv)
    try:
        check_host(a.host)
    except ValueError as e:
        p.error(str(e))
    if not 1 <= a.port <= 65535:
        p.error("ポート番号は 1〜65535 です")
    if a.preset != DEFAULT_PRESET and a.caption:
        p.error("--caption は、プリセット default のときだけ使えます")
    if a.token and len(a.token) < 16:
        p.error("--token は16文字以上にしてください")
    if not 0 <= a.notice_hold <= 60:
        p.error("--notice-hold must be between 0 and 60")
    if not 0 <= a.seed <= 2147483647:
        p.error("--seed must be between 0 and 2147483647")
    if not 1 <= a.recv_port <= 65535:
        p.error("--recv-port は 1〜65535 です")
    for o in a.allow_origin:
        if not o.startswith("chrome-extension://") or o.endswith("/"):
            p.error("--allow-origin は chrome-extension://<ID> の形で、末尾に / を付けません")
    return Settings(
        host=a.host,
        port=a.port,
        voice=a.voice,
        caption=a.caption,
        preset=a.preset,
        emoji=a.emoji,
        full_text=a.full_text,
        interrupt=not a.no_interrupt,
        token=a.token,
        notice_hold=a.notice_hold,
        seed=a.seed,
        recv_port=a.recv_port,
        allow_origins=tuple(a.allow_origin),
    )
