"""3B-3: the orchestrator resolves the unknown titles of a lot BEFORE the policy.

Detector, policy, scanners and resolvers are doubles; extract_title_candidates and
is_lot_title are the real (pure) domain functions. Flow per lot listing: detect ->
title candidates -> resolve_titles -> (refresh + ONE new detection) -> classify ONCE.
"""

import logging
from datetime import UTC, datetime
from decimal import Decimal
from unittest.mock import AsyncMock, Mock

import pytest

from application.interfaces.candidate_search import (
    CandidateSearchResult,
    ICandidateSearch,
    SearchQuery,
)
from application.interfaces.game_metadata import IUnknownGameResolver
from application.interfaces.lot_opportunity_scanner import ILotOpportunityScanner
from application.interfaces.opportunity_scanner import IOpportunityScanner, ScanResult
from application.interfaces.search_orchestrator import (
    CandidateRoutingFailureKind,
    SearchPlan,
    TitleResolutionSummary,
)
from application.interfaces.title_resolver import (
    ITitleResolver,
    TitleResolution,
    TitleResolutionBudget,
    TitleResolutionStatus,
)
from application.use_cases.default_search_orchestrator import DefaultSearchOrchestrator
from domain.entities.candidate_classification import (
    CandidateClassification,
    CandidateClassificationReason,
    CandidateDisposition,
)
from domain.entities.candidate_listing import CandidateListing
from domain.entities.detected_game import DetectedGame, DetectionMethod, Platform
from domain.entities.game_catalog_entry import GameCatalogEntry
from domain.entities.game_record import ReleaseIdentity
from domain.entities.title_candidates import TitleCandidate, is_lot_title
from domain.interfaces.candidate_eligibility_policy import ICandidateEligibilityPolicy
from domain.interfaces.game_detector import IGameDetector

S = TitleResolutionStatus
QUERY = SearchQuery("lote ps4", 40.4168, -3.7038, 20)
NOTICE = "IGDB no disponible: sin credenciales; los juegos desconocidos no se aprenden"
LOT_DESCRIPTION = "Vendo lote de 3 juegos de PS4:\n- GTA V\n- Rayman Legends\n- Zyxqv Saga"


def listing(identifier: str, title: str, description: str = "") -> CandidateListing:
    return CandidateListing(identifier, title, description, Decimal("30"), "EUR", "")


def game(name: str, release: str | None = None, matched: str | None = None) -> DetectedGame:
    identity = ReleaseIdentity(f"g-{release}", f"r-{release}", Platform.PS4) if release else None
    return DetectedGame(
        name, matched or name, Platform.PS4, 1.0, DetectionMethod.EXACT_MATCH, identity
    )


GTA = game("Grand Theft Auto V", "gta", matched="GTA V")  # as the detector reports it
RAYMAN = game("Rayman Legends", "rayman")
LOT = listing("lot-1", "Lote 3 juegos PS4", LOT_DESCRIPTION)
RAYMAN_ENTRY = GameCatalogEntry("Rayman Legends", Platform.PS4, (), RAYMAN.release_identity)


def resolution(title: str, status: TitleResolutionStatus, reason: str = "") -> TitleResolution:
    entry = RAYMAN_ENTRY if status in (S.LEARNED, S.KNOWN) else None
    return TitleResolution(title, Platform.PS4, status, reason or status.value, entry)


class FakeTitleResolver(ITitleResolver):
    """Answers by title; records every call."""

    def __init__(self, answers: dict[str, TitleResolution] | None = None) -> None:
        self.answers = answers or {}
        self.calls: list[tuple[str, tuple[TitleCandidate, ...]]] = []
        self.runs = 0
        self.budget = TitleResolutionBudget(per_run=20, per_listing=15)
        self.spent = 0

    @property
    def queries_used(self) -> int:
        return self.spent

    def begin_run(self) -> None:
        self.runs += 1
        self.spent = 0

    async def resolve_titles(
        self, listing_id: str, candidates: tuple[TitleCandidate, ...]
    ) -> tuple[TitleResolution, ...]:
        self.calls.append((listing_id, candidates))
        self.spent += len(candidates)
        return tuple(
            self.answers.get(
                c.title, TitleResolution(c.title, c.platform, S.NOT_FOUND, "not_found")
            )
            for c in candidates
        )


