"""ROB-1: a block stops the whole run; the report says it is partial and the exit
code is not 0. Offline: a paced fake marketplace with programmed answers."""

from collections.abc import Mapping, Sequence
from copy import deepcopy
from typing import Any

import pytest

import presentation.cli.main as cli_main
from application.interfaces.search_orchestrator import SearchPlan
from application.interfaces.search_plan_generator import SearchPlanGenerationResult
from application.use_cases.default_lot_opportunity_scanner import DefaultLotOpportunityScanner
from application.use_cases.default_opportunity_scanner import DefaultOpportunityScanner
from application.use_cases.default_search_orchestrator import DefaultSearchOrchestrator
from domain.entities.request_run import RequestOutcome, RunStatus
from domain.entities.resale_economics import ResaleEconomicPolicy
from domain.entities.search_coverage import MarketplaceSearchFailure
from domain.interfaces.marketplace_search import IMarketplaceSearch
from infrastructure.analyzers.default_lot_opportunity_analyzer import (
    DefaultLotOpportunityAnalyzer,
)
from infrastructure.catalogs.packaged_game_catalog import PackagedGameCatalog
from infrastructure.classifiers.rule_based_candidate_eligibility_policy import (
    RuleBasedCandidateEligibilityPolicy,
)
from infrastructure.collectors.wallapop_price_collector import WallapopPriceCollector
from infrastructure.dataset_builders.default_price_dataset_builder import (
    DefaultPriceDatasetBuilder,
)
from infrastructure.detectors.default_arbitrage_opportunity_detector import (
    DefaultArbitrageOpportunityDetector,
)
from infrastructure.detectors.fuzzy_game_detector import FuzzyGameDetector
from infrastructure.estimators.default_market_price_estimator import (
    DefaultMarketPriceEstimator,
)
from infrastructure.filters.rule_based_comparable_filter import RuleBasedComparableFilter
from infrastructure.marketplaces.request_pacer import RequestPacer
from infrastructure.marketplaces.wallapop.adapter import WallapopCandidateSearchAdapter
from infrastructure.outliers.default_outlier_removal import DefaultOutlierRemoval
from infrastructure.rankers.default_opportunity_ranker import DefaultOpportunityRanker
from infrastructure.statistics.default_price_statistics import DefaultPriceStatistics
from presentation.cli.json_report import build_json_report
from presentation.cli.terminal_report import render_terminal_report
from tests.integration.test_search_orchestrator_pipeline import (
    _gta_comparables,
    _query,
    _raw_listing,
    _rdr2_comparables,
)
from tests.unit.test_request_pacer_rob1 import FakeClock

pytestmark = pytest.mark.integration

Answer = Sequence[dict[str, Any]] | RequestOutcome


class _ProgrammedFailure(MarketplaceSearchFailure):
    pass


class _PacedFakeMarketplace(IMarketplaceSearch):
    """Keeps the client's contract: acquire, request, then record one outcome."""

    def __init__(self, pacer: RequestPacer, answers: Mapping[str, Answer]) -> None:
        self.pacer = pacer
        self.answers = dict(answers)
        self.performed: list[str] = []

    async def search_listings(
        self, keywords: str, latitude: float, longitude: float, max_results: int
    ) -> list[dict[str, Any]]:
        del latitude, longitude, max_results
        await self.pacer.acquire(keywords)
        self.performed.append(keywords)
        answer = self.answers.get(keywords.casefold(), ())
        if isinstance(answer, RequestOutcome):
            self.pacer.record(answer, keywords, "programmed")
            raise _ProgrammedFailure(answer.value)
        self.pacer.record(RequestOutcome.OK, keywords)
        return deepcopy(list(answer))


def _lot(listing_id: str) -> dict[str, Any]:
    return _raw_listing(
        listing_id, "Lote GTA V y RDR2 PS4", "10.00", description="Dos videojuegos completos"
    )


