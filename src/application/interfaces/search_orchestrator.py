"""Public contracts for the future search orchestration use case."""

import math
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Literal

from application.interfaces.candidate_search import (
    CandidateItemFailure,
    QueryScan,
    SearchQuery,
)
from application.interfaces.lot_opportunity_scanner import LotScanResult
from application.interfaces.opportunity_scanner import ScanResult
from application.interfaces.title_resolver import TitleResolution
from domain.entities.candidate_classification import (
    CandidateClassification,
    CandidateClassificationReason,
    CandidateDisposition,
)
from domain.entities.request_run import RunStatusReport
from domain.listing_id import validate_listing_id


def _require_non_negative_integer(name: str, value: int) -> None:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{name} must be int")
    if value < 0:
        raise ValueError(f"{name} must be non-negative")


def _require_non_empty_string(name: str, value: str) -> None:
    if not isinstance(value, str):
        raise TypeError(f"{name} must be str")
    if not value.strip():
        raise ValueError(f"{name} must not be empty")


SearchRunStatus = Literal["done", "failed", "not_run"]


@dataclass(frozen=True)
class SearchTitleUse:
    """ROB-3: IGDB use for the lots first found by one search."""

    queries: int = 0
    learned: int = 0
    linked: int = 0
    not_found: int = 0
    deferred: int = 0


@dataclass(frozen=True)
class SearchRunSummary:
    """5-1: what one search of the plan did (the report's search block)."""

    index: int
    query: SearchQuery
    status: SearchRunStatus
    requests: int | None  # None when the run had no request pacer to count them
    listings: int = 0
    unique_listings: int = 0  # first seen in this search
    repeated_listings: int = 0  # already seen earlier in the run (another search or this one)
    igdb: SearchTitleUse | None = None  # ROB-3: None when lot titles are not resolved

    def __post_init__(self) -> None:
        if self.status not in ("done", "failed", "not_run"):
            raise ValueError("status must be done, failed or not_run")
        for name in ("index", "listings", "unique_listings", "repeated_listings"):
            value = getattr(self, name)
            if type(value) is not int or value < 0:
                raise ValueError(f"{name} must be a non-negative integer")
        if self.unique_listings + self.repeated_listings != self.listings:
            raise ValueError("unique and repeated listings must add up to listings")


@dataclass(frozen=True)
class PlatformHintMeasure:
    """5-1: how many listings a search's platform label WOULD resolve. Measured only;
    the label is never used as evidence of a listing's platform."""

    listings_from_labelled_searches: int
    without_own_platform: int
    would_be_resolved_by_label: int  # without own platform and exactly one label
    conflicting_labels: int  # without own platform, seen under several labels


@dataclass(frozen=True)
class SearchPlan:
    """Ordered queries explicitly supplied for one orchestration execution."""

    queries: tuple[SearchQuery, ...]

    def __post_init__(self) -> None:
        query_snapshot = tuple(self.queries)
        if any(not isinstance(query, SearchQuery) for query in query_snapshot):
            raise TypeError("queries must contain only SearchQuery")
        object.__setattr__(self, "queries", query_snapshot)


@dataclass(frozen=True)
class SearchQueryFailure:
    """Technical failure from executing one complete search query."""

    query: SearchQuery
    query_index: int
    reason: str
    error_type: str
    error_message: str | None

    def __post_init__(self) -> None:
        if not isinstance(self.query, SearchQuery):
            raise TypeError("query must be SearchQuery")
        _require_non_negative_integer("query_index", self.query_index)
        _require_non_empty_string("reason", self.reason)
        _require_non_empty_string("error_type", self.error_type)


@dataclass(frozen=True)
class CandidateItemFailureRecord:
    """Associate one existing item-conversion failure with its query."""

    query: SearchQuery
    query_index: int
    failure: CandidateItemFailure

    def __post_init__(self) -> None:
        if not isinstance(self.query, SearchQuery):
            raise TypeError("query must be SearchQuery")
        _require_non_negative_integer("query_index", self.query_index)
        if not isinstance(self.failure, CandidateItemFailure):
            raise TypeError("failure must be CandidateItemFailure")


