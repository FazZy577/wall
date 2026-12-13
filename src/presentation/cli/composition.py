"""Composition root and owned lifecycle for the operational pipeline."""

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from functools import partial

from application.interfaces.catalog_discovery_recorder import (
    NullCatalogDiscoveryRecorder,
)
from application.interfaces.game_metadata import IUnknownGameResolver
from application.interfaces.listing_observation_recorder import (
    IListingObservationRecorder,
    NullListingObservationRecorder,
)
from application.interfaces.search_orchestrator import ISearchOrchestrator
from application.interfaces.search_plan_generator import ISearchPlanGenerator
from application.interfaces.title_resolver import ITitleResolver, TitleResolutionBudget
from application.use_cases.default_lot_opportunity_scanner import (
    DefaultLotOpportunityScanner,
)
from application.use_cases.default_opportunity_scanner import (
    DefaultOpportunityScanner,
)
from application.use_cases.default_search_orchestrator import (
    DefaultSearchOrchestrator,
)
from application.use_cases.default_search_plan_generator import (
    DefaultSearchPlanGenerator,
)
from domain.entities.resale_economics import (
    AcquisitionCostModel,
    ResaleAbsoluteCosts,
    ResaleEconomicPolicy,
)
from domain.interfaces.game_catalog import IGameCatalog
from domain.interfaces.game_names import IGameNameSource
from domain.interfaces.market_price_estimator import IMarketPriceEstimator
from domain.interfaces.marketplace_search import IMarketplaceSearch
from domain.interfaces.outlier_removal import IOutlierRemoval
from domain.interfaces.request_pacer import IRequestPacer
from infrastructure.analyzers.default_lot_opportunity_analyzer import (
    DefaultLotOpportunityAnalyzer,
)
from infrastructure.catalogs.packaged_game_catalog import PackagedGameCatalog
from infrastructure.catalogs.sqlite_game_registry import SqliteGameRegistry
from infrastructure.classifiers.rule_based_candidate_eligibility_policy import (
    RuleBasedCandidateEligibilityPolicy,
)
from infrastructure.collectors.wallapop_price_collector import (
    WallapopPriceCollector,
)
from infrastructure.dataset_builders.default_price_dataset_builder import (
    DefaultPriceDatasetBuilder,
)
from infrastructure.detectors.default_arbitrage_opportunity_detector import (
    DefaultArbitrageOpportunityDetector,
)
from infrastructure.detectors.fuzzy_game_detector import FuzzyGameDetector
from infrastructure.discovery.sqlite_catalog_discovery_recorder import (
    SqliteCatalogDiscoveryRecorder,
)
from infrastructure.estimators.default_market_price_estimator import (
    DefaultMarketPriceEstimator,
)
from infrastructure.estimators.typical_market_price_estimator import (
    TypicalMarketPriceEstimator,
)
from infrastructure.estimators.undercut_market_price_estimator import (
    UndercutMarketPriceEstimator,
)
from infrastructure.filters.rule_based_comparable_filter import (
    RuleBasedComparableFilter,
)
from infrastructure.marketplaces.request_pacer import RequestPacer
from infrastructure.marketplaces.wallapop.adapter import (
    WallapopCandidateSearchAdapter,
)
from infrastructure.marketplaces.wallapop.playwright_client import (
    WallapopPlaywrightClient,
)
from infrastructure.matching.candidate_identity import needs_identity_resolution
from infrastructure.metadata.igdb import IgdbMetadataProvider
from infrastructure.metadata.resolver import VerifiedMetadataResolver
from infrastructure.metadata.scheduled_provider import ScheduledMetadataProvider
from infrastructure.metadata.title_resolver import MetadataTitleResolver
from infrastructure.outliers.default_outlier_removal import DefaultOutlierRemoval
from infrastructure.outliers.resale_outlier_removal import ResaleOutlierRemoval
from infrastructure.rankers.default_opportunity_ranker import (
    DefaultOpportunityRanker,
)
from infrastructure.statistics.default_price_statistics import (
    DefaultPriceStatistics,
)
from presentation.cli.config import AppConfig

# 3B-3: one warning per run when metadata is on but IGDB cannot be used. Fixed
# text: it never carries a credential value, only says which feature is off.
NO_CREDENTIALS_NOTICE = (
    "IGDB no disponible: sin credenciales; los juegos desconocidos no se aprenden"
)


@dataclass(frozen=True)
class OperationalRuntime:
    """Immutable public entry points produced by one composition call."""

    plan_generator: ISearchPlanGenerator
    search_orchestrator: ISearchOrchestrator
    # ROB-2: kept so an internal error can still report how many requests were made.
    request_pacer: IRequestPacer | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.plan_generator, ISearchPlanGenerator):
            raise TypeError("plan_generator must implement ISearchPlanGenerator")
        if not isinstance(self.search_orchestrator, ISearchOrchestrator):
            raise TypeError("search_orchestrator must implement ISearchOrchestrator")