def _run(answers: Mapping[str, Answer], *, max_requests: int = 100):  # type: ignore[no-untyped-def]
    clock = FakeClock()
    pacer = RequestPacer(4.0, 0.0, max_requests, clock=clock, sleeper=clock.sleep)
    marketplace = _PacedFakeMarketplace(pacer, answers)
    catalog = PackagedGameCatalog()
    detector = FuzzyGameDetector(catalog)
    collector = WallapopPriceCollector(
        marketplace, FuzzyGameDetector(catalog), RuleBasedComparableFilter()
    )
    policy = ResaleEconomicPolicy.neutral()
    common: dict[str, Any] = {
        "game_detector": detector,
        "price_collector": collector,
        "dataset_builder": DefaultPriceDatasetBuilder(),
        "statistics": DefaultPriceStatistics(),
        "outlier_removal": DefaultOutlierRemoval(),
        "market_estimator": DefaultMarketPriceEstimator(),
    }
    orchestrator = DefaultSearchOrchestrator(
        candidate_search=WallapopCandidateSearchAdapter(marketplace),
        game_detector=detector,
        candidate_eligibility_policy=RuleBasedCandidateEligibilityPolicy(),
        opportunity_scanner=DefaultOpportunityScanner(
            **common,
            arbitrage_detector=DefaultArbitrageOpportunityDetector(policy),
            opportunity_ranker=DefaultOpportunityRanker(),
        ),
        lot_opportunity_scanner=DefaultLotOpportunityScanner(
            **common, lot_analyzer=DefaultLotOpportunityAnalyzer(policy)
        ),
        request_pacer=pacer,
    )
    return orchestrator, marketplace, pacer, clock


PLAN = SearchPlan(tuple(_query(f"q{n}") for n in range(1, 6)))
COMPARABLES = {
    "grand theft auto v ps4": _gta_comparables(),
    "red dead redemption 2 ps4": _rdr2_comparables(),
}


def _generation() -> SearchPlanGenerationResult:
    return SearchPlanGenerationResult(PLAN, 5, 5, 0)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "signal",
    [RequestOutcome.BLOCKED_HTTP, RequestOutcome.BLOCKED_CHALLENGE, RequestOutcome.NO_RESPONSE],
)
async def test_a_block_on_search_3_of_5_stops_everything(signal: RequestOutcome) -> None:
    orchestrator, marketplace, pacer, _ = _run(
        {"q1": [_lot("lot-1")], "q2": [_lot("lot-2")], "q3": signal, **COMPARABLES}
    )
    result = await orchestrator.execute(PLAN)
    assert marketplace.performed == ["q1", "q2", "q3"]  # 0 requests after the block
    status = result.run_status
    assert status is not None
    assert status.status is RunStatus.STOPPED_BLOCKED
    assert (status.outcome, status.stopped_at_search) == (signal, "q3")
    assert (status.requests_made, status.searches_not_run) == (3, 2)
    assert status.requests_refused >= 1  # the comparables of lots 1-2 were refused
    assert status.partial
    assert [lot.listing.listing_id for lot in result.lot_results] == ["lot-1", "lot-2"]
    assert result.executed_queries == 3

    terminal = render_terminal_report(_generation(), result)
    assert terminal.splitlines()[1] == "INFORME PARCIAL"
    assert "Run status: STOPPED_BLOCKED" in terminal
    assert f"Stop signal: {signal.value.upper()}" in terminal
    assert "Stopped at search: q3" in terminal
    assert "1. [PARCIAL] Lote GTA V y RDR2 PS4" in terminal
    assert "2. [PARCIAL] Lote GTA V y RDR2 PS4" in terminal

    report = build_json_report(_generation(), result)
    run = report["run_status"]
    assert isinstance(run, dict)
    assert run["status"] == "STOPPED_BLOCKED" and run["partial"] is True
    assert run["stopped_at_search"] == "q3" and run["stop_signal"] == signal.value.upper()
    assert (run["requests_made"], run["searches_not_run"]) == (3, 2)
    lots = report["lot_results"]
    assert isinstance(lots, list) and all(lot["partial"] is True for lot in lots)  # type: ignore[index]

    assert cli_main._execution_exit_code(result) == cli_main.EXIT_STOPPED_BLOCKED == 9