def classify(listing: CandidateListing, games: tuple[DetectedGame, ...]) -> CandidateClassification:
    if len(games) >= 2:
        return CandidateClassification(
            CandidateDisposition.ELIGIBLE_LOT,
            CandidateClassificationReason.ELIGIBLE_MULTI_GAME_LOT,
            games,
        )
    if len(games) == 1 and not is_lot_title(listing.title):
        return CandidateClassification(
            CandidateDisposition.ELIGIBLE_INDIVIDUAL,
            CandidateClassificationReason.ELIGIBLE_SINGLE_GAME,
            games,
        )
    if not games:
        return CandidateClassification(
            CandidateDisposition.IGNORED, CandidateClassificationReason.NO_INCLUDED_GAME, ()
        )
    return CandidateClassification(
        CandidateDisposition.AMBIGUOUS, CandidateClassificationReason.UNRESOLVED_SALE_TERMS, ()
    )


class Built:
    def __init__(
        self,
        listings: tuple[CandidateListing, ...],
        detections: list[list[DetectedGame]],
        title_resolver: ITitleResolver | None = None,
        unknown_game_resolver: IUnknownGameResolver | None = None,
        notice: str | None = None,
    ) -> None:
        self.search = Mock(spec=ICandidateSearch)
        self.search.search_candidates = AsyncMock(
            return_value=CandidateSearchResult(QUERY, listings, (), len(listings))
        )
        self.detector = Mock(spec=IGameDetector)
        self.detector.detect_games.side_effect = detections
        self.policy = Mock(spec=ICandidateEligibilityPolicy)
        self.policy.classify.side_effect = classify
        individual = Mock(spec=IOpportunityScanner)
        individual.scan_detected_multiple = AsyncMock(
            return_value=ScanResult(1, 1, 0, [], [], 0.1, datetime.now(UTC))
        )
        self.lot = Mock(spec=ILotOpportunityScanner)
        self.lot.scan_detected_lot = AsyncMock(side_effect=RuntimeError("not valued here"))
        self.orchestrator = DefaultSearchOrchestrator(
            self.search,
            self.detector,
            self.policy,
            individual,
            self.lot,
            unknown_game_resolver=unknown_game_resolver,
            title_resolver=title_resolver,
            title_resolution_notice=notice,
        )

    async def run(self):  # type: ignore[no-untyped-def]
        return await self.orchestrator.execute(SearchPlan((QUERY,)))


def b09_resolver() -> Mock:
    resolver = Mock(spec=IUnknownGameResolver)
    resolver.begin_run = AsyncMock(return_value=())
    resolver.needs_resolution.return_value = False
    resolver.resolve = AsyncMock(return_value=False)
    return resolver


# --- the lot predicate -----------------------------------------------------------


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("Lote 3 juegos PS4", True),
        ("LOTE juegos switch", True),
        ("Pack 2 juegos PS5", True),
        ("2 Juegos PS4 (PlayStation 4)", True),
        ("Bundle de 4 juegos", True),
        ("Far Cry 6 (PS5)", False),
        ("Juegos Nintendo Switch: FIFA y FC26", False),
        ("Lotería del Mundial PS4", False),
        ("", False),
    ],
)
def test_a_lot_is_recognized_by_its_title(title: str, expected: bool) -> None:
    assert is_lot_title(title) is expected


