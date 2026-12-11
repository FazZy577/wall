"""Public contracts for search-plan generation."""

import math
from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from application.interfaces.search_orchestrator import SearchPlan
from domain.entities.detected_game import Platform


@dataclass(frozen=True)
class GameSearchTarget:
    """Canonical game and platform requested for search-plan generation."""

    canonical_name: str
    platform: Platform

    def __post_init__(self) -> None:
        if not isinstance(self.canonical_name, str):
            raise TypeError("canonical_name must be str")
        canonical_name = self.canonical_name.strip()
        if not canonical_name:
            raise ValueError("canonical_name must not be empty")
        object.__setattr__(self, "canonical_name", canonical_name)

        if not isinstance(self.platform, Platform):
            raise TypeError("platform must be Platform")
        if self.platform is Platform.UNKNOWN:
            raise ValueError("platform must not be UNKNOWN")


# 5-1: same cap as the client's max_pages, so one search cannot eat the request budget.
MAX_LOT_SEARCH_PAGES = 3


def normalize_search_text(text: str) -> str:
    """The key that makes two lot-search texts the same search (case and spacing)."""
    return " ".join(text.casefold().split())


@dataclass(frozen=True)
class LotSearchSpec:
    """5-1: one free-text lot search ("lote juegos ps4").

    ``platform_label`` only groups the search in the report: it is never evidence
    of a listing's platform, which comes from the listing itself.
    """

    text: str
    pages: int = 1
    platform_label: Platform | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.text, str):
            raise TypeError("text must be str")
        text = " ".join(self.text.split())
        if not text:
            raise ValueError("text must not be empty")
        object.__setattr__(self, "text", text)
        if type(self.pages) is not int or not 1 <= self.pages <= MAX_LOT_SEARCH_PAGES:
            raise ValueError(f"pages must be between 1 and {MAX_LOT_SEARCH_PAGES}")
        if self.platform_label is not None and (
            not isinstance(self.platform_label, Platform) or self.platform_label is Platform.UNKNOWN
        ):
            raise ValueError("platform_label must be a concrete Platform or None")


class SearchPlanGenerationStrategy(StrEnum):
    """Supported strategies for generating explicit search queries."""

    CANONICAL_ONLY = "canonical_only"
    DISCOVERY = "discovery"


@dataclass(frozen=True)
class SearchPlanGenerationRequest:
    """Validated input for one search-plan generation."""

    targets: tuple[GameSearchTarget, ...]
    latitude: float
    longitude: float
    max_results: int
    max_queries: int
    strategy: SearchPlanGenerationStrategy = (
        SearchPlanGenerationStrategy.CANONICAL_ONLY
    )
    discovery_platforms: tuple[Platform, ...] = ()
    lot_searches: tuple[LotSearchSpec, ...] = ()  # 5-1, discovery only

    def __post_init__(self) -> None:
        if isinstance(self.targets, (str, bytes)) or not isinstance(
            self.targets, Sequence
        ):
            raise TypeError("targets must be a sequence of GameSearchTarget")
        targets = tuple(self.targets)
        if any(not isinstance(target, GameSearchTarget) for target in targets):
            raise TypeError("targets must contain only GameSearchTarget")
        object.__setattr__(self, "targets", targets)

        self._validate_coordinate("latitude", self.latitude, -90.0, 90.0)
        self._validate_coordinate("longitude", self.longitude, -180.0, 180.0)
        self._validate_positive_integer("max_results", self.max_results)
        self._validate_positive_integer("max_queries", self.max_queries)

        if not isinstance(self.strategy, SearchPlanGenerationStrategy):
            raise TypeError("strategy must be SearchPlanGenerationStrategy")
        if not isinstance(self.discovery_platforms, (tuple, list)) or any(
            not isinstance(platform, Platform) or platform is Platform.UNKNOWN
            for platform in self.discovery_platforms
        ):
            raise ValueError("discovery_platforms must contain concrete platforms")
        object.__setattr__(self, "discovery_platforms", tuple(self.discovery_platforms))
        if self.strategy is SearchPlanGenerationStrategy.DISCOVERY and self.targets:
            raise ValueError("discovery does not accept game targets")
        if self.strategy is SearchPlanGenerationStrategy.CANONICAL_ONLY and self.discovery_platforms:
            raise ValueError("discovery_platforms require discovery strategy")
        if not isinstance(self.lot_searches, (tuple, list)) or any(
            not isinstance(search, LotSearchSpec) for search in self.lot_searches
        ):
            raise TypeError("lot_searches must contain only LotSearchSpec")
        object.__setattr__(self, "lot_searches", tuple(self.lot_searches))
        if self.strategy is SearchPlanGenerationStrategy.CANONICAL_ONLY and self.lot_searches:
            raise ValueError("lot_searches require discovery strategy")
        keys = [normalize_search_text(search.text) for search in self.lot_searches]
        if len(set(keys)) != len(keys):
            raise ValueError("lot_searches contain duplicate texts")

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

    @staticmethod
    def _validate_positive_integer(name: str, value: int) -> None:
        if isinstance(value, bool) or not isinstance(value, int):
            raise TypeError(f"{name} must be int")
        if value <= 0:
            raise ValueError(f"{name} must be greater than zero")


@dataclass(frozen=True)
class SearchPlanGenerationResult:
    """Validated output metadata for one generated search plan."""

    plan: SearchPlan
    targets_received: int
    queries_generated: int
    duplicate_queries_removed: int

    def __post_init__(self) -> None:
        if not isinstance(self.plan, SearchPlan):
            raise TypeError("plan must be SearchPlan")

        counter_names = (
            "targets_received",
            "queries_generated",
            "duplicate_queries_removed",
        )
        for name in counter_names:
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int):
                raise TypeError(f"{name} must be int")
            if value < 0:
                raise ValueError(f"{name} must be non-negative")

        if self.queries_generated != len(self.plan.queries):
            raise ValueError("queries_generated must equal len(plan.queries)")
        if self.duplicate_queries_removed > self.targets_received:
            raise ValueError(
                "duplicate_queries_removed cannot exceed targets_received"
            )
        if (
            self.queries_generated + self.duplicate_queries_removed
            > self.targets_received
        ):
            raise ValueError(
                "queries_generated + duplicate_queries_removed cannot exceed "
                "targets_received"
            )


class SearchPlanGenerationError(Exception):
    """Base error for search-plan generation failures."""


class UnknownGameSearchTargetError(SearchPlanGenerationError):
    """Raised when a requested game target is not known by the generator."""


class SearchPlanLimitExceededError(SearchPlanGenerationError):
    """Raised when generating a plan would exceed its configured limit."""


class ISearchPlanGenerator(ABC):
    """Application input port for deterministic search-plan generation."""

    @abstractmethod
    def generate(
        self,
        request: SearchPlanGenerationRequest,
    ) -> SearchPlanGenerationResult:
        """Generate one explicit search plan."""
        pass
