"""Deterministic canonical search-plan generation use case."""

from dataclasses import dataclass

from application.interfaces.candidate_search import SearchQuery
from application.interfaces.search_orchestrator import SearchPlan
from application.interfaces.search_plan_generator import (
    GameSearchTarget,
    ISearchPlanGenerator,
    SearchPlanGenerationError,
    SearchPlanGenerationRequest,
    SearchPlanGenerationResult,
    SearchPlanGenerationStrategy,
    SearchPlanLimitExceededError,
    UnknownGameSearchTargetError,
)
from domain.entities.detected_game import Platform
from domain.entities.game_catalog_entry import GameCatalogEntry
from domain.entities.game_record import MediaFormat
from domain.entities.search_coverage import MarketplaceCategory
from domain.interfaces.game_catalog import IGameCatalog


@dataclass(frozen=True)
class _CatalogIdentity:
    canonical_name: str
    platform: Platform


@dataclass(frozen=True)
class _SearchQueryKey:
    normalized_keywords: str
    latitude: float
    longitude: float
    max_results: int


class DefaultSearchPlanGenerator(ISearchPlanGenerator):
    """Generate canonical-title plans or category discovery without catalog lookup."""

    def __init__(self, game_catalog: IGameCatalog) -> None:
        if not isinstance(game_catalog, IGameCatalog):
            raise TypeError("game_catalog must be IGameCatalog")
        self.game_catalog = game_catalog

    def generate(
        self,
        request: SearchPlanGenerationRequest,
    ) -> SearchPlanGenerationResult:
        """Resolve every target and return an atomic canonical query plan."""
        if not isinstance(request, SearchPlanGenerationRequest):
            raise TypeError("request must be SearchPlanGenerationRequest")
        if request.strategy is SearchPlanGenerationStrategy.DISCOVERY:
            return self._generate_discovery(request)
        if request.strategy is not SearchPlanGenerationStrategy.CANONICAL_ONLY:
            raise SearchPlanGenerationError(
                f"Unsupported search plan generation strategy: {request.strategy!r}"
            )

        catalog_entries = self.game_catalog.list_games()
        catalog_index = self._build_catalog_index(catalog_entries)
        resolved_entries = [
            self._resolve_target(target, catalog_index)
            for target in request.targets
        ]

        unique_queries: list[SearchQuery] = []
        seen_queries: set[_SearchQueryKey] = set()
        for entry in resolved_entries:
            query = self._build_query(entry, request)
            query_key = self._query_key(query)
            if query_key in seen_queries:
                continue
            seen_queries.add(query_key)
            unique_queries.append(query)

        if len(unique_queries) > request.max_queries:
            raise SearchPlanLimitExceededError(
                "Search plan limit exceeded: "
                f"limit={request.max_queries}, "
                f"unique_queries={len(unique_queries)}"
            )

        plan = SearchPlan(tuple(unique_queries))
        return SearchPlanGenerationResult(
            plan=plan,
            targets_received=len(request.targets),
            queries_generated=len(unique_queries),
            duplicate_queries_removed=len(request.targets) - len(unique_queries),
        )

    @staticmethod
    def _generate_discovery(request: SearchPlanGenerationRequest) -> SearchPlanGenerationResult:
        # 5-1: free-text lot searches first, then the platform searches, all in the
        # same consoles/video-games category. Nothing at all means one category-wide
        # search (only reachable without the CLI configuration, which requires one).
        category = MarketplaceCategory.CONSOLES_AND_VIDEO_GAMES
        lot_queries = tuple(SearchQuery(
            keywords=search.text, latitude=request.latitude, longitude=request.longitude,
            max_results=request.max_results, category=category, max_pages=search.pages,
            platform_label=search.platform_label, free_text=True,
        ) for search in request.lot_searches)
        platform_keywords = [platform.value for platform in request.discovery_platforms]
        if not platform_keywords and not lot_queries:
            platform_keywords = [""]
        unique_keywords = tuple(dict.fromkeys(platform_keywords))
        platform_queries = tuple(SearchQuery(
            keywords=keyword, latitude=request.latitude, longitude=request.longitude,
            max_results=request.max_results, category=category,
        ) for keyword in unique_keywords)
        queries = lot_queries + platform_queries
        if len(queries) > request.max_queries:
            raise SearchPlanLimitExceededError("Discovery queries exceed max_queries")
        received = len(lot_queries) + len(platform_keywords)
        return SearchPlanGenerationResult(
            plan=SearchPlan(queries), targets_received=received,
            queries_generated=len(queries), duplicate_queries_removed=received - len(queries),
        )

    @staticmethod
    def _build_catalog_index(
        catalog_entries: object,
    ) -> dict[_CatalogIdentity, GameCatalogEntry]:
        if not isinstance(catalog_entries, tuple):
            raise SearchPlanGenerationError(
                "game catalog must return tuple[GameCatalogEntry, ...]"
            )

        catalog_index: dict[_CatalogIdentity, GameCatalogEntry] = {}
        for index, entry in enumerate(catalog_entries):
            if not isinstance(entry, GameCatalogEntry):
                raise SearchPlanGenerationError(
                    f"game catalog entry at index {index} must be GameCatalogEntry"
                )
            if entry.release_identity is not None and (
                entry.release_identity.edition != "standard"
                or entry.release_identity.media_format is not MediaFormat.PHYSICAL
            ):
                continue
            identity = _CatalogIdentity(
                canonical_name=DefaultSearchPlanGenerator._normalize_name(
                    entry.canonical_name
                ),
                platform=entry.platform,
            )
            if identity in catalog_index:
                raise SearchPlanGenerationError(
                    "game catalog contains duplicate identity: "
                    f"{entry.canonical_name!r} / {entry.platform.value}"
                )
            catalog_index[identity] = entry
        return catalog_index

    @staticmethod
    def _resolve_target(
        target: GameSearchTarget,
        catalog_index: dict[_CatalogIdentity, GameCatalogEntry],
    ) -> GameCatalogEntry:
        identity = _CatalogIdentity(
            canonical_name=DefaultSearchPlanGenerator._normalize_name(
                target.canonical_name
            ),
            platform=target.platform,
        )
        try:
            return catalog_index[identity]
        except KeyError as error:
            raise UnknownGameSearchTargetError(
                "Unknown game search target: "
                f"{target.canonical_name!r} / {target.platform.value}"
            ) from error

    @staticmethod
    def _build_query(
        entry: GameCatalogEntry,
        request: SearchPlanGenerationRequest,
    ) -> SearchQuery:
        keywords = DefaultSearchPlanGenerator._normalize_spaces(
            f"{entry.canonical_name} {entry.platform.value}"
        )
        return SearchQuery(
            keywords=keywords,
            latitude=request.latitude,
            longitude=request.longitude,
            max_results=request.max_results,
        )

    @staticmethod
    def _query_key(query: SearchQuery) -> _SearchQueryKey:
        return _SearchQueryKey(
            normalized_keywords=DefaultSearchPlanGenerator._normalize_name(
                query.keywords
            ),
            latitude=query.latitude,
            longitude=query.longitude,
            max_results=query.max_results,
        )

    @staticmethod
    def _normalize_name(value: str) -> str:
        return DefaultSearchPlanGenerator._normalize_spaces(value).casefold()

    @staticmethod
    def _normalize_spaces(value: str) -> str:
        return " ".join(value.strip().split())
