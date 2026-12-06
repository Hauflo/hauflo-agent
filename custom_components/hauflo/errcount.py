"""The agent's own errors over the last day, for its status (``errors``): every ERROR line or exception of the integration's loggers counted by ``type@module`` — never its text (a message may hold a name, an address, a token)."""

from __future__ import annotations

import collections
import logging
import time
from typing import Any

from .tuning import tuning

ROOT = "custom_components.hauflo"
NAME = "hauflo_errcount"


class ErrorCounter(logging.Handler):
    """Counts records at ERROR and above in hour buckets (tuning ``errors``); the oldest bucket leaves the day."""

    def __init__(self, now=time.monotonic) -> None:
        super().__init__(logging.ERROR)
        self.set_name(NAME)
        t = tuning()["errors"]
        self._window = t["window_s"]
        self._bucket = t["bucket_s"]
        self._kinds_max = t["kinds_max"]
        self._now = now
        self._buckets: collections.deque[tuple[int, collections.Counter[str]]] = collections.deque()

    @staticmethod
    def kind(record: logging.LogRecord) -> str:
        """``ValueError@link.loop``: the exception's class (``log`` for a plain error line) and the module."""
        exc = record.exc_info[0].__name__ if record.exc_info and record.exc_info[0] else "log"
        mod = record.name[len(ROOT) + 1 :] if record.name.startswith(ROOT + ".") else record.name.rsplit(".", 1)[-1]
        return f"{exc}@{mod or 'hauflo'}"

    def _drop_old(self, at: float) -> None:
        while self._buckets and at - self._buckets[0][0] * self._bucket >= self._window:
            self._buckets.popleft()

    def emit(self, record: logging.LogRecord) -> None:
        at = self._now()
        slot = int(at // self._bucket)
        if not self._buckets or self._buckets[-1][0] != slot:
            self._buckets.append((slot, collections.Counter()))
        self._buckets[-1][1][self.kind(record)] += 1
        self._drop_old(at)

    def report(self) -> dict[str, Any]:
        """``{"day": N, "kinds": {"ValueError@link.loop": n, ...}}``: the day's total, the most frequent kinds."""
        self.acquire()
        try:
            self._drop_old(self._now())
            total: collections.Counter[str] = collections.Counter()
            for _, c in self._buckets:
                total.update(c)
        finally:
            self.release()
        return {"day": sum(total.values()), "kinds": dict(total.most_common(self._kinds_max))}


def install() -> ErrorCounter:
    """The counter on the integration's root logger, once (a reload of the integration replaces the old one)."""
    log = logging.getLogger(ROOT)
    for h in list(log.handlers):
        if h.get_name() == NAME:
            if isinstance(h, ErrorCounter):
                return h
            log.removeHandler(h)
    h = ErrorCounter()
    log.addHandler(h)
    return h


def report() -> dict[str, Any]:
    """The day's errors of the installed counter; none installed (a test, a setup that failed early) — zero."""
    for h in logging.getLogger(ROOT).handlers:
        if h.get_name() == NAME and isinstance(h, ErrorCounter):
            return h.report()
    return {"day": 0, "kinds": {}}
