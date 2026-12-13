"""ROB-3: the IGDB budget is shared fairly among the lots of a run, it is big enough
for real lots, and running out of it is a warning, not a failure.

Offline: a FAKE provider counts every request (no network). The resolver is the
real MetadataTitleResolver behind a real ScheduledMetadataProvider.
"""

from pathlib import Path
from typing import Any

import pytest

from application.interfaces.game_metadata import MetadataAuthRejected
from application.interfaces.title_resolver import TitleResolutionBudget, TitleResolutionStatus
from domain.entities.detected_game import Platform
from domain.entities.title_candidates import TitleCandidate
from infrastructure.metadata.igdb import IgdbMetadataProvider
from presentation.cli.json_report import build_json_report
from presentation.cli.main import _execution_exit_code
from presentation.cli.terminal_report import render_terminal_report
from tests.integration.test_lot_searches_5_1 import _config, _item, _run
from tests.integration.test_lot_title_resolver import Setup

pytestmark = pytest.mark.integration

S = TitleResolutionStatus


def _titles(
    prefix: str, count: int, platform: Platform = Platform.PS4
) -> tuple[TitleCandidate, ...]:
    return tuple(
        TitleCandidate(f"{prefix} title {n}", platform, f"- {prefix} title {n}")
        for n in range(1, count + 1)
    )


def _requests() -> tuple[tuple[str, tuple[TitleCandidate, ...]], ...]:
    # Three searches (a, b, c) of three lots each, ten unknown titles per lot.
    return tuple(
        (f"{search}{lot}", _titles(f"{search}{lot}", 10)) for search in "abc" for lot in (1, 2, 3)
    )


# --- fair, deterministic scheduling ---------------------------------------------------


@pytest.mark.asyncio
async def test_a_small_budget_is_shared_by_every_lot_of_every_search(tmp_path: Path) -> None:
    s = Setup(tmp_path, budget=TitleResolutionBudget(per_run=9, per_listing=5))
    outcomes = await s.resolver.resolve_listings(_requests())
    # One request of each lot per turn: the nine lots of the three searches get one
    # each; then every lot asks within its share, in order of arrival.
    assert s.provider.calls == [f"{lot} title 1" for lot, _ in _requests()]
    assert [outcome.queries for outcome in outcomes] == [1] * 9
    assert s.resolver.queries_used == 9
    for outcome in outcomes:
        assert [r.status for r in outcome.resolutions[1:]] == [S.DEFERRED] * 9
        assert {r.reason for r in outcome.resolutions[1:]} == {"budget"}


@pytest.mark.asyncio
async def test_the_same_input_asks_the_same_queries_in_the_same_order(tmp_path: Path) -> None:
    calls = []
    for run in ("one", "two"):
        s = Setup(tmp_path / run, budget=TitleResolutionBudget(per_run=14, per_listing=5))
        await s.resolver.resolve_listings(_requests())
        calls.append(list(s.provider.calls))
    assert calls[0] == calls[1]
    assert len(calls[0]) == 14


@pytest.mark.asyncio
async def test_no_lot_goes_over_the_per_listing_maximum(tmp_path: Path) -> None:
    s = Setup(tmp_path, budget=TitleResolutionBudget(per_run=100, per_listing=3))
    requests = (("x", _titles("x", 10)), ("y", _titles("y", 10)))
    outcomes = await s.resolver.resolve_listings(requests)
    assert [outcome.queries for outcome in outcomes] == [3, 3]
    assert s.provider.calls == [
        "x title 1",
        "x title 2",
        "x title 3",
        "y title 1",
        "y title 2",
        "y title 3",
    ]
    for outcome in outcomes:
        assert [r.status for r in outcome.resolutions[3:]] == [S.DEFERRED] * 7


@pytest.mark.asyncio
async def test_the_lot_with_fewer_pending_titles_goes_first(tmp_path: Path) -> None:
    s = Setup(tmp_path, budget=TitleResolutionBudget(per_run=3, per_listing=5))
    # x arrives first with five titles; y has only two: y gets the second turn's
    # request, so y is completed and x gets one (asked in order of arrival).
    requests = (("x", _titles("x", 5)), ("y", _titles("y", 2)))
    outcomes = await s.resolver.resolve_listings(requests)
    assert s.provider.calls == ["x title 1", "y title 1", "y title 2"]
    assert [outcome.queries for outcome in outcomes] == [1, 2]
    assert [r.status for r in outcomes[1].resolutions] == [S.NOT_FOUND, S.NOT_FOUND]
    # Equal counts: the order of arrival decides.
    s2 = Setup(tmp_path / "tie", budget=TitleResolutionBudget(per_run=2, per_listing=5))
    await s2.resolver.resolve_listings((("p", _titles("p", 2)), ("q", _titles("q", 2))))
    assert s2.provider.calls == ["p title 1", "q title 1"]


