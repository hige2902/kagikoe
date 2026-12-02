"""Per-reply state for differential /speak. Not wired anywhere yet.

One ReplySplitter per reply id. Holds the pending interrupt until the first
speak call that really starts speaking, fixes full/default mode at the first
delta of a reply, and flushes a settled tail (full mode only) on tick().
Reply text is never logged or stored beyond each splitter's capped tail.
"""
from __future__ import annotations

import collections
import threading
import time

from kagikoe.stream_split import ReplySplitter


class _Stream:
    __slots__ = ("splitter", "full", "pending", "last")

    def __init__(self, splitter: ReplySplitter, full: bool, last: float) -> None:
        self.splitter = splitter
        self.full = full
        self.pending = False  # interrupt requested but not yet used
        self.last = last


class ReplyStreams:
    """speak(text, full, interrupt) -> bool is called under our lock.

    It must return True only when speaking really started. full_mode() is
    read once, at the first delta of each reply.
    """

    def __init__(
        self,
        speak,
        full_mode,
        *,
        clock=time.monotonic,
        max_streams: int = 8,
        idle_expire: float = 300.0,
        settle_sec: float = 1.5,
        max_tail: int = 20000,
    ) -> None:
        self._speak = speak
        self._full_mode = full_mode
        self._clock = clock
        self._max_streams = max(1, int(max_streams))
        self._idle_expire = float(idle_expire)
        self._settle_sec = float(settle_sec)
        self._max_tail = int(max_tail)
        self._streams: collections.OrderedDict[str, _Stream] = collections.OrderedDict()
        self._lock = threading.Lock()

    @property
    def count(self) -> int:
        with self._lock:
            return len(self._streams)

    def feed(self, reply_id, offset, text, new_reply: bool = False, reset: bool = False) -> None:
        if not isinstance(reply_id, str) or not reply_id:
            raise ValueError("bad reply_id")
        if not isinstance(text, str):
            raise ValueError("bad text")
        if not text and not reset:
            return
        with self._lock:
            now = self._clock()
            self._expire(now)
            s = self._streams.get(reply_id)
            keep_pending = False
            if reset and s is not None:
                tail = s.splitter.flush()
                if tail:
                    self._emit(s, tail)  # read what was already received, once
                keep_pending = s.pending
                del self._streams[reply_id]
                s = None
            fresh = s is None
            if s is None:
                full = bool(self._full_mode())
                s = _Stream(ReplySplitter(full, self._max_tail), full, now)
                s.pending = keep_pending
                self._streams[reply_id] = s
            if new_reply and fresh:  # a repeated flag from a second tab must not re-arm the interrupt
                s.pending = True
                for other_id, other in self._streams.items():
                    if other_id != reply_id:
                        other.splitter.flush()  # drop the unfinished tail unread
                        other.pending = False
            s.last = now
            self._streams.move_to_end(reply_id)
            while len(self._streams) > self._max_streams:
                self._streams.popitem(last=False)
            segs = s.splitter.feed(offset, text) if text else []
            if segs:
                self._emit(s, segs)

    def tick(self) -> int:
        """Flush tails that have been idle for settle_sec (full mode only)."""
        done = 0
        with self._lock:
            now = self._clock()
            self._expire(now)
            for s in list(self._streams.values()):
                if s.full and now - s.last >= self._settle_sec:
                    segs = s.splitter.flush()
                    if segs:
                        self._emit(s, segs)
                        done += 1
        return done

    def clear(self) -> None:
        with self._lock:
            self._streams.clear()

    def _emit(self, s: _Stream, segs: list[str]) -> None:
        if self._speak("\n".join(segs), s.full, s.pending):
            s.pending = False

    def _expire(self, now: float) -> None:
        for rid in [r for r, s in self._streams.items() if now - s.last > self._idle_expire]:
            del self._streams[rid]
# END_OF_REPLY_STREAM
