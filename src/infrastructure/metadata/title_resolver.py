"""Lot title resolver (3B-2): exact, unique, platform-checked identities only.

Per candidate, in this order: the local registry (KNOWN without the provider), the
title cache by normalized text AND platform, the budgets, then the scheduled
provider (its own cache, lease and run budget). The match is pure
(select_title_match); learning and evidence are one registry transaction. Nothing
escapes as an exception: provider problems become DEFERRED or UNAVAILABLE.
"""

import sqlite3
import time
from collections.abc import Callable
from contextlib import closing
from dataclasses import replace
from typing import Final

from application.interfaces.game_metadata import (
    GameMetadata,
    MetadataBudgetExhausted,
    MetadataDeferred,
    MetadataTruncated,
)
from application.interfaces.title_resolver import (
    ITitleResolver,
    ListingTitleOutcome,
    TitleResolution,
    TitleResolutionBudget,
    TitleResolutionStatus,
)
from domain.entities.detected_game import Platform
from domain.entities.title_candidates import TitleCandidate
from infrastructure.catalogs.sqlite_game_registry import SqliteGameRegistry
from infrastructure.matching.platform_lexical_matcher import PlatformLexicalMatcher
from infrastructure.metadata.scheduled_provider import ScheduledMetadataProvider

S = TitleResolutionStatus
CREDENTIALS_REJECTED_NOTICE: Final = (
    "IGDB ha rechazado las credenciales: revisa IGDB_CLIENT_ID e IGDB_CLIENT_SECRET"
)
LEARNABLE_CONTENT: Final = frozenset({"main game", "remake", "remaster", "port"})
DEFAULT_GENERIC_THRESHOLD: Final = 3
_OWN_DEPENDENTS: Final = frozenset({"bundle", "pack", "pack / addon"})
_SAME_GAME_VERSIONS: Final = frozenset({"port", "remaster"})
_UNRELEASED_STATUSES: Final = frozenset({"alpha", "beta", "early access", "cancelled", "rumored"})
_BY_OUTCOME: Final = {
    "learned": S.LEARNED,
    "known": S.KNOWN,
    "ambiguous": S.AMBIGUOUS,
    "truncated": S.AMBIGUOUS,
    "not_found": S.NOT_FOUND,
    "unsupported_content": S.NOT_FOUND,
    "unreleased": S.NOT_FOUND,
    "generic_name": S.AMBIGUOUS,
    "deferred": S.DEFERRED,
    "unavailable": S.UNAVAILABLE,
}
_CACHED: Final = frozenset({S.LEARNED, S.KNOWN, S.NOT_FOUND, S.AMBIGUOUS})


def select_title_match(
    query: str,
    platform: Platform,
    candidates: tuple[GameMetadata, ...],
    *,
    now: float,
    generic_threshold: int = DEFAULT_GENERIC_THRESHOLD,
) -> tuple[str, GameMetadata | None]:
    """Rules 1-4 (3B-2) with the 3B-5 corrections, in this order:

    1. Exact normalized name or alternative name on the platform (never a prefix or
       a fuzzy match); none: ``not_found``.
    2. A generic name: ``generic_threshold`` or more different games named exactly
       the query, on any platform (fix 1): ``generic_name``.
    3. An edition, bundle or pack of a matched learnable game does not compete with
       it (fix 3); two or more matches left: ``ambiguous``.
    4. Only a main game, remake, remaster or port that is not an edition:
       ``unsupported_content``.
    5. Released: a past first release date and no pre-release or cancelled status
       (fix 2): ``unreleased``.
    6. A port or remaster with the name of its parent game IS that game (fix 4): the
       selected identity is the parent, with the platforms of both.
    """
    normalize = PlatformLexicalMatcher.normalize_text
    matches = [
        candidate
        for candidate in candidates
        if platform in candidate.platforms
        and query in {normalize(name) for name in (candidate.name, *candidate.aliases)}
    ]
    if not matches:
        return "not_found", None
    if _namesakes(query, candidates) >= generic_threshold:
        return "generic_name", None
    principals = {candidate.external_id for candidate in matches if _learnable(candidate)}
    matches = [candidate for candidate in matches if not _own_dependent(candidate, principals)]
    if len(matches) > 1:
        return "ambiguous", None
    (match,) = matches
    if not _learnable(match):
        return "unsupported_content", None
    if _unreleased(match, now):
        return "unreleased", None
    return "confirmed", _identity(match, candidates)


