"""ROB-1: every Wallapop request goes through the pacer; each answer is classified;
a block signal stops the run with no more requests and no retry."""

import ast
import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import pytest

import infrastructure.marketplaces.wallapop.playwright_client as client_module
from domain.entities.request_run import (
    RequestKind,
    RequestOutcome,
    RequestRefusedError,
    RunStatus,
)
from infrastructure.marketplaces.request_pacer import RequestPacer
from tests.unit.test_request_pacer_rob1 import FakeClock
from tests.unit.test_wallapop_playwright_client import (
    PlaywrightHarness,
    make_listing,
    make_payload,
    make_response,
)

pytestmark = pytest.mark.unit

SRC = Path(__file__).resolve().parents[2] / "src"
CLIENT_FILE = SRC / "infrastructure" / "marketplaces" / "wallapop" / "playwright_client.py"


class CountingPacer(RequestPacer):
    """A real pacer (fake clock) that logs the order of acquire calls and requests."""

    def __init__(self, harness: PlaywrightHarness, clock: FakeClock, **kwargs: int) -> None:
        super().__init__(
            4.0, 0.0, kwargs.get("max_requests", 100), clock=clock, sleeper=clock.sleep
        )
        self.log: list[str] = []
        for name in ("goto", "evaluate"):
            original = getattr(harness.page, name)

            async def logged(
                *args: object, _original: AsyncMock = original, _name: str = name, **kw: object
            ) -> object:
                self.log.append(_name)
                return await _original(*args, **kw)

            setattr(harness.page, name, AsyncMock(side_effect=logged))

    async def acquire(self, search: str, kind: RequestKind = RequestKind.SEARCH) -> None:
        self.log.append("acquire")
        await super().acquire(search, kind)


def page(items: int = 1, next_page: str | None = None) -> Mock:
    return make_response(
        payload=make_payload([make_listing(i) for i in range(items)], next_page=next_page)
    )


@pytest.mark.asyncio
async def test_every_navigation_and_every_page_waits_for_the_pacer() -> None:
    harness = PlaywrightHarness([[page(next_page="t2")], [page()], [page()]])
    clock = FakeClock()
    pacer = CountingPacer(harness, clock)
    client = harness.build_client(max_pages=2, pacer=pacer)
    async with client:
        await client.search_listings("gta v ps4", 40.4, -3.7, 50)  # two pages
        await client.search_listings("rdr2 ps4", 40.4, -3.7, 50)  # another search
    assert pacer.log == ["acquire", "goto", "acquire", "evaluate", "acquire", "goto"]
    assert pacer.requests_made == 3
    # first request free; then one pause before the page and one between searches
    assert clock.sleeps == [4.0, 4.0]
    assert harness.sleeps == []  # the client itself never sleeps: no double pause


@pytest.mark.asyncio
async def test_the_client_has_no_own_sleep_between_pages(monkeypatch: pytest.MonkeyPatch) -> None:
    async def forbidden(_seconds: float) -> None:
        raise AssertionError("the client must not sleep by itself")

    monkeypatch.setattr(client_module.asyncio, "sleep", forbidden)
    harness = PlaywrightHarness([[page(next_page="t2")], [page()]])
    client = harness.build_client(max_pages=2)
    async with client:
        assert len(await client.search_listings("gta v ps4", 40.4, -3.7, 50)) == 1


@pytest.mark.asyncio
async def test_zero_items_is_ok_and_the_run_goes_on() -> None:
    harness = PlaywrightHarness([[page(items=0)], [page(items=1)]])
    pacer = RequestPacer(2.0, 0.0, 10, clock=FakeClock(), sleeper=FakeClock().sleep)
    client = harness.build_client(pacer=pacer)
    async with client:
        assert await client.search_listings("nothing", 40.4, -3.7, 5) == []
        assert len(await client.search_listings("gta", 40.4, -3.7, 5)) == 1
    assert pacer.stop is None and pacer.requests_made == 2


async def _blocked_run(harness: PlaywrightHarness, timeout_ms: float = 100) -> RequestPacer:
    """First search fails as programmed; the second must not reach the browser."""
    clock = FakeClock()
    pacer = RequestPacer(2.0, 0.0, 10, clock=clock, sleeper=clock.sleep)
    client = harness.build_client(pacer=pacer, timeout_ms=timeout_ms)
    async with client:
        with pytest.raises(Exception) as first:
            await client.search_listings("blocked", 40.4, -3.7, 5)
        assert not isinstance(first.value, RequestRefusedError)
        gotos = harness.page.goto.await_count
        with pytest.raises(RequestRefusedError):
            await client.search_listings("after", 40.4, -3.7, 5)
        assert harness.page.goto.await_count == gotos  # no request after the stop
    assert pacer.requests_made == 1 and pacer.requests_refused == 1
    return pacer


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [403, 429])
async def test_403_or_429_from_the_search_api_is_a_block(status: int) -> None:
    pacer = await _blocked_run(PlaywrightHarness([[make_response(status=status)]]))
    assert pacer.stop is not None
    assert (pacer.stop.status, pacer.stop.outcome) == (
        RunStatus.STOPPED_BLOCKED,
        RequestOutcome.BLOCKED_HTTP,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [403, 429])
