"""Port for resolving the unrecognized titles of a lot against external metadata (3B-2).

Provider-neutral and price-free. A resolution never decides anything about the lot:
it only says whether each title is now a known identity of the registry.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import StrEnum

from domain.entities.detected_game import Platform
from domain.entities.game_catalog_entry import GameCatalogEntry
from domain.entities.title_candidates import TitleCandidate


class TitleResolutionStatus(StrEnum):
    LEARNED = "learned"  # the registry learned the game, linked a seed game or added a release
    KNOWN = "known"  # the registry already had this exact identity on the platform
    NOT_FOUND = "not_found"  # no exact, learnable match (including DLC, bundles, editions)
    AMBIGUOUS = "ambiguous"  # several identities, a name clash, a truncated answer: stays unknown
    DEFERRED = "deferred"  # no budget left: retried later
    UNAVAILABLE = "unavailable"  # no credentials or the provider failed: retried later


@dataclass(frozen=True)
class TitleResolution:
    title: str
    platform: Platform | None
    status: TitleResolutionStatus
    reason: str = ""
    entry: GameCatalogEntry | None = None


@dataclass(frozen=True)
class TitleResolutionBudget:
    """Provider requests allowed per run and per listing (cache hits do not count).

    ROB-3: 150 per run covers the ~200 candidate titles of three lot searches once
    the cache warms up; 25 per listing covers a lot of 20-24 games.
    """

    per_run: int = 150
    per_listing: int = 25

    def __post_init__(self) -> None:
        if any(type(value) is not int or value <= 0 for value in (self.per_run, self.per_listing)):
            raise ValueError("Title resolution budgets must be positive integers")


@dataclass(frozen=True)
class ListingTitleOutcome:
    """ROB-3: the answers for one listing and the provider requests they cost."""

    listing_id: str
    resolutions: tuple[TitleResolution, ...]
    queries: int = 0


class ITitleResolver(ABC):
    budget: TitleResolutionBudget

    @property
    @abstractmethod
    def queries_used(self) -> int:
        """Provider requests spent in this run (cache hits and known titles excluded)."""

    @property
    def notice(self) -> str | None:
        """A run-level warning about the provider (3B-5), never a credential value."""
        return None

    @abstractmethod
    def begin_run(self) -> None:
        """Start a run: reset the run budget and forget a provider failure."""

    @abstractmethod
    async def resolve_titles(
        self, listing_id: str, candidates: tuple[TitleCandidate, ...]
    ) -> tuple[TitleResolution, ...]:
        """One resolution per candidate, in order; never raises (except cancellation)."""

    def allocate(self, requests: tuple[tuple[str, tuple[TitleCandidate, ...]], ...]) -> None:
        """ROB-3: the lots of the run and their unknown titles, before the first request,
        so a resolver with a shared budget can give each one its fair share. The
        default keeps only the per-run and per-listing limits."""
        del requests

    async def resolve_listings(
        self, requests: tuple[tuple[str, tuple[TitleCandidate, ...]], ...]
    ) -> tuple[ListingTitleOutcome, ...]:
        """ROB-3: allocate, then ask listing by listing in order; one outcome each."""
        self.allocate(requests)
        outcomes = []
        for listing_id, candidates in requests:
            before = self.queries_used
            resolutions = await self.resolve_titles(listing_id, candidates)
            outcomes.append(
                ListingTitleOutcome(listing_id, tuple(resolutions), self.queries_used - before)
            )
        return tuple(outcomes)
