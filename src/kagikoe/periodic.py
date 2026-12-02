"""Tiny interval helper (no Tk, no threads, no I/O). The clock is injectable."""
from __future__ import annotations

import time
from collections.abc import Callable


class Periodic:
    def __init__(self, interval_sec: float, clock: Callable[[], float] = time.monotonic) -> None:
        self._interval = float(interval_sec)
        self._clock = clock
        self._next: float | None = None

    def due(self) -> bool:
        """True once per interval. The first call only starts the timer."""
        if self._interval <= 0:
            return False
        now = self._clock()
        if self._next is None:
            self._next = now + self._interval
            return False
        if now >= self._next:
            self._next = now + self._interval
            return True
        return False

    def reset(self) -> None:
        self._next = None