@pytest.mark.asyncio
async def test_a_block_on_the_first_request_leaves_nothing_but_the_status() -> None:
    orchestrator, marketplace, _, _ = _run({"q1": RequestOutcome.BLOCKED_HTTP})
    result = await orchestrator.execute(PLAN)
    assert marketplace.performed == ["q1"]
    assert result.run_status is not None and result.run_status.searches_not_run == 4
    assert result.lot_results == ()


@pytest.mark.asyncio
async def test_a_block_on_the_last_search_still_marks_the_report_partial() -> None:
    answers: dict[str, Answer] = {f"q{n}": [] for n in range(1, 5)}
    answers["q5"] = RequestOutcome.BLOCKED_CHALLENGE
    orchestrator, marketplace, _, _ = _run(answers)
    result = await orchestrator.execute(PLAN)
    assert marketplace.performed == ["q1", "q2", "q3", "q4", "q5"]
    assert result.run_status is not None
    assert result.run_status.status is RunStatus.STOPPED_BLOCKED
    assert result.run_status.searches_not_run == 0
    assert "INFORME PARCIAL" in render_terminal_report(_generation(), result)


@pytest.mark.asyncio
async def test_an_error_stops_the_run_with_its_own_status_and_exit_code() -> None:
    orchestrator, marketplace, _, _ = _run({"q2": RequestOutcome.ERROR})
    result = await orchestrator.execute(PLAN)
    assert marketplace.performed == ["q1", "q2"]
    assert result.run_status is not None and result.run_status.status is RunStatus.STOPPED_ERROR
    assert cli_main._execution_exit_code(result) == cli_main.EXIT_STOPPED_ERROR == 11


@pytest.mark.asyncio
async def test_zero_items_everywhere_is_a_complete_run() -> None:
    orchestrator, marketplace, _, clock = _run({})
    result = await orchestrator.execute(PLAN)
    assert marketplace.performed == ["q1", "q2", "q3", "q4", "q5"]
    assert result.run_status is not None
    assert result.run_status.status is RunStatus.COMPLETE and not result.run_status.partial
    assert clock.sleeps == [4.0] * 4  # a pause between different searches, not only pages
    terminal = render_terminal_report(_generation(), result)
    assert "INFORME PARCIAL" not in terminal and "Run status: COMPLETE" in terminal
    assert cli_main._execution_exit_code(result) == 0


@pytest.mark.asyncio
async def test_the_budget_stops_cleanly() -> None:
    orchestrator, marketplace, _, _ = _run({}, max_requests=2)
    result = await orchestrator.execute(PLAN)
    assert marketplace.performed == ["q1", "q2"]
    status = result.run_status
    assert status is not None
    assert (status.status, status.outcome, status.stopped_at_search) == (
        RunStatus.STOPPED_BUDGET,
        None,
        "q3",
    )
    assert (status.requests_made, status.searches_not_run, status.request_budget) == (2, 2, 2)
    assert "INFORME PARCIAL" in render_terminal_report(_generation(), result)
    assert cli_main._execution_exit_code(result) == cli_main.EXIT_STOPPED_BUDGET == 10


@pytest.mark.asyncio
async def test_a_budget_reached_during_the_comparables_is_also_partial() -> None:
    orchestrator, marketplace, _, _ = _run({"q1": [_lot("lot-1")], **COMPARABLES}, max_requests=6)
    result = await orchestrator.execute(PLAN)
    assert [s.casefold() for s in marketplace.performed] == [
        "q1",
        "q2",
        "q3",
        "q4",
        "q5",
        "grand theft auto v ps4",
    ]
    assert result.run_status is not None
    assert result.run_status.status is RunStatus.STOPPED_BUDGET
    assert result.run_status.searches_not_run == 0
    assert result.run_status.partial


def test_without_a_pacer_the_reports_do_not_change() -> None:
    from tests.unit.test_cli_main import _execution

    execution = _execution()
    assert execution.run_status is None
    assert "run_status" not in build_json_report(_generation(), execution)
    assert "Run status" not in render_terminal_report(_generation(), execution)
