"""ROB-1: polite pacing for every marketplace request of one run."""

import asyncio
import logging
import math
import random
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Final

from domain.entities.request_run import (
    MIN_REQUEST_DELAY_FLOOR,
    RequestKind,
    RequestOutcome,
    RequestRefusedError,
    RequestTiming,
    RunStatus,
    RunStop,
    stop_status,
)
from domain.interfaces.request_pacer import IRequestPacer

# ROB-2: one line per request (time, pause, duration, outcome, kind); no search words,
# URLs or listing data. The CLI writes this logger to requests.log beside the report.
REQUEST_LOGGER: Final = "wallapop.requests"
_request_log = logging.getLogger(REQUEST_LOGGER)


def _now_utc() -> datetime:
    return datetime.now(UTC)


class RequestPacer(IRequestPacer):
    """Pause = minimum + a uniform jitter in [0, jitter], before every request but the
    first of the run, counted from the last answer (or the last request if none came).

    The clock, the sleeper and the jitter source are injectable so tests never sleep.
    """

    def __init__(
        self,
        min_delay: float,
        jitter: float,
        max_requests: int,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleeper: Callable[[float], Awaitable[None]] = asyncio.sleep,
        jitter_source: Callable[[float, float], float] | None = None,
        wall_clock: Callable[[], datetime] = _now_utc,
    ) -> None:
        if not math.isfinite(min_delay) or min_delay < MIN_REQUEST_DELAY_FLOOR:
            raise ValueError(f"min_delay must be at least {MIN_REQUEST_DELAY_FLOOR:g} seconds")
        if not math.isfinite(jitter) or jitter < 0:
            raise ValueError("jitter must be a finite number of seconds, zero or more")
        if type(max_requests) is not int or max_requests <= 0:
            raise ValueError("max_requests must be a positive integer")
        self._min_delay = min_delay
        self._jitter = jitter
        self._max_requests = max_requests
        self._clock = clock
        self._sleeper = sleeper
        self._jitter_source = jitter_source or random.SystemRandom().uniform
        self._lock = asyncio.Lock()
        self._last: float | None = None
        self._made = 0
        self._refused = 0
        self._stop: RunStop | None = None
        self._wall_clock = wall_clock
        self._timings: list[RequestTiming] = []
        # the request in flight: (kind, wall start, monotonic start, pause or None,
        # seconds slept or None)
        self._pending: tuple[RequestKind, datetime, float, float | None, float | None] | None = None

    def next_pause(self) -> float:
        """One pause: the minimum plus a jitter drawn in [0, jitter]."""
        if self._jitter == 0:
            return self._min_delay
        drawn = self._jitter_source(0.0, self._jitter)
        return self._min_delay + min(max(drawn, 0.0), self._jitter)

    async def acquire(self, search: str, kind: RequestKind = RequestKind.SEARCH) -> None:
        async with self._lock:
            if self._stop is None and self._made >= self._max_requests:
                self._stop = RunStop(RunStatus.STOPPED_BUDGET, search)
            if self._stop is not None:
                self._refused += 1
                raise RequestRefusedError(self._stop)
            previous = self._last
            slept: float | None = None
            if previous is not None:
                wait = previous + self.next_pause() - self._clock()
                slept = 0.0  # ROB-3: measured only; the wait itself is unchanged
                if wait > 0:
                    before = self._clock()
                    await self._sleeper(wait)
                    slept = max(self._clock() - before, 0.0)
            self._made += 1
            self._last = self._clock()
            pause = None if previous is None else self._last - previous
            self._pending = (kind, self._wall_clock(), self._last, pause, slept)

    def record(self, outcome: RequestOutcome, search: str, detail: str = "") -> None:
        self._last = self._clock()
        if self._pending is not None:
            kind, started_at, started, pause, slept = self._pending
            self._pending = None
            timing = RequestTiming(
                self._made,
                kind,
                started_at,
                pause,
                max(self._last - started, 0.0),
                outcome,
                slept,
            )
            self._timings.append(timing)
            _request_log.info(_log_line(timing))
        status = stop_status(outcome)
        if status is not None and self._stop is None:
            self._stop = RunStop(status, search, outcome, detail)

    @property
    def stop(self) -> RunStop | None:
        return self._stop

    @property
    def requests_made(self) -> int:
        return self._made

    @property
    def requests_refused(self) -> int:
        return self._refused

    @property
    def max_requests(self) -> int:
        return self._max_requests

    @property
    def timings(self) -> tuple[RequestTiming, ...]:
        return tuple(self._timings)


def _seconds(value: float | None) -> str:
    return "-" if value is None else f"{value:.2f}s"


def _log_line(timing: RequestTiming) -> str:
    at = timing.started_at.astimezone(UTC).isoformat().replace("+00:00", "Z")
    return (
        f"request={timing.index} kind={timing.kind.value} at={at} "
        f"pause={_seconds(timing.pause_s)} slept={_seconds(timing.slept_s)} "
        f"duration={_seconds(timing.duration_s)} "
        f"outcome={timing.outcome.name}"
    )
