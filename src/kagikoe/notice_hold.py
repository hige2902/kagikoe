"""Hold "event" notices on the lamp for a few seconds (display only).

Pure helper: no Tk, no threads, no I/O, no logging. The clock is injectable.
Call it only from the one thread that updates the lamp. Messages are never
printed or stored beyond the single waiting state notice.

The lamp shows one line. While an event notice (rejected input, duplicate, an
operation result, and so on) is held, newer state notices (generating,
speaking, idle) wait, and the latest one is shown when the hold ends.
Red is always shown at once, never held, and drops a waiting state notice.
"""
from __future__ import annotations

import time
from collections.abc import Callable

Notice = tuple[str, str]


class NoticeGate:
    def __init__(
        self,
        hold_sec: float,
        is_state: Callable[[str, str], bool],
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._hold = max(0.0, float(hold_sec))
        self._is_state = is_state
        self._clock = clock
        self._until = 0.0
        self._pending: Notice | None = None

    @property
    def enabled(self) -> bool:
        return self._hold > 0

    def push(self, color: str, message: str) -> Notice | None:
        """Return the notice to show now, or None when it has to wait."""
        item = (color, message)
        if self._hold <= 0:
            return item
        now = self._clock()
        if color == "red":
            self._until = 0.0
            self._pending = None
            return item
        if self._is_state(color, message):
            if now < self._until:
                self._pending = item
                return None
            self._pending = None
            return item
        self._until = now + self._hold
        return item

    def tick(self) -> Notice | None:
        """Call often; returns the waiting state notice once the hold has ended."""
        if self._pending is not None and self._clock() >= self._until:
            item, self._pending = self._pending, None
            return item
        return None
# END_OF_NOTICE_HOLD