async def test_403_or_429_on_the_page_navigation_is_a_block(status: int) -> None:
    harness = PlaywrightHarness([[page()]])
    navigation = Mock()
    navigation.status = status
    harness.page.goto = AsyncMock(return_value=navigation)
    pacer = await _blocked_run(harness)
    assert pacer.stop is not None and pacer.stop.outcome is RequestOutcome.BLOCKED_HTTP


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("url", "title", "frames"),
    [
        ("https://es.wallapop.com/captcha?x=1", "Wallapop", []),
        ("https://es.wallapop.com/app/search", "Just a moment...", []),
        ("https://es.wallapop.com/app/search", "Attention Required! | Cloudflare", []),
        ("https://es.wallapop.com/app/search", "Access denied", []),
        (
            "https://es.wallapop.com/app/search",
            "Wallapop",
            ["https://geo.captcha-delivery.com/captcha/?initialCid=x"],
        ),
        ("https://es.wallapop.com/cdn-cgi/challenge-platform/h/b", "Wallapop", []),
    ],
)
async def test_a_challenge_page_is_a_block(url: str, title: str, frames: list[str]) -> None:
    harness = PlaywrightHarness([[page()]])
    harness.page.url = url
    harness.page.title = AsyncMock(return_value=title)
    harness.page.frames = [Mock(url=frame) for frame in frames]
    pacer = await _blocked_run(harness)
    assert pacer.stop is not None
    assert (pacer.stop.status, pacer.stop.outcome) == (
        RunStatus.STOPPED_BLOCKED,
        RequestOutcome.BLOCKED_CHALLENGE,
    )
    # the detail names the signal (host and path, or the title marker), nothing more
    assert "challenge page (" in pacer.stop.detail
    assert "?" not in pacer.stop.detail and "initialcid" not in pacer.stop.detail


@pytest.mark.asyncio
async def test_no_json_within_the_timeout_is_no_response_never_zero_results() -> None:
    pacer = await _blocked_run(PlaywrightHarness([[]]), timeout_ms=10)
    assert pacer.stop is not None
    assert (pacer.stop.status, pacer.stop.outcome) == (
        RunStatus.STOPPED_BLOCKED,
        RequestOutcome.NO_RESPONSE,
    )


@pytest.mark.asyncio
async def test_a_challenge_seen_when_the_json_never_comes_is_a_challenge() -> None:
    harness = PlaywrightHarness([[]])
    titles = iter(["Wallapop", "Just a moment..."])  # after navigation, then at timeout
    harness.page.title = AsyncMock(side_effect=lambda: next(titles))
    pacer = await _blocked_run(harness, timeout_ms=10)
    assert pacer.stop is not None and pacer.stop.outcome is RequestOutcome.BLOCKED_CHALLENGE


@pytest.mark.asyncio
async def test_the_second_page_not_arriving_stops_the_run() -> None:
    harness = PlaywrightHarness([[page(next_page="t2")], []])
    clock = FakeClock()
    pacer = RequestPacer(2.0, 0.0, 10, clock=clock, sleeper=clock.sleep)
    client = harness.build_client(max_pages=2, pacer=pacer, timeout_ms=10)
    async with client:
        with pytest.raises(client_module.WallapopSearchTimeoutError):
            await client.search_listings("gta", 40.4, -3.7, 50)
    assert pacer.requests_made == 2
    assert pacer.stop is not None and pacer.stop.outcome is RequestOutcome.NO_RESPONSE


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "response",
    [
        make_response(status=500),
        make_response(json_error=ValueError("html instead of json")),
        make_response(payload={"data": {}}),
    ],
)
async def test_other_failures_are_errors_and_also_stop(response: Mock) -> None:
    pacer = await _blocked_run(PlaywrightHarness([[response]]))
    assert pacer.stop is not None
    assert (pacer.stop.status, pacer.stop.outcome) == (
        RunStatus.STOPPED_ERROR,
        RequestOutcome.ERROR,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [404, 500, 503])
async def test_another_failing_status_on_the_navigation_is_an_error(status: int) -> None:
    harness = PlaywrightHarness([[page()]])
    navigation = Mock()
    navigation.status = status
    harness.page.goto = AsyncMock(return_value=navigation)
    pacer = await _blocked_run(harness)
    assert pacer.stop is not None
    assert (pacer.stop.status, pacer.stop.outcome) == (
        RunStatus.STOPPED_ERROR,
        RequestOutcome.ERROR,
    )


