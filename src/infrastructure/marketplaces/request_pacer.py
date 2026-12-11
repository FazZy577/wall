"""ROB-1: polite pacing for every marketplace request of one run."""

import asyncio
import math
import random
import time
from collections.abc import Awaitable, Callable

from domain.entities.request_run import (
    MIN_REQUEST_DELAY_FLOOR,
    RequestOutcome,
    RequestRefusedError,
    RunStatus,
    RunStop,
    stop_status,
)
from domain.interfaces.request_pacer import IRequestPacer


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

    def next_pause(self) -> float:
        """One pause: the minimum plus a jitter drawn in [0, jitter]."""
        if self._jitter == 0:
            return self._min_delay
        drawn = self._jitter_source(0.0, self._jitter)
        return self._min_delay + min(max(drawn, 0.0), self._jitter)

    async def acquire(self, search: str) -> None:
        async with self._lock:
            if self._stop is None and self._made >= self._max_requests:
                self._stop = RunStop(RunStatus.STOPPED_BUDGET, search)
            if self._stop is not None:
                self._refused += 1
                raise RequestRefusedError(self._stop)
            if self._last is not None:
                wait = self._last + self.next_pause() - self._clock()
                if wait > 0:
                    await self._sleeper(wait)
            self._made += 1
            self._last = self._clock()

    def record(self, outcome: RequestOutcome, search: str, detail: str = "") -> None:
        self._last = self._clock()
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