class CandidateRoutingFailureKind(StrEnum):
    """Failure categories while detecting or routing canonical candidates."""

    GAME_DETECTION_ERROR = "game_detection_error"
    NO_GAME_DETECTED = "no_game_detected"
    CANDIDATE_CLASSIFICATION_ERROR = "candidate_classification_error"
    INDIVIDUAL_SCANNER_ERROR = "individual_scanner_error"
    LOT_SCANNER_ERROR = "lot_scanner_error"
    OBSERVATION_STORAGE_ERROR = "observation_storage_error"
    SCAN_STORAGE_ERROR = "scan_storage_error"
    METADATA_RESOLUTION_ERROR = "metadata_resolution_error"
    METADATA_MAINTENANCE_ERROR = "metadata_maintenance_error"


@dataclass(frozen=True)
class CandidateRoutingFailure:
    """Safe failure details from candidate detection or scanner routing."""

    listing_id: str | None
    kind: CandidateRoutingFailureKind
    reason: str
    error_type: str | None
    error_message: str | None

    def __post_init__(self) -> None:
        if not isinstance(self.kind, CandidateRoutingFailureKind):
            raise TypeError("kind must be CandidateRoutingFailureKind")
        _require_non_empty_string("reason", self.reason)

        if self.kind in {
            CandidateRoutingFailureKind.INDIVIDUAL_SCANNER_ERROR,
            CandidateRoutingFailureKind.SCAN_STORAGE_ERROR,
            CandidateRoutingFailureKind.METADATA_MAINTENANCE_ERROR,
        }:
            if self.listing_id is not None:
                raise ValueError(
                    "listing_id must be None for INDIVIDUAL_SCANNER_ERROR"
                )
            return

        if self.listing_id is None:
            raise ValueError(f"listing_id is required for {self.kind.name}")
        validate_listing_id(self.listing_id)


@dataclass(frozen=True)
class CandidateRoutingRecord:
    """Safe record for an expected ignored or ambiguous candidate."""

    listing_id: str
    listing_title: str
    disposition: CandidateDisposition
    reason: CandidateClassificationReason
    unresolved_items: tuple[str, ...] = ()
    # ROB-3: the public link from web_slug; None without it, never built from the id.
    url: str | None = None

    def __post_init__(self) -> None:
        validate_listing_id(self.listing_id)
        _require_non_empty_string("listing_title", self.listing_title)
        if not isinstance(self.disposition, CandidateDisposition):
            raise TypeError("disposition must be CandidateDisposition")
        if not isinstance(self.reason, CandidateClassificationReason):
            raise TypeError("reason must be CandidateClassificationReason")

        if self.disposition not in {
            CandidateDisposition.IGNORED,
            CandidateDisposition.AMBIGUOUS,
        }:
            raise ValueError(
                "CandidateRoutingRecord only accepts IGNORED or AMBIGUOUS"
            )
        CandidateClassification(self.disposition, self.reason, (), unresolved_items=self.unresolved_items)


@dataclass(frozen=True)
class ListingTitleResolutions:
    """What the title resolver answered for the unknown titles of one lot (3B-3)."""

    listing_id: str
    resolutions: tuple[TitleResolution, ...]
    queries: int = 0  # ROB-3: provider requests this listing cost (cache hits are free)

    def __post_init__(self) -> None:
        validate_listing_id(self.listing_id)
        if type(self.queries) is not int or self.queries < 0:
            raise ValueError("queries must be a non-negative integer")
        if type(self.resolutions) is not tuple or any(
            not isinstance(item, TitleResolution) for item in self.resolutions
        ):
            raise TypeError("resolutions must be a tuple of TitleResolution")