def build_operational_runtime(
    config: AppConfig,
    marketplace_search: IMarketplaceSearch,
    request_pacer: IRequestPacer | None = None,
) -> OperationalRuntime:
    """Build an independent runtime without owning the external dependency."""
    if not isinstance(config, AppConfig):
        raise TypeError("config must be AppConfig")
    if not isinstance(marketplace_search, IMarketplaceSearch):
        raise TypeError("marketplace_search must implement IMarketplaceSearch")

    catalog: IGameCatalog
    game_names: IGameNameSource
    observation_recorder: IListingObservationRecorder = NullListingObservationRecorder()
    if config.persistence.enabled:
        sqlite_recorder = SqliteCatalogDiscoveryRecorder(config.persistence.database_path)
        sqlite_recorder.initialize()
        observation_recorder = sqlite_recorder
        registry = SqliteGameRegistry(sqlite_recorder.database_path)
        if config.persistence.seed_catalog and not registry.list_games():
            registry.import_seed(PackagedGameCatalog().list_games())
        catalog = game_names = registry
    else:
        catalog = game_names = PackagedGameCatalog()
    plan_generator = DefaultSearchPlanGenerator(catalog)
    game_detector = FuzzyGameDetector(catalog)
    comparable_filter = RuleBasedComparableFilter(game_names=game_names)
    price_collector = WallapopPriceCollector(
        marketplace_search=marketplace_search,
        game_detector=game_detector,
        comparable_filter=comparable_filter,
        observation_recorder=observation_recorder,
    )
    dataset_builder = DefaultPriceDatasetBuilder()
    statistics = DefaultPriceStatistics()
    outlier_removal: IOutlierRemoval
    market_estimator: IMarketPriceEstimator
    if config.pricing.method == "typical":
        typical_parameters = config.pricing.typical_parameters()
        outlier_removal = ResaleOutlierRemoval(typical_parameters, statistics)
        market_estimator = TypicalMarketPriceEstimator(typical_parameters)
    elif config.pricing.method == "undercut_cheapest":
        # 7-1: same junk cut and upper fence as typical, then the user's rule.
        outlier_removal = ResaleOutlierRemoval(config.pricing.typical_parameters(), statistics)
        market_estimator = UndercutMarketPriceEstimator(config.pricing.undercut_parameters())
    else:
        outlier_removal = DefaultOutlierRemoval()
        market_estimator = DefaultMarketPriceEstimator()

    absolute_costs_by_currency = {
        currency.currency: ResaleAbsoluteCosts(
            quick_sale_discount_per_item=currency.quick_sale_discount_per_item,
            fixed_selling_cost_per_item=currency.fixed_selling_cost_per_item,
            acquisition_overhead=currency.acquisition_overhead,
            acquisition_shipping_cost=currency.acquisition_shipping_cost,
        )
        for currency in config.economics.currencies
    }
    # No [economics.acquisition] section: no Protection; per-currency shipping only.
    acquisition = (
        AcquisitionCostModel()
        if config.economics.acquisition is None
        else config.economics.acquisition.cost_model()
    )
    individual_min_net_profit_by_currency = {
        currency.currency: currency.individual_min_net_profit
        for currency in config.economics.currencies
    }
    lot_min_net_profit_by_currency = {
        currency.currency: currency.lot_min_net_profit
        for currency in config.economics.currencies
    }
    economic_policy = ResaleEconomicPolicy(
        absolute_costs_by_currency=absolute_costs_by_currency,
        selling_fee_rate=config.economics.selling_fee_rate,
        safety_buffer_rate=config.economics.safety_buffer_rate,
        acquisition=acquisition,
    )
    arbitrage_detector = DefaultArbitrageOpportunityDetector(
        economic_policy=economic_policy,
        min_net_profit_by_currency=individual_min_net_profit_by_currency,
        min_net_profit_margin_percent=(
            config.economics.individual_min_net_profit_margin_percent
        ),
        min_confidence_score=config.economics.individual_min_confidence_score,
    )
    lot_analyzer = DefaultLotOpportunityAnalyzer(
        economic_policy=economic_policy,
        min_net_profit_by_currency=lot_min_net_profit_by_currency,
        min_net_profit_margin_percent=config.economics.lot_min_net_profit_margin_percent,
        min_aggregate_confidence_score=config.economics.lot_min_aggregate_confidence_score,
    )
    opportunity_ranker = DefaultOpportunityRanker()

    opportunity_scanner = DefaultOpportunityScanner(
        game_detector=game_detector,
        price_collector=price_collector,
        dataset_builder=dataset_builder,
        statistics=statistics,
        outlier_removal=outlier_removal,
        market_estimator=market_estimator,
        arbitrage_detector=arbitrage_detector,
        opportunity_ranker=opportunity_ranker,
        latitude=config.location.latitude,
        longitude=config.location.longitude,
    )
    lot_opportunity_scanner = DefaultLotOpportunityScanner(
        game_detector=game_detector,
        price_collector=price_collector,
        dataset_builder=dataset_builder,
        statistics=statistics,
        outlier_removal=outlier_removal,
        market_estimator=market_estimator,
        lot_analyzer=lot_analyzer,
        latitude=config.location.latitude,
        longitude=config.location.longitude,
    )
    candidate_search = WallapopCandidateSearchAdapter(marketplace_search)
    candidate_eligibility_policy = RuleBasedCandidateEligibilityPolicy()
    unknown_game_resolver: IUnknownGameResolver | None = None
    title_resolver: ITitleResolver | None = None
    title_resolution_notice: str | None = None
    if config.metadata.enabled:
        assert isinstance(catalog, SqliteGameRegistry)
        # 3B-5: a stray space or newline in a variable made Twitch refuse the token.
        client_id = os.environ.get("IGDB_CLIENT_ID", "").strip()
        client_secret = os.environ.get("IGDB_CLIENT_SECRET", "").strip()
        scheduled_provider = ScheduledMetadataProvider(
            IgdbMetadataProvider(client_id, client_secret),
            catalog.database_path, config.metadata.provider,
            # ROB-3: lot titles have their own budget on top of the single listings' one,
            # so a run full of lots never leaves the single listings without requests.
            max_queries=config.metadata.max_queries_per_scan
            + (config.metadata.lot_titles_per_run if client_id and client_secret else 0),
            metadata_ttl_seconds=config.metadata.metadata_ttl_seconds,
            pending_retry_seconds=config.metadata.pending_retry_seconds,
            error_retry_seconds=config.metadata.error_retry_seconds,
        )
        unknown_game_resolver = VerifiedMetadataResolver(
            scheduled_provider, catalog, game_detector, candidate_eligibility_policy,
            schedule=scheduled_provider,
            game_names=game_names,
            # Reserve half for fresh observations when the budget permits it.
            maintenance_limit=min(config.metadata.maintenance_limit, max(1, config.metadata.max_queries_per_scan // 2)),
        )
        if client_id and client_secret:
            # Same scheduled provider (cache, lease, run budget) and registry as B09.
            title_resolver = MetadataTitleResolver(
                scheduled_provider,
                catalog,
                budget=TitleResolutionBudget(
                    per_run=config.metadata.lot_titles_per_run,
                    per_listing=config.metadata.lot_titles_per_listing,
                ),
                title_ttl_seconds=config.metadata.lot_title_ttl_seconds,
                generic_threshold=config.metadata.lot_title_generic_threshold,
            )
        else:
            title_resolution_notice = NO_CREDENTIALS_NOTICE
    catalog_discovery_recorder = NullCatalogDiscoveryRecorder()
    search_orchestrator = DefaultSearchOrchestrator(
        candidate_search=candidate_search,
        game_detector=game_detector,
        candidate_eligibility_policy=candidate_eligibility_policy,
        opportunity_scanner=opportunity_scanner,
        lot_opportunity_scanner=lot_opportunity_scanner,
        catalog_discovery_recorder=catalog_discovery_recorder,
        observation_recorder=observation_recorder,
        unknown_game_resolver=unknown_game_resolver,
        identity_needs_resolution=partial(needs_identity_resolution, game_names=game_names),
        title_resolver=title_resolver,
        title_resolution_notice=title_resolution_notice,
        request_pacer=request_pacer,
    )

    return OperationalRuntime(
        plan_generator=plan_generator,
        search_orchestrator=search_orchestrator,
        request_pacer=request_pacer,
    )


@asynccontextmanager
async def open_operational_runtime(
    config: AppConfig,
) -> AsyncIterator[OperationalRuntime]:
    """Open one owned marketplace client and yield its composed runtime."""
    if not isinstance(config, AppConfig):
        raise TypeError("config must be AppConfig")

    # ROB-1: one pacer per run, shared by every Wallapop request (candidate
    # searches, their pages and the comparables searches).
    pacer = RequestPacer(
        config.wallapop.request_delay,
        config.wallapop.request_jitter,
        config.wallapop.max_requests_per_run,
    )
    async with WallapopPlaywrightClient(
        pacer=pacer,
        timeout_ms=config.wallapop.timeout_ms,
        max_pages=config.wallapop.max_pages,
        headless=config.wallapop.headless,
        debug_response_dir=None,
    ) as client:
        yield build_operational_runtime(config, client, pacer)