def _learnable(candidate: GameMetadata) -> bool:
    return candidate.content_type in LEARNABLE_CONTENT and not candidate.edition


def _own_dependent(candidate: GameMetadata, principals: set[str]) -> bool:
    """An edition, bundle or pack of one of the matched games (never of another one)."""
    return candidate.parent_external_id in principals and (
        candidate.edition or candidate.content_type in _OWN_DEPENDENTS
    )


def _namesakes(query: str, candidates: tuple[GameMetadata, ...]) -> int:
    """Different learnable games named exactly ``query`` (aliases do not count).

    A row derived from another counted row (a port, a remaster) is not another game.
    """
    normalize = PlatformLexicalMatcher.normalize_text
    named = [c for c in candidates if _learnable(c) and normalize(c.name) == query]
    ids = {candidate.external_id for candidate in named}
    return sum(candidate.parent_external_id not in ids for candidate in named)


def _unreleased(candidate: GameMetadata, now: float) -> bool:
    released = candidate.first_release_date
    return released is None or released > now or candidate.release_status in _UNRELEASED_STATUSES


def _identity(match: GameMetadata, candidates: tuple[GameMetadata, ...]) -> GameMetadata:
    """The parent game for a same-name port or remaster in the answer, else the match."""
    if match.content_type not in _SAME_GAME_VERSIONS or not match.parent_external_id:
        return match
    normalize = PlatformLexicalMatcher.normalize_text
    parent = next(
        (c for c in candidates if c.external_id == match.parent_external_id and _learnable(c)),
        None,
    )
    if parent is None or normalize(parent.name) != normalize(match.name):
        return match  # its own identity: never merged with a game it was not linked to
    platforms = tuple(dict.fromkeys((*parent.platforms, *match.platforms)))
    return replace(parent, platforms=platforms)