@pytest.mark.asyncio
async def test_the_searched_words_in_the_title_are_not_a_challenge() -> None:
    harness = PlaywrightHarness([[page()]])
    harness.page.title = AsyncMock(return_value="access denied ps4 | Wallapop")
    clock = FakeClock()
    pacer = RequestPacer(2.0, 0.0, 10, clock=clock, sleeper=clock.sleep)
    client = harness.build_client(pacer=pacer)
    async with client:
        assert len(await client.search_listings("Access Denied PS4", 40.4, -3.7, 5)) == 1
    assert pacer.stop is None


@pytest.mark.asyncio
async def test_a_browser_exception_during_navigation_is_an_error_and_stops() -> None:
    harness = PlaywrightHarness()
    harness.page.goto = AsyncMock(side_effect=RuntimeError("net::ERR_CONNECTION_RESET"))
    pacer = await _blocked_run(harness)
    assert pacer.stop is not None and pacer.stop.outcome is RequestOutcome.ERROR


@pytest.mark.asyncio
async def test_a_refused_request_never_opens_the_browser_page() -> None:
    harness = PlaywrightHarness([[page()]])
    clock = FakeClock()
    pacer = RequestPacer(2.0, 0.0, 1, clock=clock, sleeper=clock.sleep)
    client = harness.build_client(pacer=pacer)
    async with client:
        await client.search_listings("one", 40.4, -3.7, 5)
        with pytest.raises(RequestRefusedError):
            await client.search_listings("two", 40.4, -3.7, 5)
    assert harness.page.goto.await_count == 1
    assert pacer.stop is not None and pacer.stop.status is RunStatus.STOPPED_BUDGET


def test_the_client_cannot_be_built_without_a_pacer() -> None:
    with pytest.raises(TypeError):
        client_module.WallapopPlaywrightClient()  # type: ignore[call-arg]


# --- static guarantees: no path reaches Wallapop without the pacer ---------------

_REQUESTING_METHODS = {
    "goto",
    "evaluate",
    "reload",
    "go_back",
    "go_forward",
    "click",
    "fill",
    "press",
    "set_content",
    "request",
    "fetch",
    "route",
    "expect_response",
    "wait_for_url",
}


def test_every_browser_request_in_the_client_goes_through_send() -> None:
    tree = ast.parse(CLIENT_FILE.read_text(encoding="utf-8"))
    parents: dict[ast.AST, ast.AST] = {
        child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)
    }
    offenders = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Attribute) and node.attr in _REQUESTING_METHODS):
            continue
        ancestor = parents.get(node)
        inside_send = False
        while ancestor is not None:
            if (
                isinstance(ancestor, ast.Call)
                and isinstance(ancestor.func, ast.Attribute)
                and ancestor.func.attr == "_send"
            ):
                inside_send = True
                break
            ancestor = parents.get(ancestor)
        if not inside_send:
            offenders.append((node.attr, node.lineno))
    assert offenders == []
    send = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.AsyncFunctionDef) and node.name == "_send"
    )
    first = send.body[0]
    if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
        first = send.body[1]  # docstring
    # ROB-2: the request kind rides along for the log; the gate is the same.
    assert ast.unparse(first) == "await self._pacer.acquire(search, kind)"


def test_only_the_paced_client_and_the_unused_legacy_one_talk_to_wallapop() -> None:
    network = (
        "import httpx",
        "from httpx",
        "import aiohttp",
        "import requests",
        "from playwright",
        "import urllib.request",
        "import socket",
    )
    talking = sorted(
        str(path.relative_to(SRC)).replace("\\", "/")
        for path in SRC.rglob("*.py")
        if "wallapop" in (text := path.read_text(encoding="utf-8")).lower()
        and any(marker in text for marker in network)
    )
    assert talking == [
        "infrastructure/marketplaces/wallapop/client.py",
        "infrastructure/marketplaces/wallapop/playwright_client.py",
    ]
    legacy_users = sorted(
        str(path.relative_to(SRC)).replace("\\", "/")
        for path in SRC.rglob("*.py")
        if path.name != "client.py"
        and "WallapopClient(" in path.read_text(encoding="utf-8")
        or "wallapop.client import" in path.read_text(encoding="utf-8")
    )
    assert legacy_users == []  # the legacy HTTP client is never composed


def test_the_runtime_builds_the_client_with_its_pacer() -> None:
    import inspect

    import presentation.cli.composition as composition

    source = inspect.getsource(composition.open_operational_runtime)
    assert "pacer=" in source and "request_delay=" not in source
    assert asyncio.iscoroutinefunction(client_module.WallapopPlaywrightClient._send)