@pytest.mark.asyncio
async def test_known_and_cached_titles_spend_nothing(tmp_path: Path) -> None:
    s = Setup(tmp_path, budget=TitleResolutionBudget(per_run=1, per_listing=1))
    s.seed("g1", "Known Game", Platform.PS4)
    await s.resolver.resolve_listings((("old", _titles("cached", 1)),))
    s.resolver.begin_run()
    s.provider.calls.clear()
    titles = (
        TitleCandidate("known game", Platform.PS4, "- Known Game"),
        TitleCandidate("cached title 1", Platform.PS4, "- cached title 1"),
        TitleCandidate("brand new", Platform.PS4, "- brand new"),
    )
    (outcome,) = await s.resolver.resolve_listings((("lot", titles),))
    assert s.provider.calls == ["brand new"]
    assert outcome.queries == 1
    assert [r.status for r in outcome.resolutions] == [S.KNOWN, S.NOT_FOUND, S.NOT_FOUND]


@pytest.mark.asyncio
async def test_a_planned_lot_that_is_never_asked_gives_its_share_back(tmp_path: Path) -> None:
    s = Setup(tmp_path, budget=TitleResolutionBudget(per_run=4, per_listing=3))
    s.resolver.allocate((("x", _titles("x", 3)), ("y", _titles("y", 3))))  # shares 2 and 2
    # x turned out not to be a lot (it is never asked): y may use x's share too.
    resolutions = await s.resolver.resolve_titles("y", _titles("y", 3))
    assert s.provider.calls == ["y title 1", "y title 2", "y title 3"]
    assert [r.status for r in resolutions] == [S.NOT_FOUND] * 3


@pytest.mark.asyncio
async def test_the_provider_running_out_is_a_budget_deferral(tmp_path: Path) -> None:
    # The provider's own cap (shared with single listings) runs out first.
    s = Setup(tmp_path, budget=TitleResolutionBudget(per_run=10, per_listing=10), max_queries=2)
    resolutions = await s.resolver.resolve_titles("x", _titles("x", 4))
    assert [(r.status, r.reason) for r in resolutions] == [
        (S.NOT_FOUND, "not_found"),
        (S.NOT_FOUND, "not_found"),
        (S.DEFERRED, "budget"),
        (S.DEFERRED, "budget"),
    ]


@pytest.mark.asyncio
async def test_resolve_titles_of_one_listing_keeps_working(tmp_path: Path) -> None:
    s = Setup(tmp_path, budget=TitleResolutionBudget(per_run=2, per_listing=2))
    results = await s.resolve("one", "two", "three")
    assert [r.status for r in results] == [S.NOT_FOUND, S.NOT_FOUND, S.DEFERRED]


# --- configuration ----------------------------------------------------------------------


def _metadata(tmp_path: Path, **values: int) -> Any:
    config = _config(tmp_path, (("lote juegos ps4", "PS4"),), metadata=True)
    path = tmp_path / "config.toml"
    text = path.read_text(encoding="utf-8")
    for name, value in values.items():
        text = text.replace(f"\n{name} = ", f"\n{name} = {value}\n#{name} = ")
    path.write_text(text, encoding="utf-8")
    from presentation.cli.config_loader import load_app_config

    del config
    return load_app_config(path)


def test_the_new_defaults_give_room_for_real_lots(tmp_path: Path) -> None:
    from presentation.cli.config import MetadataConfig

    defaults = MetadataConfig()
    assert (defaults.lot_titles_per_run, defaults.lot_titles_per_listing) == (150, 25)
    assert TitleResolutionBudget() == TitleResolutionBudget(per_run=150, per_listing=25)


@pytest.mark.parametrize(
    "values",
    [
        {"lot_titles_per_run": 0},
        {"lot_titles_per_run": 301},
        {"lot_titles_per_listing": 0},
        {"lot_titles_per_listing": 51},
        {"lot_titles_per_run": 10, "lot_titles_per_listing": 11},
    ],
)
def test_the_lot_title_budgets_have_a_floor_and_a_ceiling(
    tmp_path: Path, values: dict[str, int]
) -> None:
    from presentation.cli.config_loader import AppConfigLoadError as ConfigError

    with pytest.raises(ConfigError):
        _metadata(tmp_path, **values)


def test_the_ceilings_themselves_are_accepted(tmp_path: Path) -> None:
    config = _metadata(tmp_path, lot_titles_per_run=300, lot_titles_per_listing=50)
    assert (config.metadata.lot_titles_per_run, config.metadata.lot_titles_per_listing) == (300, 50)


# --- the run: exit code, warning, per-search report ------------------------------------


def _offline_igdb(monkeypatch: pytest.MonkeyPatch, error: Exception | None = None) -> list[str]:
    # Placeholder values (not credentials) only switch the resolvers on; the provider
    # is replaced, so nothing can reach the network.
    monkeypatch.setenv("IGDB_CLIENT_ID", "test-placeholder-id")
    monkeypatch.setenv("IGDB_CLIENT_SECRET", "test-placeholder-secret")
    calls: list[str] = []

    async def offline_search(self: object, name: str) -> tuple[()]:
        calls.append(name)
        if error is not None:
            raise error
        return ()

    monkeypatch.setattr(IgdbMetadataProvider, "search", offline_search)
    return calls