class MetadataTitleResolver(ITitleResolver):
    def __init__(
        self,
        provider: ScheduledMetadataProvider,
        registry: SqliteGameRegistry,
        *,
        budget: TitleResolutionBudget | None = None,
        title_ttl_seconds: int = 604800,
        clock: Callable[[], float] = time.time,
        generic_threshold: int = DEFAULT_GENERIC_THRESHOLD,
    ) -> None:
        if type(title_ttl_seconds) is not int or title_ttl_seconds <= 0:
            raise ValueError("The title cache expiry must be a positive integer")
        if type(generic_threshold) is not int or generic_threshold < 2:
            raise ValueError("The generic name threshold must be an integer of at least 2")
        self.provider = provider
        self.registry = registry
        self.budget = budget or TitleResolutionBudget()
        self.title_ttl_seconds = title_ttl_seconds
        self.clock = clock
        self.generic_threshold = generic_threshold
        self._run_queries = 0
        self._unavailable = False
        # ROB-3: each planned lot's share of the run budget, and what is left for others.
        self._quotas: dict[str, int] = {}
        self._pool: int | None = None
        self._plan: dict[str, int] = {}  # listing -> arrival index in the plan
        self._asked: set[str] = set()
        self._provider_spent = False
        with closing(sqlite3.connect(registry.database_path)) as connection, connection:
            connection.execute("""CREATE TABLE IF NOT EXISTS lot_title_resolutions (
                provider TEXT NOT NULL, query TEXT NOT NULL, platform TEXT NOT NULL,
                status TEXT NOT NULL, reason TEXT NOT NULL, resolved_at REAL NOT NULL,
                expires_at REAL NOT NULL, release_id TEXT,
                PRIMARY KEY(provider, query, platform))""")

    @property
    def queries_used(self) -> int:
        return self._run_queries

    @property
    def notice(self) -> str | None:
        """A run-level warning when IGDB rejected the credentials (never their values)."""
        return CREDENTIALS_REJECTED_NOTICE if self.provider.credentials_rejected else None

    def begin_run(self) -> None:
        self._run_queries = 0
        self._unavailable = False
        self._quotas = {}
        self._pool = None
        self._plan = {}
        self._asked = set()
        self._provider_spent = False

    async def resolve_titles(
        self, listing_id: str, candidates: tuple[TitleCandidate, ...]
    ) -> tuple[TitleResolution, ...]:
        normalize = PlatformLexicalMatcher.normalize_text
        self._release_skipped_shares(listing_id)
        listing_queries = 0
        done: dict[tuple[str, Platform | None], TitleResolution] = {}
        results: list[TitleResolution] = []
        for candidate in candidates:
            key = (normalize(candidate.title), candidate.platform)
            if key not in done:
                before = self.provider.queries_used
                resolution = await self._resolve(listing_id, *key, listing_queries)
                spent = max(0, self.provider.queries_used - before)
                self._draw_from_pool(listing_id, listing_queries, spent)
                listing_queries += spent
                self._run_queries += spent
                done[key] = resolution
            results.append(done[key])
        self._return_unused_share(listing_id, listing_queries)
        return tuple(results)

    def allocate(self, requests: tuple[tuple[str, tuple[TitleCandidate, ...]], ...]) -> None:
        """ROB-3: a fair, deterministic share of the run budget for each lot.

        1. Each lot's titles that need the provider: not free now (no platform, too
           short, known or cached cost nothing) and not already counted for an
           earlier lot (a title shared by two lots is asked once).
        2. Order: fewer such titles first; on a tie, the order of arrival.
        3. Turns: in that order, one request per lot and turn, never above the
           per-listing maximum or the lot's own titles, until the run budget left is
           shared out. Each lot then asks its titles in text order within its share.
        4. What no lot needs stays in a shared remainder; a lot that ends with part
           of its share unused gives it back, and so does a planned lot that is never
           asked (lots are asked in order of arrival). Any lot, planned or not, may draw from
           the remainder once its share is spent (the estimate does not run the game
           detector, so a lot may turn out to need more or less than planned).
        """
        normalize = PlatformLexicalMatcher.normalize_text
        counted: set[tuple[str, Platform | None]] = set()
        needs: list[int] = []
        for _listing_id, candidates in requests:
            need = 0
            for key in dict.fromkeys(
                (normalize(candidate.title), candidate.platform) for candidate in candidates
            ):
                if key in counted or self._free(*key) is not None:
                    continue
                counted.add(key)
                need += 1
            needs.append(min(need, self.budget.per_listing))
        left = max(0, self.budget.per_run - self._run_queries)
        shares = [0] * len(requests)
        order = sorted(range(len(requests)), key=lambda index: (needs[index], index))
        while left > 0 and any(shares[index] < needs[index] for index in order):
            for index in order:
                if left > 0 and shares[index] < needs[index]:
                    shares[index] += 1
                    left -= 1
        self._quotas = {}
        self._plan = {}
        self._asked = set()
        for index, (listing_id, _candidates) in enumerate(requests):
            self._quotas[listing_id] = self._quotas.get(listing_id, 0) + shares[index]
            self._plan.setdefault(listing_id, index)
        self._pool = left

    async def resolve_listings(
        self, requests: tuple[tuple[str, tuple[TitleCandidate, ...]], ...]
    ) -> tuple[ListingTitleOutcome, ...]:
        """ROB-3: allocate the shares, then ask each lot in order of arrival."""
        self.allocate(requests)
        outcomes = []
        for listing_id, candidates in requests:
            before = self._run_queries
            resolutions = await self.resolve_titles(listing_id, candidates)
            outcomes.append(
                ListingTitleOutcome(listing_id, resolutions, self._run_queries - before)
            )
        return tuple(outcomes)

    def _limit(self, listing_id: str) -> int:
        """Requests this listing may make: its share plus what no lot has used of the
        run budget, never above the per-listing maximum. Without a plan, the maximum."""
        if self._pool is None:
            return self.budget.per_listing
        return min(self.budget.per_listing, self._quotas.get(listing_id, 0) + self._pool)

    def _release_skipped_shares(self, listing_id: str) -> None:
        """Lots are asked in order of arrival: a planned lot before this one that was
        never asked (the detector did not leave it a lot) gives its share back."""
        self._asked.add(listing_id)
        position = self._plan.get(listing_id)
        if self._pool is None or position is None:
            return
        for other, index in self._plan.items():
            if index < position and other not in self._asked:
                self._asked.add(other)
                self._pool += self._quotas.get(other, 0)
                self._quotas[other] = 0

    def _return_unused_share(self, listing_id: str, used: int) -> None:
        share = self._quotas.get(listing_id)
        if self._pool is None or share is None or used >= share:
            return
        self._pool += share - used
        self._quotas[listing_id] = used

    def _draw_from_pool(self, listing_id: str, used: int, spent: int) -> None:
        """Requests beyond the listing's share come out of the shared remainder."""
        if self._pool is None or not spent:
            return
        share = self._quotas.get(listing_id, 0)
        beyond = max(0, used + spent - share) - max(0, used - share)
        self._pool = max(0, self._pool - beyond)

    def _free(self, query: str, platform: Platform | None) -> TitleResolution | None:
        """The answer when it costs no provider request, else None."""
        if platform is None or platform is Platform.UNKNOWN:
            return TitleResolution(query, platform, S.AMBIGUOUS, "no_platform")
        if len(query) < 2:
            return TitleResolution(query, platform, S.AMBIGUOUS, "too_short")
        known = self.registry.known_releases(query, platform)
        if len(known) == 1:
            return TitleResolution(query, platform, S.KNOWN, "local", known[0])
        if known:
            return TitleResolution(query, platform, S.AMBIGUOUS, "local_duplicates")
        return self._cached(query, platform)

    async def _resolve(
        self, listing_id: str, query: str, platform: Platform | None, listing_queries: int
    ) -> TitleResolution:
        if platform is None or platform is Platform.UNKNOWN:
            return TitleResolution(query, platform, S.AMBIGUOUS, "no_platform")
        if len(query) < 2:
            return TitleResolution(query, platform, S.AMBIGUOUS, "too_short")
        known = self.registry.known_releases(query, platform)
        if len(known) == 1:
            return TitleResolution(query, platform, S.KNOWN, "local", known[0])
        if known:
            return TitleResolution(query, platform, S.AMBIGUOUS, "local_duplicates")
        cached = self._cached(query, platform)
        if cached is not None:
            return cached
        if self._unavailable:
            return TitleResolution(query, platform, S.UNAVAILABLE, "provider_unavailable")
        if self._run_queries >= self.budget.per_run or listing_queries >= self._limit(listing_id):
            return TitleResolution(query, platform, S.DEFERRED, "budget")
        status, candidates, selected = await self._search(query, platform)
        try:
            outcome = self.registry.learn_lot_title(
                listing_id, query, platform, status, candidates, selected
            )
        except (sqlite3.Error, ValueError):
            return TitleResolution(query, platform, S.UNAVAILABLE, "registry_error")
        resolution = TitleResolution(
            query, platform, _BY_OUTCOME[outcome.status], outcome.reason, outcome.entry
        )
        if resolution.status is S.DEFERRED and self._provider_spent:
            resolution = replace(resolution, reason="budget")
        if resolution.status in _CACHED:
            self._remember(resolution)
        return resolution

    async def _search(
        self, query: str, platform: Platform
    ) -> tuple[str, tuple[GameMetadata, ...], GameMetadata | None]:
        try:
            candidates = await self.provider.search(query)
        except MetadataTruncated:
            return "truncated", (), None
        except MetadataBudgetExhausted:
            self._provider_spent = True  # ROB-3: reported as a budget deferral
            return "deferred", (), None
        except MetadataDeferred:
            return "deferred", (), None
        except Exception:  # MetadataUnavailable or any other failure: never escapes
            self._unavailable = True
            return "unavailable", (), None
        status, selected = select_title_match(
            query,
            platform,
            candidates,
            now=self.clock(),
            generic_threshold=self.generic_threshold,
        )
        return status, candidates, selected

    def _cached(self, query: str, platform: Platform) -> TitleResolution | None:
        with closing(sqlite3.connect(self.registry.database_path)) as connection:
            row = connection.execute(
                """SELECT status, reason, release_id FROM lot_title_resolutions
                   WHERE provider=? AND query=? AND platform=? AND expires_at>?""",
                (self.provider.provider_name, query, platform.value, self.clock()),
            ).fetchone()
        if row is None:
            return None
        status, reason, release_id = S(row[0]), row[1], row[2]
        if status not in (S.LEARNED, S.KNOWN):
            return TitleResolution(query, platform, status, reason)
        # An identity answer carries its entry; if that release is gone, ask again.
        entry = self.registry.confirmed_release(release_id) if release_id else None
        if entry is None:
            return None
        return TitleResolution(query, platform, status, reason, entry)

    def _remember(self, resolution: TitleResolution) -> None:
        if resolution.platform is None:
            return
        now = self.clock()
        identity = resolution.entry.release_identity if resolution.entry else None
        with closing(sqlite3.connect(self.registry.database_path)) as connection, connection:
            connection.execute(
                "INSERT OR REPLACE INTO lot_title_resolutions VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    self.provider.provider_name,
                    resolution.title,
                    resolution.platform.value,
                    resolution.status.value,
                    resolution.reason,
                    now,
                    now + self.title_ttl_seconds,
                    identity.release_id if identity else None,
                ),
            )
