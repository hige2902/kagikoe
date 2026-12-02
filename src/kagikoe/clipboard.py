"""クリップボードの読み取り。印つき・画像は、本文を読む前に除外する。"""

import ctypes
import time
from ctypes import wintypes
from dataclasses import dataclass, field
from enum import Enum

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

user32.GetClipboardSequenceNumber.argtypes = []
user32.GetClipboardSequenceNumber.restype = wintypes.DWORD
user32.OpenClipboard.argtypes = [wintypes.HWND]
user32.OpenClipboard.restype = wintypes.BOOL
user32.CloseClipboard.argtypes = []
user32.CloseClipboard.restype = wintypes.BOOL
user32.EnumClipboardFormats.argtypes = [wintypes.UINT]
user32.EnumClipboardFormats.restype = wintypes.UINT
user32.GetClipboardFormatNameW.argtypes = [wintypes.UINT, wintypes.LPWSTR, ctypes.c_int]
user32.GetClipboardFormatNameW.restype = ctypes.c_int
user32.IsClipboardFormatAvailable.argtypes = [wintypes.UINT]
user32.IsClipboardFormatAvailable.restype = wintypes.BOOL
user32.GetClipboardData.argtypes = [wintypes.UINT]
user32.GetClipboardData.restype = wintypes.HANDLE
kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
kernel32.GlobalLock.restype = wintypes.LPVOID
kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
kernel32.GlobalUnlock.restype = wintypes.BOOL
kernel32.GlobalSize.argtypes = [wintypes.HGLOBAL]
kernel32.GlobalSize.restype = ctypes.c_size_t

CF_UNICODETEXT = 13
MAX_CHARS = 50000  # これ以上の長文は途中まで

# 名前があるだけで「読まない」印
_MARK_IF_PRESENT = {
    "excludeclipboardcontentfrommonitorprocessing",
    "clipboard viewer ignore",
}
# 値が0なら「読まない」印
_MARK_IF_ZERO = {"canincludeinclipboardhistory"}

_STANDARD_NAMES = {
    1: "CF_TEXT", 2: "CF_BITMAP", 7: "CF_OEMTEXT", 8: "CF_DIB",
    13: "CF_UNICODETEXT", 15: "CF_HDROP", 16: "CF_LOCALE", 17: "CF_DIBV5",
}


class Kind(Enum):
    TEXT = "text"        # 文字あり（本文を読んだ）
    NO_TEXT = "no_text"  # 文字なし（画像など）
    MARKED = "marked"    # 印つき（本文は読んでいない）
    BUSY = "busy"        # 他のソフトが使用中


@dataclass(frozen=True)
class ClipResult:
    kind: Kind
    text: str = field(default="", repr=False)  # print しても本文が出ない


def sequence_number() -> int:
    """クリップボードが変わるたびに増える番号。本文は読まない。"""
    return int(user32.GetClipboardSequenceNumber())


def _open() -> bool:
    for _ in range(10):
        if user32.OpenClipboard(None):
            return True
        time.sleep(0.02)
    return False


def _formats() -> list[int]:
    out = []
    fmt = 0
    while True:
        fmt = user32.EnumClipboardFormats(fmt)
        if not fmt:
            break
        out.append(int(fmt))
    return out


def _format_name(fmt: int) -> str:
    buf = ctypes.create_unicode_buffer(256)
    n = user32.GetClipboardFormatNameW(fmt, buf, 256)
    return buf.value if n else ""


def _read_dword(fmt: int):
    h = user32.GetClipboardData(fmt)
    if not h:
        return None
    if kernel32.GlobalSize(h) < 4:
        return None
    p = kernel32.GlobalLock(h)
    if not p:
        return None
    try:
        return ctypes.c_uint32.from_address(p).value
    finally:
        kernel32.GlobalUnlock(h)


def _is_marked() -> bool:
    for fmt in _formats():
        name = _format_name(fmt).casefold()
        if name in _MARK_IF_PRESENT:
            return True
        if name in _MARK_IF_ZERO and _read_dword(fmt) == 0:
            return True
    return False


def _get_text() -> str:
    h = user32.GetClipboardData(CF_UNICODETEXT)
    if not h:
        return ""
    size = kernel32.GlobalSize(h)
    p = kernel32.GlobalLock(h)
    if not p:
        return ""
    try:
        text = ctypes.wstring_at(p, min(size // 2, MAX_CHARS))
    finally:
        kernel32.GlobalUnlock(h)
    return text.split("\0", 1)[0]


def read_clipboard() -> ClipResult:
    """印 → 文字の有無 → 本文、の順に確認する。"""
    if not _open():
        return ClipResult(Kind.BUSY)
    try:
        if _is_marked():
            return ClipResult(Kind.MARKED)
        if not user32.IsClipboardFormatAvailable(CF_UNICODETEXT):
            return ClipResult(Kind.NO_TEXT)
        return ClipResult(Kind.TEXT, _get_text())
    finally:
        user32.CloseClipboard()


def describe_formats():
    """確認用：形式の名前だけを返す（本文は読まない）。使用中なら None。"""
    if not _open():
        return None
    try:
        lines = []
        for fmt in _formats():
            name = _format_name(fmt)
            if not name:
                lines.append(_STANDARD_NAMES.get(fmt, f"標準形式 ID={fmt}"))
                continue
            low = name.casefold()
            if low in _MARK_IF_PRESENT:
                lines.append(f"{name}  <- 印（あるだけで無視）")
            elif low in _MARK_IF_ZERO:
                v = _read_dword(fmt)
                tag = "  <- 印（0なので無視）" if v == 0 else ""
                lines.append(f"{name} = {v}{tag}")
            else:
                lines.append(name)
        return lines
    finally:
        user32.CloseClipboard()
