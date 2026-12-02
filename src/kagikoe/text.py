"""「」の中だけを取り出し、読み上げ用に整えて、文ごとに分ける。"""

import re
import unicodedata

# 入れ子は想定しない（「」は読み上げ専用というルール）
_QUOTE = re.compile(r"「([^「」]*)」")
_URL = re.compile(r"https?://\S+")
# 文末（。 ! ?）の直後で分ける。「!?」のような連続は分けない
_SPLIT = re.compile(r"(?<=[。!?])(?![。!?])")

# 読み上げに不要な記号（Markdown記号など）
_DROP = set("*#\\/@&\"'`")
# 残す文字の種類：文字(L*)、数字(N*)、句読点など
_KEEP_CATS = {"Pd", "Po", "Mc"}

# イロドリTTSが対応する絵文字（公式の一覧、45種）。emoji=True のときだけ残す。
# 一覧の並びのまま。異体字セレクタ（FE0F）付きの形を正規形とする。
EMOJI = (
    "\U0001F442",  # EAR
    "\U0001F62E\U0000200D\U0001F4A8",  # FACE WITH OPEN MOUTH + ZWJ + DASH SYMBOL
    "\U000023F8\U0000FE0F",  # DOUBLE VERTICAL BAR + VS16
    "\U0001F92D",  # HAND COVERING MOUTH
    "\U0001F975",  # OVERHEATED FACE
    "\U0001F4E2",  # LOUDSPEAKER
    "\U0001F60F",  # SMIRKING FACE
    "\U0001F97A",  # PLEADING EYES
    "\U0001F32C\U0000FE0F",  # WIND BLOWING FACE + VS16
    "\U0001F62E",  # FACE WITH OPEN MOUTH
    "\U0001F445",  # TONGUE
    "\U0001F48B",  # KISS MARK
    "\U0001FAF6",  # HEART HANDS
    "\U0001F62D",  # LOUDLY CRYING FACE
    "\U0001F631",  # SCREAMING IN FEAR
    "\U0001F62A",  # SLEEPY FACE
    "\U0001F634",  # SLEEPING FACE
    "\U000023E9",  # DOUBLE TRIANGLE
    "\U0001F4DE",  # TELEPHONE RECEIVER
    "\U0001F422",  # TURTLE
    "\U0001F964",  # CUP WITH STRAW
    "\U0001F927",  # SNEEZING FACE
    "\U0001F612",  # UNAMUSED FACE
    "\U0001F630",  # COLD SWEAT
    "\U0001F606",  # TIGHTLY-CLOSED EYES
    "\U0001F4A5",  # COLLISION
    "\U0001F620",  # ANGRY FACE
    "\U0001F632",  # ASTONISHED FACE
    "\U0001F971",  # YAWNING FACE
    "\U0001F616",  # CONFOUNDED FACE
    "\U0001F61F",  # WORRIED FACE
    "\U0001FAE3",  # PEEKING EYE
    "\U0001F644",  # ROLLING EYES
    "\U0001F60A",  # SMILING EYES
    "\U0001F60E",  # SUNGLASSES
    "\U0001F44C",  # OK HAND
    "\U0001F64F",  # FOLDED HANDS
    "\U0001F974",  # WOOZY FACE
    "\U0001F3B5",  # MUSICAL NOTE
    "\U0001F910",  # ZIPPER-MOUTH FACE
    "\U0001F60C",  # RELIEVED FACE
    "\U0001F914",  # THINKING FACE
    "\U0001F4AA",  # FLEXED BICEPS
    "\U0001F443",  # NOSE
    "\U0001F4D6",  # OPEN BOOK
)


def _build_emoji_map() -> dict[str, str]:
    """入力の形から正規形への対応。FE0F なしの形も受け付け、一覧の形にそろえる。"""
    m = {}
    for e in EMOJI:
        m[e] = e
        bare = e.replace("\ufe0f", "")
        if bare != e:
            m[bare] = e
    return m


_EMOJI_MAP = _build_emoji_map()
_EMOJI_MAXLEN = max(len(k) for k in _EMOJI_MAP)


def _match_emoji(line: str, i: int):
    """line の i 文字目から許可した絵文字が始まっていれば、(正規形, 消費する文字数) を返す。
    長い並びを先に照合する（U+1F62E U+200D U+1F4A8 を、U+1F62E で切らないため）。"""
    for size in range(_EMOJI_MAXLEN, 0, -1):
        s = line[i : i + size]
        if len(s) == size and s in _EMOJI_MAP:
            return _EMOJI_MAP[s], size
    return None


def _clean_line(line: str, emoji: bool = False) -> str:
    kept = []
    skip = 0  # 絵文字として取り込んだ文字のうち、まだ読み飛ばす分
    for i, ch in enumerate(line):
        if skip:
            skip -= 1
            continue
        if emoji:
            hit = _match_emoji(line, i)
            if hit is not None:
                kept.append(hit[0])
                skip = hit[1] - 1
                continue
        if ch.isspace():
            kept.append(" ")
            continue
        if ch in _DROP:
            continue
        cat = unicodedata.category(ch)
        if cat[0] in "LN" or cat in _KEEP_CATS:
            kept.append(ch)
    return " ".join("".join(kept).split())


def extract_sentences(text: str, emoji: bool = False, full: bool = False) -> list[str]:
    """「」の中だけを整えて、1文ずつのリストで返す。無ければ空。
    full=True のときは、「」を探さず、全体を1つの本文として扱う。"""
    result = []
    bodies = [text] if full else _QUOTE.findall(text)
    for body in bodies:
        body = unicodedata.normalize("NFKC", body)
        body = _URL.sub(" ", body)
        for line in body.splitlines():
            line = _clean_line(line, emoji)
            for piece in _SPLIT.split(line):
                piece = piece.strip()
                # 文字か数字が1つも無い断片（記号だけ）は読まない
                if any(ch.isalnum() for ch in piece):
                    result.append(piece)
    return result
