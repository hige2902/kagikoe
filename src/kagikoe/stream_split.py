"""Split streamed reply text into speakable segments.

Pure helper: no I/O, no logging, no threads, no clock. Not wired anywhere yet.
One ReplySplitter per reply. Text content is never printed or stored beyond
the unfinished tail, which is capped by max_tail.
"""
from __future__ import annotations

LQ = "\u300c"
RQ = "\u300d"

_ENDERS = frozenset("\u3002\uff01\uff1f!?")
_CLOSERS = frozenset("\u300d\u300f\uff09)\u201d\u3011")
_LEAD = "".join(sorted(_ENDERS | _CLOSERS))


class ReplySplitter:
    """feed(offset, delta) -> finished segments; flush() -> the rest."""

    def __init__(self, full: bool, max_tail: int = 20000) -> None:
        self.full = bool(full)
        self.max_tail = int(max_tail)
        self.pos = 0  # total characters received so far
        self._tail = ""

    def reset(self) -> None:
        self.pos = 0
        self._tail = ""

    def feed(self, offset: int, delta: str) -> list[str]:
        if not isinstance(delta, str) or not isinstance(offset, int) or offset < 0:
            raise ValueError("bad offset or delta")
        if not delta:
            return []
        end = offset + len(delta)
        if offset < self.pos:
            # duplicate or overlapping: keep only the part we have not seen
            if end <= self.pos:
                return []
            delta = delta[self.pos - offset:]
        elif offset > self.pos:
            # a gap: characters were lost, so drop the unfinished tail
            self._tail = ""
        self.pos = end
        self._tail += delta
        return self._extract_full() if self.full else self._extract_default()

    def flush(self) -> list[str]:
        out: list[str] = []
        if self.full:
            self._add(out, self._tail)
        self._tail = ""
        return out

    @staticmethod
    def _add(out: list[str], seg: str) -> None:
        seg = seg.strip().lstrip(_LEAD).strip()
        if seg:
            out.append(seg)

    def _extract_default(self) -> list[str]:
        # same rule as takeClosed in extension/content.js
        out: list[str] = []
        t = self._tail
        while True:
            a = t.find(LQ)
            if a < 0:
                t = ""
                break
            b = t.find(RQ, a + 1)
            if b < 0:
                t = t[a:]
                break
            out.append(t[a:b + 1])
            t = t[b + 1:]
        if len(t) > self.max_tail:
            t = ""
        self._tail = t
        return out

    def _extract_full(self) -> list[str]:
        # a sentence is final only when a character that is neither an ender
        # nor a closer follows it (or a newline), so chunking never changes
        # the result
        out: list[str] = []
        t = self._tail
        n = len(t)
        start = 0
        i = 0
        while i < n:
            c = t[i]
            if c == "\n":
                self._add(out, t[start:i])
                i += 1
                start = i
                continue
            if c in _ENDERS:
                m = i + 1
                while m < n and (t[m] in _ENDERS or t[m] in _CLOSERS):
                    m += 1
                if m >= n:
                    break
                self._add(out, t[start:m])
                i = m
                start = m
                continue
            i += 1
        rest = t[start:]
        if len(rest) > self.max_tail:
            self._add(out, rest)
            rest = ""
        self._tail = rest
        return out
# END_OF_STREAM_SPLIT