# --- flow -------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_a_learned_title_refreshes_once_and_the_policy_classifies_once() -> None:
    resolver = FakeTitleResolver(
        {"rayman legends": resolution("rayman legends", S.LEARNED, "new_game")}
    )
    built = Built((LOT,), [[GTA], [GTA, RAYMAN]], resolver)
    result = await built.run()
    assert [c.title for c in resolver.calls[0][1]] == ["rayman legends", "zyxqv saga"]
    assert built.detector.refresh.call_count == 1
    assert built.detector.detect_games.call_count == 2
    built.policy.classify.assert_called_once_with(LOT, (GTA, RAYMAN))
    assert result.lot_candidates == 1


@pytest.mark.asyncio
async def test_nothing_learned_means_no_refresh_and_the_original_detection() -> None:
    resolver = FakeTitleResolver()
    built = Built((LOT,), [[GTA]], resolver)
    result = await built.run()
    built.detector.refresh.assert_not_called()
    built.policy.classify.assert_called_once_with(LOT, (GTA,))
    assert [record.listing_id for record in result.ambiguous_candidates] == ["lot-1"]


@pytest.mark.asyncio
async def test_a_known_identity_the_detector_did_not_see_refreshes() -> None:
    resolver = FakeTitleResolver({"rayman legends": resolution("rayman legends", S.KNOWN, "local")})
    built = Built((LOT,), [[GTA], [GTA, RAYMAN]], resolver)
    await built.run()
    assert built.detector.refresh.call_count == 1
    built.policy.classify.assert_called_once_with(LOT, (GTA, RAYMAN))


@pytest.mark.asyncio
async def test_a_known_identity_already_detected_does_not_refresh() -> None:
    resolver = FakeTitleResolver({"rayman legends": resolution("rayman legends", S.KNOWN, "local")})
    built = Built((LOT,), [[GTA, RAYMAN]], resolver)
    await built.run()
    built.detector.refresh.assert_not_called()
    assert built.detector.detect_games.call_count == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [S.NOT_FOUND, S.AMBIGUOUS, S.DEFERRED, S.UNAVAILABLE])
async def test_unresolved_titles_leave_the_lot_as_today(status: TitleResolutionStatus) -> None:
    resolver = FakeTitleResolver({"rayman legends": resolution("rayman legends", status)})
    built = Built((LOT,), [[GTA]], resolver)
    result = await built.run()
    built.detector.refresh.assert_not_called()
    built.policy.classify.assert_called_once_with(LOT, (GTA,))
    assert result.lot_candidates == 0 and len(result.ambiguous_candidates) == 1


@pytest.mark.asyncio
async def test_a_single_game_listing_is_not_sent_to_the_title_resolver() -> None:
    single = listing("one", "Far Cry 6 (PS5)", "- Rayman Legends\n- Zyxqv Saga")
    resolver = FakeTitleResolver()
    built = Built((single,), [[GTA]], resolver)
    await built.run()
    assert resolver.calls == []


@pytest.mark.asyncio
async def test_a_lot_without_title_candidates_does_not_call_the_resolver() -> None:
    lot = listing("lot-2", "Lote 2 juegos PS4", "- GTA V\n- Rayman Legends")
    resolver = FakeTitleResolver()
    built = Built((lot,), [[GTA, RAYMAN]], resolver)
    await built.run()
    assert resolver.calls == []


@pytest.mark.asyncio
async def test_begin_run_once_per_execution() -> None:
    resolver = FakeTitleResolver()
    lots = (LOT, listing("lot-3", "Lote 2 juegos PS4", "- GTA V\n- Qwerty Run"))
    built = Built(lots, [[GTA], [GTA], [GTA], [GTA]], resolver)
    await built.run()
    assert resolver.runs == 1
    await built.run()
    assert resolver.runs == 2


