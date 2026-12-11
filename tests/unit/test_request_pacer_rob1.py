"""ROB-1: one pacer for every Wallapop request (fake clock and sleeper, no real sleep)."""

import pytest

from domain.entities.request_run import (
    MIN_REQUEST_DELAY_FLOOR,
    RequestOutcome,
    RequestRefusedError,
    RunStatus,
)
from infrastructure.marketplaces.request_pacer import RequestPacer

pytestmark = pytest.mark.unit


class FakeClock:
    def __init__(self) -> None:
        self.now = 100.0
        self.sleeps: list[float] = []

    def __call__(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def pacer(
    clock: FakeClock,
    *,
    min_delay: float = 4.0,
    jitter: float = 3.0,
    max_requests: int = 10,
    draws: list[float] | None = None,
) -> RequestPacer:
    values = iter(draws if draws is not None else [0.5] * 100)

    def jitter_source(low: float, high: float) -> float:
        assert (low, high) == (0.0, jitter)
        return next(values) * high

    return RequestPacer(
        min_delay,
        jitter,
        max_requests,
        clock=clock,
        sleeper=clock.sleep,
        jitter_source=jitter_source,
    )


@pytest.mark.asyncio
async def test_the_first_request_of_the_run_does_not_wait() -> None:
    clock = FakeClock()
    p = pacer(clock)
    await p.acquire("gta v ps4")
    assert clock.sleeps == []
    assert p.requests_made == 1


@pytest.mark.asyncio
async def test_every_later_request_waits_the_minimum_plus_bounded_jitter() -> None:
    clock = FakeClock()
    p = pacer(clock, draws=[0.0, 1.0, 0.25])
    for search in ("a", "b", "c", "d"):
        await p.acquire(search)
        p.record(RequestOutcome.OK, search)
    assert clock.sleeps == [4.0, 7.0, 4.75]
    assert all(4.0 <= pause <= 7.0 for pause in clock.sleeps)


@pytest.mark.asyncio
async def test_time_already_spent_since_the_last_answer_counts_towards_the_pause() -> None:
    clock = FakeClock()
    p = pacer(clock, draws=[0.0])
    await p.acquire("a")
    p.record(RequestOutcome.OK, "a")
    clock.now += 1.5  # processing between the two requests
    await p.acquire("b")
    assert clock.sleeps == [2.5]


@pytest.mark.asyncio
async def test_exactly_at_the_limit_no_extra_wait() -> None:
    clock = FakeClock()
    p = pacer(clock, draws=[0.0])
    await p.acquire("a")
    p.record(RequestOutcome.OK, "a")
    clock.now += 4.0
    await p.acquire("b")
    assert clock.sleeps == []
    assert p.requests_made == 2


@pytest.mark.asyncio
async def test_the_pause_is_measured_from_the_last_answer_not_from_the_request() -> None:
    clock = FakeClock()
    p = pacer(clock, draws=[0.0])
    await p.acquire("a")
    clock.now += 10.0  # a slow answer
    p.record(RequestOutcome.OK, "a")
    await p.acquire("b")
    assert clock.sleeps == [4.0]


@pytest.mark.asyncio
async def test_an_ok_answer_with_zero_items_keeps_the_run_going() -> None:
    clock = FakeClock()
    p = pacer(clock)
    await p.acquire("a")
    p.record(RequestOutcome.OK, "a")
    assert p.stop is None
    await p.acquire("b")
    assert p.requests_made == 2


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("outcome", "status"),
    [
        (RequestOutcome.BLOCKED_HTTP, RunStatus.STOPPED_BLOCKED),
        (RequestOutcome.BLOCKED_CHALLENGE, RunStatus.STOPPED_BLOCKED),
        (RequestOutcome.NO_RESPONSE, RunStatus.STOPPED_BLOCKED),
        (RequestOutcome.ERROR, RunStatus.STOPPED_ERROR),
    ],
)
async def test_any_block_signal_or_error_stops_the_run_for_good(
    outcome: RequestOutcome, status: RunStatus
) -> None:
    clock = FakeClock()
    p = pacer(clock)
    await p.acquire("first")
    p.record(outcome, "first", "detail")
    assert p.stop is not None
    assert (p.stop.status, p.stop.outcome, p.stop.search) == (status, outcome, "first")
    for later in ("second", "third"):
        with pytest.raises(RequestRefusedError) as refused:
            await p.acquire(later)
        assert refused.value.stop is p.stop
    assert p.requests_made == 1
    assert p.requests_refused == 2
    assert clock.sleeps == []  # a refused request does not even wait


@pytest.mark.asyncio
async def test_a_block_on_the_last_request_still_stops() -> None:
    clock = FakeClock()
    p = pacer(clock, max_requests=2)
    await p.acquire("a")
    p.record(RequestOutcome.OK, "a")
    await p.acquire("b")
    p.record(RequestOutcome.BLOCKED_HTTP, "b")
    assert p.stop is not None and p.stop.status is RunStatus.STOPPED_BLOCKED


@pytest.mark.asyncio
async def test_the_first_stop_is_kept() -> None:
    clock = FakeClock()
    p = pacer(clock)
    await p.acquire("a")
    p.record(RequestOutcome.BLOCKED_CHALLENGE, "a")
    p.record(RequestOutcome.ERROR, "late")
    assert p.stop is not None and p.stop.outcome is RequestOutcome.BLOCKED_CHALLENGE


@pytest.mark.asyncio
async def test_budget_of_one_allows_one_request_and_then_stops_cleanly() -> None:
    clock = FakeClock()
    p = pacer(clock, max_requests=1)
    await p.acquire("a")
    p.record(RequestOutcome.OK, "a")
    with pytest.raises(RequestRefusedError):
        await p.acquire("b")
    assert p.stop is not None
    assert (p.stop.status, p.stop.outcome, p.stop.search) == (
        RunStatus.STOPPED_BUDGET,
        None,
        "b",
    )
    assert (p.requests_made, p.requests_refused) == (1, 1)


@pytest.mark.asyncio
async def test_a_run_that_uses_exactly_its_budget_is_not_stopped() -> None:
    clock = FakeClock()
    p = pacer(clock, max_requests=2)
    for search in ("a", "b"):
        await p.acquire(search)
        p.record(RequestOutcome.OK, search)
    assert p.stop is None


@pytest.mark.parametrize(
    ("min_delay", "jitter", "max_requests"),
    [
        (MIN_REQUEST_DELAY_FLOOR - 0.01, 0.0, 10),
        (0.0, 0.0, 10),
        (-1.0, 0.0, 10),
        (float("nan"), 0.0, 10),
        (4.0, -0.1, 10),
        (4.0, float("inf"), 10),
        (4.0, 1.0, 0),
        (4.0, 1.0, -3),
    ],
)
def test_invalid_settings_are_rejected(min_delay: float, jitter: float, max_requests: int) -> None:
    with pytest.raises(ValueError):
        RequestPacer(min_delay, jitter, max_requests)


def test_the_floor_is_fixed_in_code() -> None:
    assert MIN_REQUEST_DELAY_FLOOR == 2.0
    RequestPacer(MIN_REQUEST_DELAY_FLOOR, 0.0, 1)  # the floor itself is allowed


def test_the_default_jitter_source_stays_within_its_bounds() -> None:
    p = RequestPacer(2.0, 3.0, 5)
    draws = [p.next_pause() for _ in range(500)]
    assert all(2.0 <= value <= 5.0 for value in draws)
