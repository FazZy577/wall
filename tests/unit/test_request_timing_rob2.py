"""ROB-2: one log line per Wallapop request (time, pause, duration, outcome, kind) and
a pause summary in the run status. Fake clocks, no real sleep."""

import logging
import re
from datetime import UTC, datetime, timedelta

import pytest

from domain.entities.request_run import (
    RequestKind,
    RequestOutcome,
    RequestRefusedError,
    RequestTiming,
    RunStatus,
    RunStatusReport,
)
from infrastructure.marketplaces.request_pacer import REQUEST_LOGGER, RequestPacer
from tests.unit.test_request_pacer_rob1 import FakeClock
from tests.unit.test_wallapop_playwright_client import (
    PlaywrightHarness,
    make_listing,
    make_payload,
    make_response,
)

pytestmark = pytest.mark.unit

START = datetime(2026, 12, 11, 19, 0, tzinfo=UTC)
LINE = re.compile(
    r"^request=(?P<n>\d+) kind=(?P<kind>search|page|comparables) "
    r"at=(?P<at>\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?Z) "
    r"pause=(?P<pause>-|\d+\.\d{2}s) slept=(?P<slept>-|\d+\.\d{2}s) duration=(?P<duration>-|\d+\.\d{2}s) "
    r"outcome=(?P<outcome>OK|BLOCKED_HTTP|BLOCKED_CHALLENGE|NO_RESPONSE|ERROR)$"
)


def _pacer(clock: FakeClock, max_requests: int = 10) -> RequestPacer:
    return RequestPacer(
        4.0,
        0.0,
        max_requests,
        clock=clock,
        sleeper=clock.sleep,
        wall_clock=lambda: START + timedelta(seconds=clock.now - 100.0),
    )


@pytest.mark.asyncio
async def test_every_request_gets_one_timing_and_one_log_line(
    caplog: pytest.LogCaptureFixture,
) -> None:
    clock = FakeClock()
    pacer = _pacer(clock)
    with caplog.at_level(logging.INFO, logger=REQUEST_LOGGER):
        await pacer.acquire("Secret seller words", kind=RequestKind.SEARCH)
        clock.now += 1.5
        pacer.record(RequestOutcome.OK, "Secret seller words")
        await pacer.acquire("Secret seller words", kind=RequestKind.PAGE)  # waits 4.0
        clock.now += 0.5
        pacer.record(RequestOutcome.OK, "Secret seller words")
        clock.now += 6.0  # already past the pause: no wait, pause measured 6.0
        await pacer.acquire("Grand Theft Auto V PS4", kind=RequestKind.COMPARABLES)
        clock.now += 0.25
        pacer.record(RequestOutcome.BLOCKED_HTTP, "Grand Theft Auto V PS4", "HTTP 403")
        with pytest.raises(RequestRefusedError):
            await pacer.acquire("after the stop", kind=RequestKind.SEARCH)

    assert pacer.timings == (
        RequestTiming(1, RequestKind.SEARCH, START, None, 1.5, RequestOutcome.OK),
        RequestTiming(
            2,
            RequestKind.PAGE,
            START + timedelta(seconds=5.5),
            4.0,
            0.5,
            RequestOutcome.OK,
            4.0,
        ),
        RequestTiming(
            3,
            RequestKind.COMPARABLES,
            START + timedelta(seconds=12.0),
            6.0,
            0.25,
            RequestOutcome.BLOCKED_HTTP,
            0.0,
        ),
    )
    lines = [r.getMessage() for r in caplog.records if r.name == REQUEST_LOGGER]
    assert len(lines) == 3  # the refused attempt is no request
    parsed = [LINE.match(line) for line in lines]
    assert all(parsed), lines
    assert [m["kind"] for m in parsed if m] == ["search", "page", "comparables"]
    assert [m["pause"] for m in parsed if m] == ["-", "4.00s", "6.00s"]
    # ROB-3: request 2 slept its whole pause; request 3 was already past it.
    assert [m["slept"] for m in parsed if m] == ["-", "4.00s", "0.00s"]
    assert [m["duration"] for m in parsed if m] == ["1.50s", "0.50s", "0.25s"]
    assert [m["outcome"] for m in parsed if m] == ["OK", "OK", "BLOCKED_HTTP"]
    assert parsed[0] is not None and parsed[0]["at"] == "2026-12-11T19:00:00Z"
    # no search words, URLs or listing data in the log
    assert not any("Secret" in line or "Grand" in line or "http" in line for line in lines)


@pytest.mark.asyncio
async def test_the_default_kind_is_a_search() -> None:
    clock = FakeClock()
    pacer = _pacer(clock)
    await pacer.acquire("a")
    pacer.record(RequestOutcome.OK, "a")
    assert pacer.timings[0].kind is RequestKind.SEARCH


def _status(timings: tuple[RequestTiming, ...]) -> RunStatusReport:
    return RunStatusReport(RunStatus.COMPLETE, len(timings), 0, 60, 0, timings=timings)


def test_the_run_status_summarizes_the_pauses() -> None:
    timings = (
        RequestTiming(1, RequestKind.SEARCH, START, None, 1.0, RequestOutcome.OK),
        RequestTiming(2, RequestKind.PAGE, START, 4.0, 1.0, RequestOutcome.OK),
        RequestTiming(3, RequestKind.SEARCH, START, 5.0, 1.0, RequestOutcome.OK),
        RequestTiming(4, RequestKind.COMPARABLES, START, 6.0, 1.0, RequestOutcome.OK),
    )
    summary = _status(timings).pause_summary
    assert summary is not None
    assert (summary.minimum, summary.mean, summary.maximum, summary.count) == (4.0, 5.0, 6.0, 3)


@pytest.mark.parametrize(
    "timings",
    [(), (RequestTiming(1, RequestKind.SEARCH, START, None, 1.0, RequestOutcome.OK),)],
)
def test_no_pause_summary_without_a_second_request(timings: tuple[RequestTiming, ...]) -> None:
    assert _status(timings).pause_summary is None


def test_a_timing_rejects_impossible_values() -> None:
    with pytest.raises(ValueError):
        RequestTiming(0, RequestKind.SEARCH, START, None, 1.0, RequestOutcome.OK)
    with pytest.raises(ValueError):
        RequestTiming(1, RequestKind.SEARCH, START, -1.0, 1.0, RequestOutcome.OK)


def _page(next_page: str | None = None):  # type: ignore[no-untyped-def]
    return make_response(payload=make_payload([make_listing(0)], next_page=next_page))


@pytest.mark.asyncio
async def test_the_client_labels_searches_pages_and_comparables() -> None:
    harness = PlaywrightHarness([[_page(next_page="t2")], [_page()], [_page()]])
    clock = FakeClock()
    pacer = _pacer(clock)
    client = harness.build_client(max_pages=2, pacer=pacer)
    async with client:
        await client.search_with_scope("nintendo switch", 40.4, -3.7, 50)  # search + page
        await client.search_listings("grand theft auto v ps4", 40.4, -3.7, 50)  # comparables
    assert [t.kind for t in pacer.timings] == [
        RequestKind.SEARCH,
        RequestKind.PAGE,
        RequestKind.COMPARABLES,
    ]
    assert all(t.outcome is RequestOutcome.OK for t in pacer.timings)