@dataclass(frozen=True)
class TitleResolutionSummary:
    """Lot titles in one run: provider requests against the budget and outcomes.

    ``learned`` counts new games and new releases; ``linked`` the seed games that
    got their IGDB identity; ``notice`` a run-level warning (never a credential).
    """

    queries_used: int
    query_budget: int
    learned: int
    linked: int
    deferred: int
    notice: str | None = None

    def __post_init__(self) -> None:
        for name in ("queries_used", "query_budget", "learned", "linked", "deferred"):
            _require_non_negative_integer(name, getattr(self, name))
        if self.notice is not None:
            _require_non_empty_string("notice", self.notice)


@dataclass(frozen=True)
class SearchOrchestrationResult:
    """Aggregate existing scanner results and orchestration-level failures."""

    individual_result: ScanResult | None
    lot_results: tuple[LotScanResult, ...]
    query_failures: tuple[SearchQueryFailure, ...]
    item_failures: tuple[CandidateItemFailureRecord, ...]
    routing_failures: tuple[CandidateRoutingFailure, ...]
    total_queries: int
    executed_queries: int
    duplicate_queries: int
    total_items_received: int
    valid_candidates_received: int
    duplicate_candidates: int
    unique_candidates: int
    individual_candidates: int
    lot_candidates: int
    undetected_candidates: int
    processing_time: float
    created_at: datetime
    ignored_candidates: tuple[CandidateRoutingRecord, ...] = ()
    ambiguous_candidates: tuple[CandidateRoutingRecord, ...] = ()
    query_scans: tuple[QueryScan, ...] = ()
    # 3B-3, additive: empty and None when no lot title was looked up.
    lot_title_resolutions: tuple[ListingTitleResolutions, ...] = ()
    title_resolution: TitleResolutionSummary | None = None
    # ROB-1, additive: None when the run had no request pacer (offline callers).
    run_status: RunStatusReport | None = None
    # 5-1, additive: one summary per search of the plan, the searches in which each
    # listing appeared (in order) and the measured, unused platform-label hint.
    search_summaries: tuple[SearchRunSummary, ...] = ()
    listing_searches: tuple[tuple[str, tuple[str, ...]], ...] = ()
    platform_hint: PlatformHintMeasure | None = None
    # ROB-3: titles left unasked because the IGDB budget of the run was spent (lot
    # titles and single listings). A warning for the run, never a failure.
    metadata_budget_deferred: int = 0

    def __post_init__(self) -> None:
        if self.run_status is not None and not isinstance(self.run_status, RunStatusReport):
            raise TypeError("run_status must be RunStatusReport or None")
        lot_title_resolutions = tuple(self.lot_title_resolutions)
        if any(not isinstance(item, ListingTitleResolutions) for item in lot_title_resolutions):
            raise TypeError("lot_title_resolutions must contain only ListingTitleResolutions")
        object.__setattr__(self, "lot_title_resolutions", lot_title_resolutions)
        if self.title_resolution is not None and not isinstance(
            self.title_resolution, TitleResolutionSummary
        ):
            raise TypeError("title_resolution must be TitleResolutionSummary or None")
        lot_results = tuple(self.lot_results)
        query_failures = tuple(self.query_failures)
        item_failures = tuple(self.item_failures)
        routing_failures = tuple(self.routing_failures)
        ignored_candidates = tuple(self.ignored_candidates)
        ambiguous_candidates = tuple(self.ambiguous_candidates)
        query_scans = tuple(self.query_scans)
        if any(not isinstance(scan, QueryScan) for scan in query_scans):
            raise TypeError("query_scans must contain only QueryScan")
        object.__setattr__(self, "query_scans", query_scans)
        object.__setattr__(self, "lot_results", lot_results)
        object.__setattr__(self, "query_failures", query_failures)
        object.__setattr__(self, "item_failures", item_failures)
        object.__setattr__(self, "routing_failures", routing_failures)
        object.__setattr__(self, "ignored_candidates", ignored_candidates)
        object.__setattr__(self, "ambiguous_candidates", ambiguous_candidates)
        object.__setattr__(self, "search_summaries", tuple(self.search_summaries))
        object.__setattr__(
            self,
            "listing_searches",
            tuple((listing, tuple(searches)) for listing, searches in self.listing_searches),
        )
        if any(not isinstance(item, SearchRunSummary) for item in self.search_summaries):
            raise TypeError("search_summaries must contain only SearchRunSummary")
        if self.platform_hint is not None and not isinstance(
            self.platform_hint, PlatformHintMeasure
        ):
            raise TypeError("platform_hint must be PlatformHintMeasure or None")

        if self.individual_result is not None and not isinstance(
            self.individual_result, ScanResult
        ):
            raise TypeError("individual_result must be ScanResult or None")
        if any(not isinstance(result, LotScanResult) for result in lot_results):
            raise TypeError("lot_results must contain only LotScanResult")
        if any(
            not isinstance(failure, SearchQueryFailure)
            for failure in query_failures
        ):
            raise TypeError("query_failures must contain only SearchQueryFailure")
        if any(
            not isinstance(failure, CandidateItemFailureRecord)
            for failure in item_failures
        ):
            raise TypeError(
                "item_failures must contain only CandidateItemFailureRecord"
            )
        if any(
            not isinstance(failure, CandidateRoutingFailure)
            for failure in routing_failures
        ):
            raise TypeError(
                "routing_failures must contain only CandidateRoutingFailure"
            )
        if any(
            not isinstance(record, CandidateRoutingRecord)
            for record in ignored_candidates
        ):
            raise TypeError(
                "ignored_candidates must contain only CandidateRoutingRecord"
            )
        if any(
            not isinstance(record, CandidateRoutingRecord)
            for record in ambiguous_candidates
        ):
            raise TypeError(
                "ambiguous_candidates must contain only CandidateRoutingRecord"
            )
        if any(
            record.disposition is not CandidateDisposition.IGNORED
            for record in ignored_candidates
        ):
            raise ValueError("ignored_candidates must contain only IGNORED records")
        if any(
            record.disposition is not CandidateDisposition.AMBIGUOUS
            for record in ambiguous_candidates
        ):
            raise ValueError(
                "ambiguous_candidates must contain only AMBIGUOUS records"
            )

        counter_names = (
            "total_queries",
            "executed_queries",
            "duplicate_queries",
            "total_items_received",
            "valid_candidates_received",
            "duplicate_candidates",
            "unique_candidates",
            "individual_candidates",
            "lot_candidates",
            "undetected_candidates",
        )
        for name in counter_names:
            _require_non_negative_integer(name, getattr(self, name))

        # ROB-1: a stopped run leaves searches that never started.
        not_run = self.run_status.searches_not_run if self.run_status is not None else 0
        if self.executed_queries + self.duplicate_queries + not_run != self.total_queries:
            raise ValueError(
                "executed_queries + duplicate_queries (+ searches not run) must equal "
                "total_queries"
            )
        if self.duplicate_candidates > self.valid_candidates_received:
            raise ValueError(
                "duplicate_candidates cannot exceed valid_candidates_received"
            )
        if (
            self.unique_candidates
            != self.valid_candidates_received - self.duplicate_candidates
        ):
            raise ValueError(
                "unique_candidates must equal valid_candidates_received "
                "- duplicate_candidates"
            )
        if (
            self.individual_candidates
            + self.lot_candidates
            + self.undetected_candidates
            + len(ignored_candidates)
            + len(ambiguous_candidates)
            != self.unique_candidates
        ):
            raise ValueError(
                "individual_candidates + lot_candidates + undetected_candidates "
                "+ ignored_candidates + ambiguous_candidates must equal "
                "unique_candidates"
            )

        if isinstance(self.processing_time, bool) or not isinstance(
            self.processing_time, (int, float)
        ):
            raise TypeError("processing_time must be a real number")
        if not math.isfinite(self.processing_time) or self.processing_time < 0:
            raise ValueError("processing_time must be finite and non-negative")


class ISearchOrchestrator(ABC):
    """Application input port for the future search orchestration use case."""

    @abstractmethod
    async def execute(
        self,
        plan: SearchPlan,
    ) -> SearchOrchestrationResult:
        """Execute one explicit search plan."""
        pass