@pytest.mark.asyncio
async def test_a_failing_title_resolver_never_stops_the_listing() -> None:
    resolver = FakeTitleResolver()
    resolver.resolve_titles = AsyncMock(side_effect=RuntimeError("secret-token-123"))  # type: ignore[method-assign]
    built = Built((LOT,), [[GTA]], resolver)
    result = await built.run()
    built.policy.classify.assert_called_once_with(LOT, (GTA,))
    (failure,) = result.routing_failures
    assert failure.kind is CandidateRoutingFailureKind.METADATA_RESOLUTION_ERROR
    assert "secret-token-123" not in f"{failure}"


@pytest.mark.asyncio
async def test_a_failing_detection_after_learning_is_a_detection_failure_not_a_provider_one() -> (
    None
):
    resolver = FakeTitleResolver(
        {"rayman legends": resolution("rayman legends", S.LEARNED, "new_game")}
    )
    built = Built((LOT,), [[GTA], RuntimeError("detector down")], resolver)
    result = await built.run()
    built.policy.classify.assert_called_once_with(LOT, (GTA,))  # the detection it had
    (failure,) = result.routing_failures
    assert failure.kind is CandidateRoutingFailureKind.GAME_DETECTION_ERROR
    assert failure.reason == "Game detection failed after learning lot titles"
    assert result.lot_title_resolutions[0].resolutions[0].status is S.LEARNED


# --- B09: a lot no longer spends a query with its lot title ----------------------------


@pytest.mark.asyncio
async def test_a_lot_title_is_never_sent_to_the_single_game_resolver() -> None:
    # Today: a lot with no detected game is NO_INCLUDED_GAME without pending content,
    # so B09 asked the provider for "lote 5 juegos", a query that never confirms a game.
    lot = listing("lot-4", "Lote 5 juegos PS4", "Todos en buen estado")
    b09 = b09_resolver()
    built = Built((lot,), [[]], FakeTitleResolver(), b09)
    await built.run()
    b09.resolve.assert_not_awaited()


@pytest.mark.asyncio
async def test_the_single_game_path_still_calls_b09_as_before() -> None:
    single = listing("one", "Zyxqv Odyssey IX PS5", "Juego fisico")
    b09 = b09_resolver()
    built = Built((single,), [[]], FakeTitleResolver(), b09)
    await built.run()
    b09.resolve.assert_awaited_once_with(single)


# --- what the result carries ---------------------------------------------------------


@pytest.mark.asyncio
async def test_the_result_lists_each_lot_resolution_and_the_run_summary() -> None:
    resolver = FakeTitleResolver(
        {
            "rayman legends": resolution("rayman legends", S.LEARNED, "seed_link"),
            "zyxqv saga": resolution("zyxqv saga", S.DEFERRED, "budget"),
        }
    )
    built = Built((LOT,), [[GTA], [GTA, RAYMAN]], resolver)
    result = await built.run()
    (per_listing,) = result.lot_title_resolutions
    assert per_listing.listing_id == "lot-1"
    assert [r.status for r in per_listing.resolutions] == [S.LEARNED, S.DEFERRED]
    assert result.title_resolution == TitleResolutionSummary(
        queries_used=2, query_budget=20, learned=0, linked=1, deferred=1, notice=None
    )


@pytest.mark.asyncio
async def test_without_any_title_resolver_the_result_has_nothing_new() -> None:
    built = Built((LOT,), [[GTA]])
    result = await built.run()
    assert result.lot_title_resolutions == ()
    assert result.title_resolution is None


@pytest.mark.asyncio
async def test_the_notice_is_one_warning_per_run_and_the_lot_flows_as_today(
    caplog: pytest.LogCaptureFixture,
) -> None:
    built = Built((LOT, LOT), [[GTA], [GTA]], notice=NOTICE)
    with caplog.at_level(logging.WARNING):
        result = await built.run()
    assert [r.getMessage() for r in caplog.records if NOTICE in r.getMessage()] == [NOTICE]
    assert result.title_resolution == TitleResolutionSummary(0, 0, 0, 0, 0, NOTICE)
    assert result.routing_failures == ()
    built.detector.refresh.assert_not_called()
