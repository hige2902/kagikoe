"""kagikoe v1：クリップボードの「」の中だけを読み上げる。"""

from .app import run
from .config import parse_args


def main() -> None:
    run(parse_args())
