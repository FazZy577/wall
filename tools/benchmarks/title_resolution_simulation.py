"""R1 through the real orchestrator with a "perfect IGDB" (3B-3, no network).

The fake provider answers EXACTLY each class (a) "titulo_esperado" of
r1_title_candidates.json (that name, the listing's platform(s), main game, no
edition) and nothing else (NOT_FOUND). Everything else is production code: the
seeded SQLite registry, FuzzyGameDetector, the scheduled provider, the lot title
resolver, the orchestrator and RuleBasedCandidateEligibilityPolicy. Scanners are
stubs: only the classification of each listing is measured, never a price.

Three runs: resolver off, a sufficient budget and the default budget (20/15).
It is a measurement; with --write it stores r1_title_resolution_simulation_metrics.json.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import tempfile
from collections import Counter, defaultdict
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import AsyncMock, Mock

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
SOURCE_ROOT = REPOSITORY_ROOT / "src"
for _path in (SOURCE_ROOT, REPOSITORY_ROOT):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from application.interfaces.candidate_search import (  # noqa: E402
    CandidateSearchResult,
    ICandidateSearch,
    SearchQuery,
)
from application.interfaces.game_metadata import GameMetadata, IGameMetadataProvider  # noqa: E402
from application.interfaces.lot_opportunity_scanner import ILotOpportunityScanner  # noqa: E402
from application.interfaces.opportunity_scanner import (  # noqa: E402
    IOpportunityScanner,
    ScanResult,
)
from application.interfaces.search_orchestrator import (  # noqa: E402
    SearchOrchestrationResult,
    SearchPlan,
)
from application.interfaces.title_resolver import (  # noqa: E402
    TitleResolutionBudget,
    TitleResolutionStatus,
)
from application.use_cases.default_search_orchestrator import (  # noqa: E402
    DefaultSearchOrchestrator,
)
from domain.entities.candidate_classification import (  # noqa: E402
    CandidateClassification,
    CandidateDisposition,
)
from domain.entities.candidate_listing import CandidateListing  # noqa: E402
from domain.entities.detected_game import DetectedGame, Platform  # noqa: E402
from infrastructure.catalogs.packaged_game_catalog import PackagedGameCatalog  # noqa: E402
from infrastructure.catalogs.sqlite_game_registry import SqliteGameRegistry  # noqa: E402
from infrastructure.classifiers.rule_based_candidate_eligibility_policy import (  # noqa: E402
    RuleBasedCandidateEligibilityPolicy,
)
from infrastructure.detectors.fuzzy_game_detector import FuzzyGameDetector  # noqa: E402
from infrastructure.matching.platform_lexical_matcher import PlatformLexicalMatcher  # noqa: E402
from infrastructure.metadata.scheduled_provider import ScheduledMetadataProvider  # noqa: E402
from infrastructure.metadata.title_resolver import MetadataTitleResolver  # noqa: E402
from tools.benchmarks.extraction_benchmark import load_listings  # noqa: E402

FIXTURE_DIR = REPOSITORY_ROOT / "tests" / "fixtures" / "real_listings"
CANDIDATES = FIXTURE_DIR / "r1_title_candidates.json"
DEFAULT_METRICS = FIXTURE_DIR / "r1_title_resolution_simulation_metrics.json"
QUERY = SearchQuery("r1", 40.4168, -3.7038, 200)
SUFFICIENT = TitleResolutionBudget(per_run=1000, per_listing=200)
SMALL = TitleResolutionBudget(per_run=20, per_listing=15)
# The 3B-0 ceiling, scenario "solo (a)": 10 eligible lots today plus these 9.
CEILING = ("r1-002", "r1-006", "r1-008", "r1-009", "r1-014", "r1-022", "r1-025", "r1-082", "r1-108")
CEILING_CLEAN = ("r1-006", "r1-008", "r1-025", "r1-108")
FIXED_NOW = 1_800_000_000.0
S = TitleResolutionStatus


SIMULATED_RELEASE_DATE = 946684800  # 2000-01-01, synthetic


def perfect_answers(path: Path = CANDIDATES) -> dict[str, tuple[GameMetadata, ...]]:
    """One main game per class (a) expected title, on the platforms of its listings.

    "?" and unparsable platforms are ignored; a title with no platform is never answered.
    """
    normalize = PlatformLexicalMatcher.normalize_text
    platforms: dict[str, set[Platform]] = defaultdict(set)
    names: dict[str, str] = {}
    for candidate in json.loads(path.read_text(encoding="utf-8"))["candidates"]:
        if candidate["clase"] != "a":
            continue
        query = normalize(candidate["titulo_esperado"])
        names.setdefault(query, candidate["titulo_esperado"])
        for value in candidate["plataforma"].split("/"):
            if value in {platform.value for platform in Platform} and value != "Unknown":
                platforms[query].add(Platform(value))
    return {
        query: (
            GameMetadata(
                "igdb",
                f"sim-{index}",
                names[query],
                tuple(sorted(platforms[query], key=lambda platform: platform.value)),
                (),
                "main game",
                False,
                # 3B-5: the perfect IGDB says the game is out (a synthetic past date).
                first_release_date=SIMULATED_RELEASE_DATE,
            ),
        )
        for index, query in enumerate(sorted(names))
        if platforms[query]
    }


class PerfectProvider(IGameMetadataProvider):
    def __init__(self, answers: dict[str, tuple[GameMetadata, ...]]) -> None:
        self.answers = answers
        self.calls: list[str] = []

    async def search(self, name: str) -> tuple[GameMetadata, ...]:
        self.calls.append(name)
        return self.answers.get(PlatformLexicalMatcher.normalize_text(name), ())


class _Listings(ICandidateSearch):
    def __init__(self, listings: Sequence[CandidateListing]) -> None:
        self.listings = tuple(listings)

    async def search_candidates(self, query: SearchQuery) -> CandidateSearchResult:
        return CandidateSearchResult(query, self.listings, (), len(self.listings))


def _no_individual_valuation() -> IOpportunityScanner:
    scanner = Mock(spec=IOpportunityScanner)
    scanner.scan_detected_multiple = AsyncMock(
        return_value=ScanResult(0, 0, 0, [], [], 0.0, datetime.now(UTC))
    )
    return scanner


def _no_lot_valuation() -> ILotOpportunityScanner:
    scanner = Mock(spec=ILotOpportunityScanner)
    scanner.scan_detected_lot = AsyncMock(side_effect=RuntimeError("not valued in the simulation"))
    return scanner


class _RecordingPolicy(RuleBasedCandidateEligibilityPolicy):
    def __init__(self) -> None:
        super().__init__()
        self.seen: dict[str, CandidateClassification] = {}

    def classify(
        self, listing: CandidateListing, detected_games: Sequence[DetectedGame]
    ) -> CandidateClassification:
        classification = super().classify(listing, detected_games)
        if listing.listing_id in self.seen:
            raise AssertionError(f"{listing.listing_id} classified twice")
        self.seen[listing.listing_id] = classification
        return classification


def _row(classification: CandidateClassification) -> dict[str, object]:
    row: dict[str, object] = {
        "disposition": classification.disposition.value,
        "reason": classification.reason.value,
    }
    if classification.disposition is CandidateDisposition.ELIGIBLE_LOT:
        row["games"] = len(classification.included_games)
        row["unknown_extras"] = classification.unknown_extra_count
    return row


async def simulate(
    listings: Sequence[CandidateListing],
    budget: TitleResolutionBudget | None,
    answers: dict[str, tuple[GameMetadata, ...]],
    work_dir: Path,
) -> tuple[dict[str, dict[str, object]], SearchOrchestrationResult, PerfectProvider]:
    """One run on a fresh seeded registry; budget None means the resolver is off."""
    registry = SqliteGameRegistry(work_dir / "registry.sqlite3")
    registry.import_seed(PackagedGameCatalog().list_games())
    provider = PerfectProvider(answers)
    policy = _RecordingPolicy()
    title_resolver = None
    if budget is not None:
        scheduled = ScheduledMetadataProvider(
            provider, registry.database_path, max_queries=10_000, clock=lambda: FIXED_NOW
        )
        title_resolver = MetadataTitleResolver(
            scheduled, registry, budget=budget, clock=lambda: FIXED_NOW
        )
    orchestrator = DefaultSearchOrchestrator(
        _Listings(listings),
        FuzzyGameDetector(registry),
        policy,
        _no_individual_valuation(),
        _no_lot_valuation(),
        title_resolver=title_resolver,
    )
    result = await orchestrator.execute(SearchPlan((QUERY,)))
    rows = {listing_id: _row(item) for listing_id, item in sorted(policy.seen.items())}
    return rows, result, provider


def _summary(
    rows: dict[str, dict[str, object]], result: SearchOrchestrationResult
) -> dict[str, object]:
    eligible = [row for row in rows.values() if row["disposition"] == "eligible_lot"]
    statuses: Counter[str] = Counter()
    reasons: Counter[str] = Counter()
    for item in result.lot_title_resolutions:
        for resolution in item.resolutions:
            statuses[resolution.status.value] += 1
            reasons[f"{resolution.status.value}:{resolution.reason}"] += 1
    summary = result.title_resolution
    resolved = {S.LEARNED, S.KNOWN}
    unresolved_lots = {
        item.listing_id
        for item in result.lot_title_resolutions
        if any(resolution.status not in resolved for resolution in item.resolutions)
    }
    return {
        "by_disposition": dict(
            sorted(Counter(str(r["disposition"]) for r in rows.values()).items())
        ),
        "eligible_lot_clean": sum(1 for row in eligible if row["unknown_extras"] == 0),
        "eligible_lot_capped_maybe": sum(1 for row in eligible if row["unknown_extras"] != 0),
        "listings_sent_to_resolver": len(result.lot_title_resolutions),
        # Invariant: a lot with an unresolved title is never clean (it is capped or blocked).
        "clean_lots_with_unresolved_titles": sorted(
            listing_id
            for listing_id in unresolved_lots
            if rows[listing_id]["disposition"] == "eligible_lot"
            and rows[listing_id]["unknown_extras"] == 0
        ),
        "title_statuses": dict(sorted(statuses.items())),
        "title_reasons": dict(sorted(reasons.items())),
        "queries_used": summary.queries_used if summary else 0,
        "query_budget": summary.query_budget if summary else 0,
        "learned": summary.learned if summary else 0,
        "linked": summary.linked if summary else 0,
        "deferred": summary.deferred if summary else 0,
        "metadata_routing_failures": sum(
            failure.kind.value == "metadata_resolution_error" for failure in result.routing_failures
        ),
    }


def _changes(
    off: dict[str, dict[str, object]], on: dict[str, dict[str, object]]
) -> dict[str, dict[str, object]]:
    return {
        listing_id: {"off": off[listing_id], "on": on[listing_id]}
        for listing_id in sorted(on)
        if on[listing_id] != off[listing_id]
    }


def compute_metrics(listings: Sequence[CandidateListing] | None = None) -> dict[str, object]:
    listings = load_listings() if listings is None else listings
    answers = perfect_answers()
    runs: dict[str, tuple[dict[str, dict[str, object]], SearchOrchestrationResult]] = {}
    for name, budget in (("off", None), ("sufficient", SUFFICIENT), ("small", SMALL)):
        with tempfile.TemporaryDirectory() as work_dir:
            rows, result, _ = asyncio.run(simulate(listings, budget, answers, Path(work_dir)))
        runs[name] = (rows, result)
    off_rows = runs["off"][0]
    on_rows = runs["sufficient"][0]
    eligible_on = sorted(k for k, v in on_rows.items() if v["disposition"] == "eligible_lot")
    eligible_off = sorted(k for k, v in off_rows.items() if v["disposition"] == "eligible_lot")
    new_eligible = sorted(set(eligible_on) - set(eligible_off))
    return {
        "dataset": "tests/fixtures/real_listings/r1_lots.json",
        "answers": "class (a) titulo_esperado of r1_title_candidates.json, main game, listing platforms",
        "perfect_titles": len(answers),
        "budgets": {
            "sufficient": [SUFFICIENT.per_run, SUFFICIENT.per_listing],
            "small": [SMALL.per_run, SMALL.per_listing],
        },
        "runs": {name: _summary(rows, result) for name, (rows, result) in runs.items()},
        "ceiling_3b0": {"listings": list(CEILING), "clean": list(CEILING_CLEAN)},
        "new_eligible_lots_sufficient": new_eligible,
        "missing_from_ceiling": sorted(set(CEILING) - set(new_eligible)),
        "beyond_ceiling": sorted(set(new_eligible) - set(CEILING)),
        "changed_listings_sufficient": _changes(off_rows, on_rows),
        "changed_listings_small": _changes(off_rows, runs["small"][0]),
        "off_listings": off_rows,
    }


def render(metrics: dict[str, object]) -> str:
    return json.dumps(metrics, ensure_ascii=False, indent=2) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="R1 with a perfect IGDB through the orchestrator.")
    parser.add_argument("--write", action="store_true", help=f"write {DEFAULT_METRICS.name}")
    arguments = parser.parse_args(argv)
    text = render(compute_metrics())
    if arguments.write:
        DEFAULT_METRICS.write_bytes(text.encode("utf-8"))
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