def _lot(listing_id: str, titles: int, prefix: str) -> dict[str, Any]:
    item = _item(listing_id, f"Lote {titles} juegos PS4")
    item["description"] = "\n".join(f"- {prefix} Zyxqv {n}" for n in range(1, titles + 1))
    return item


@pytest.mark.asyncio
async def test_running_out_of_igdb_budget_is_a_warning_with_exit_code_0(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = _offline_igdb(monkeypatch)
    config = _metadata(tmp_path, lot_titles_per_run=4, lot_titles_per_listing=4)
    answers = {"lote juegos ps4": [_lot("lot-a", 6, "Alfa"), _lot("lot-b", 6, "Beta")]}
    generation, execution, _ = await _run(config, answers)
    assert len(calls) == 4
    assert execution.run_status is not None and not execution.run_status.partial
    assert execution.metadata_budget_deferred == 8
    assert _execution_exit_code(execution) == 0
    report = build_json_report(generation, execution)
    assert report["warnings"] == ["8 titulos aplazados por presupuesto de IGDB"]
    assert "8 titulos aplazados por presupuesto de IGDB" in render_terminal_report(
        generation, execution
    )


@pytest.mark.asyncio
async def test_single_listings_running_out_of_igdb_budget_is_a_warning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # P-2's exit code 1: the provider cap ran out on a single listing. Now a warning.
    calls = _offline_igdb(monkeypatch)
    config = _metadata(
        tmp_path, max_queries_per_scan=1, lot_titles_per_run=1, lot_titles_per_listing=1
    )
    singles = [_item(f"single-{n}", f"Zyxqv Saga Definitiva {n} PS4") for n in range(1, 5)]
    _, execution, _ = await _run(config, {"lote juegos ps4": singles})
    assert len(calls) == 2  # the provider cap: 1 for single listings + 1 for lot titles
    assert execution.routing_failures == ()
    assert execution.metadata_budget_deferred >= 1
    assert _execution_exit_code(execution) == 0


@pytest.mark.asyncio
async def test_rejected_credentials_keep_their_exit_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _offline_igdb(monkeypatch, MetadataAuthRejected("IGDB rejected the credentials"))
    config = _metadata(tmp_path)
    answers = {"lote juegos ps4": [_item("single", "Zyxqv Saga Definitiva PS4")]}
    _, execution, _ = await _run(config, answers)
    assert execution.routing_failures
    assert _execution_exit_code(execution) == 1


@pytest.mark.asyncio
async def test_each_search_reports_its_igdb_use(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _offline_igdb(monkeypatch)
    config = _metadata(tmp_path, lot_titles_per_run=5, lot_titles_per_listing=5)
    path = tmp_path / "config.toml"
    text = path.read_text(encoding="utf-8").replace(
        '[[search.lot_searches]]\ntext = "lote juegos ps4"',
        '[[search.lot_searches]]\ntext = "lote juegos ps3"\npages = 1\n\n'
        '[[search.lot_searches]]\ntext = "lote juegos ps4"',
    )
    path.write_text(text, encoding="utf-8")
    from presentation.cli.config_loader import load_app_config

    config = load_app_config(path)
    answers = {
        "lote juegos ps3": [_lot("lot-p3", 4, "Gamma")],
        "lote juegos ps4": [_lot("lot-p4", 4, "Delta")],
    }
    generation, execution, _ = await _run(config, answers)
    report = build_json_report(generation, execution)
    igdb = {s["text"]: s["igdb"] for s in report["searches"]["searches"]}
    assert igdb["lote juegos ps3"] == {
        "queries": 3,
        "learned": 0,
        "linked": 0,
        "not_found": 3,
        "deferred": 1,
    }
    assert igdb["lote juegos ps4"] == {
        "queries": 2,
        "learned": 0,
        "linked": 0,
        "not_found": 2,
        "deferred": 2,
    }


def test_the_provider_budget_leaves_room_for_single_listings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from infrastructure.marketplaces.request_pacer import RequestPacer
    from presentation.cli.composition import build_operational_runtime
    from tests.integration.test_lot_searches_5_1 import _Market
    from tests.unit.test_request_pacer_rob1 import FakeClock

    _offline_igdb(monkeypatch)
    config = _metadata(tmp_path)
    clock = FakeClock()
    pacer = RequestPacer(4.0, 0.0, 60, clock=clock, sleeper=clock.sleep)
    runtime = build_operational_runtime(config, _Market({}, pacer), pacer)
    resolver = runtime.search_orchestrator.title_resolver
    assert resolver is not None
    expected = config.metadata.max_queries_per_scan + config.metadata.lot_titles_per_run
    assert resolver.provider.max_queries == expected  # type: ignore[attr-defined]
