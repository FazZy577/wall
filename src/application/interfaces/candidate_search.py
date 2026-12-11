"""Canonical application contract for searching purchase candidates."""

import math
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from domain.entities.candidate_listing import CandidateListing
from domain.entities.detected_game import Platform
from domain.entities.search_coverage import MarketplaceCategory, SearchCoverage


@dataclass(frozen=True)
class SearchQuery:
    """One explicit marketplace query for purchase candidates."""

    keywords: str
    latitude: float
    longitude: float
    max_results: int
    category: MarketplaceCategory | None = None
    # 5-1: free-text lot searches. max_pages None = the client's own setting;
    # platform_label only groups the report and is never platform evidence.
    max_pages: int | None = None
    platform_label: Platform | None = None
    free_text: bool = False

    def __post_init__(self) -> None:
        if self.max_pages is not None and (type(self.max_pages) is not int or self.max_pages <= 0):
            raise ValueError("max_pages must be a positive integer or None")
        if self.platform_label is not None and not isinstance(self.platform_label, Platform):
            raise TypeError("platform_label must be Platform or None")
        if type(self.free_text) is not bool:
            raise TypeError("free_text must be bool")
        if not isinstance(self.keywords, str):
            raise TypeError("keywords must be str")
        normalized_keywords = self.keywords.strip()
        if self.category is not None and not isinstance(self.category, MarketplaceCategory):
            raise TypeError("category must be MarketplaceCategory or None")
        if not normalized_keywords and self.category is None:
            raise ValueError("keywords must not be empty")
        object.__setattr__(self, "keywords", normalized_keywords)

        self._validate_coordinate("latitude", self.latitude, -90.0, 90.0)
        self._validate_coordinate("longitude", self.longitude, -180.0, 180.0)

        if isinstance(self.max_results, bool) or not isinstance(self.max_results, int):
            raise TypeError("max_results must be int")
        if self.max_results <= 0:
            raise ValueError("max_results must be greater than zero")

    @staticmethod
    def _validate_coordinate(
        name: str,
        value: float,
        minimum: float,
        maximum: float,
    ) -> None:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise TypeError(f"{name} must be a real number")
        if not math.isfinite(value):
            raise ValueError(f"{name} must be finite")
        if not minimum <= value <= maximum:
            raise ValueError(f"{name} must be between {minimum:g} and {maximum:g}")


class CandidateItemFailureKind(StrEnum):
    """Reason category for rejecting one marketplace search item."""

    INVALID_RAW_ITEM = "invalid_raw_item"
    INVALID_CANDIDATE = "invalid_candidate"


@dataclass(frozen=True)
class CandidateItemFailure:
    """Safe details about one item that could not become a candidate."""

    item_index: int
    kind: CandidateItemFailureKind
    reason: str
    listing_id: str | None
    error_message: str | None


@dataclass(frozen=True)
class CandidateSearchResult:
    """Immutable result of one canonical candidate search."""

    query: SearchQuery
    candidates: tuple[CandidateListing, ...]
    failures: tuple[CandidateItemFailure, ...]
    total_items_received: int
    coverage: SearchCoverage = SearchCoverage()

    def __post_init__(self) -> None:
        if isinstance(self.total_items_received, bool) or not isinstance(
            self.total_items_received, int
        ):
            raise TypeError("total_items_received must be int")
        if not isinstance(self.coverage, SearchCoverage):
            raise TypeError("coverage must be SearchCoverage")
        if self.total_items_received < 0:
            raise ValueError("total_items_received must be non-negative")
        object.__setattr__(self, "candidates", tuple(self.candidates))
        object.__setattr__(self, "failures", tuple(self.failures))


@dataclass(frozen=True)
class QueryScan:
    """Per-query bounds and observed completion, including failed searches."""

    run_id: str
    query_index: int
    query: SearchQuery
    coverage: SearchCoverage
    started_at: datetime
    completed_at: datetime
    error_type: str | None = None


class ICandidateSearch(ABC):
    """Application output port for obtaining canonical candidates."""

    @abstractmethod
    async def search_candidates(self, query: SearchQuery) -> CandidateSearchResult:
        """Search once and isolate malformed individual items."""
        pass
