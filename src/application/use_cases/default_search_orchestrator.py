"""Sequential and deterministic search orchestration use case."""

import logging
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime

from application.interfaces.candidate_search import (
    CandidateSearchResult,
    ICandidateSearch,
    QueryScan,
    SearchQuery,
)
from application.interfaces.catalog_discovery_recorder import (
    ICatalogDiscoveryRecorder,
    NullCatalogDiscoveryRecorder,
)
from application.interfaces.detected_candidate import DetectedCandidate
from application.interfaces.game_metadata import (
    IUnknownGameResolver,
    MetadataBudgetExhausted,
    MetadataDeferred,
)
from application.interfaces.listing_observation_recorder import (
    IdentificationStatus,
    IListingObservationRecorder,
    ListingObservation,
    NullListingObservationRecorder,
)
from application.interfaces.lot_opportunity_scanner import (
    ILotOpportunityScanner,
    LotScanResult,
)
from application.interfaces.opportunity_scanner import (
    IOpportunityScanner,
    ScanResult,
)
from application.interfaces.search_orchestrator import (
    CandidateItemFailureRecord,
    CandidateRoutingFailure,
    CandidateRoutingFailureKind,
    CandidateRoutingRecord,
    ISearchOrchestrator,
    ListingTitleResolutions,
    PlatformHintMeasure,
    SearchOrchestrationResult,
    SearchPlan,
    SearchQueryFailure,
    SearchRunStatus,
    SearchRunSummary,
    SearchTitleUse,
    TitleResolutionSummary,
)
from application.interfaces.title_resolver import ITitleResolver, TitleResolutionStatus
from domain.entities.candidate_classification import (
    CandidateClassification,
    CandidateClassificationReason,
    CandidateDisposition,
)
from domain.entities.candidate_listing import CandidateListing
from domain.entities.detected_game import DetectedGame, Platform
from domain.entities.request_run import RunStatusReport
from domain.entities.search_coverage import (
    MarketplaceCategory,
    MarketplaceSearchFailure,
    SearchCoverage,
    SearchStopReason,
)
from domain.entities.title_candidates import (
    TitleCandidate,
    extract_title_candidates,
    is_lot_title,
)
from domain.interfaces.candidate_eligibility_policy import (
    ICandidateEligibilityPolicy,
)
from domain.interfaces.game_detector import IGameDetector, ListingText
from domain.interfaces.request_pacer import IRequestPacer

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class _SearchQueryKey:
    normalized_keywords: str
    latitude: float
    longitude: float
    max_results: int
    category: MarketplaceCategory | None


class DefaultSearchOrchestrator(ISearchOrchestrator):
    """Coordinate candidate search, detection, and existing scanner use cases."""

    def __init__(
        self,
        candidate_search: ICandidateSearch,
        game_detector: IGameDetector,
        candidate_eligibility_policy: ICandidateEligibilityPolicy,
        opportunity_scanner: IOpportunityScanner,
        lot_opportunity_scanner: ILotOpportunityScanner,
        catalog_discovery_recorder: ICatalogDiscoveryRecorder | None = None,
        observation_recorder: IListingObservationRecorder | None = None,
        unknown_game_resolver: IUnknownGameResolver | None = None,
        identity_needs_resolution: Callable[[CandidateListing, tuple[DetectedGame, ...]], bool] | None = None,
        title_resolver: ITitleResolver | None = None,
        title_resolution_notice: str | None = None,
        request_pacer: IRequestPacer | None = None,
    ) -> None:
        # ROB-1: the gate of every marketplace request; read here to stop the run.
        self.request_pacer = request_pacer
        self.unknown_game_resolver = unknown_game_resolver
        # 3B-3: unknown titles of a lot, resolved before the policy classifies it.
        self.title_resolver = title_resolver
        self.title_resolution_notice = title_resolution_notice
        self.identity_needs_resolution = identity_needs_resolution
        self.candidate_search = candidate_search
        self.observation_recorder = (
            observation_recorder if observation_recorder is not None
            else NullListingObservationRecorder()
        )
        self.game_detector = game_detector
        self.candidate_eligibility_policy = candidate_eligibility_policy
        self.opportunity_scanner = opportunity_scanner
        self.lot_opportunity_scanner = lot_opportunity_scanner
        self.catalog_discovery_recorder = (
            NullCatalogDiscoveryRecorder()
            if catalog_discovery_recorder is None
            else catalog_discovery_recorder
        )

    def _identity_is_partial(self, listing: CandidateListing, games: tuple[DetectedGame, ...]) -> bool:
        if self.identity_needs_resolution is not None:
            return self.identity_needs_resolution(listing, games)
        return (self.unknown_game_resolver is not None
                and self.unknown_game_resolver.needs_resolution(listing, games))

    async def execute(self, plan: SearchPlan) -> SearchOrchestrationResult:
        """Execute one plan sequentially with execution-local state."""
        if not isinstance(plan, SearchPlan):
            raise TypeError("plan must be SearchPlan")

        start_time = time.perf_counter()
        run_id = uuid.uuid4().hex
        query_scans: list[QueryScan] = []
        routing_failures: list[CandidateRoutingFailure] = []
        if self.unknown_game_resolver is not None:
            try:
                maintenance_failures = await self.unknown_game_resolver.begin_run()
                routing_failures.extend(CandidateRoutingFailure(
                    listing_id=listing_id, kind=CandidateRoutingFailureKind.METADATA_RESOLUTION_ERROR,
                    reason="Scheduled metadata refresh failed; stored observations remain pending",
                    error_type="MetadataMaintenanceError", error_message="Metadata refresh unavailable",
                ) for listing_id in maintenance_failures)
            except Exception as error:
                routing_failures.append(CandidateRoutingFailure(
                    listing_id=None, kind=CandidateRoutingFailureKind.METADATA_MAINTENANCE_ERROR,
                    reason="Metadata maintenance failed; current candidate processing continues",
                    error_type=type(error).__name__, error_message="Metadata schedule unavailable",
                ))
        if self.title_resolver is not None:
            self.title_resolver.begin_run()
        if self.title_resolution_notice is not None:
            logger.warning("%s", self.title_resolution_notice)
        lot_title_resolutions: list[ListingTitleResolutions] = []
        logger.info("Starting search plan with %d queries", len(plan.queries))

        unique_queries, duplicate_queries = self._deduplicate_queries(plan)
        candidates_received: list[CandidateListing] = []
        source_queries: dict[str, str] = {}
        query_failures: list[SearchQueryFailure] = []
        item_failures: list[CandidateItemFailureRecord] = []
        total_items_received = 0
        searches_run = 0
        # 5-1: per search, and the searches in which each listing appeared.
        summaries: list[SearchRunSummary] = []
        appearances: dict[str, list[str]] = {}

        for query_index, query in unique_queries:
            # ROB-1: after a block, an error or the budget, no further search starts.
            if self._run_stopped():
                break
            searches_run += 1
            requests_before = self._requests_made()
            query_started_at = datetime.now(UTC)
            logger.info("Executing candidate query at index %d", query_index)
            try:
                search_result = await self.candidate_search.search_candidates(query)
            except Exception as error:
                summaries.append(self._search_summary(query_index, query, "failed", requests_before))
                coverage = (
                    error.coverage if isinstance(error, MarketplaceSearchFailure)
                    else SearchCoverage(stop_reason=SearchStopReason.ERROR)
                )
                await self._record_query_scan(
                    QueryScan(run_id, query_index, query, coverage, query_started_at,
                              datetime.now(UTC), type(error).__name__),
                    query_scans, routing_failures,
                )
                query_failures.append(
                    self._query_failure(query, query_index, error)
                )
                logger.warning(
                    "Candidate query failed at index %d: type=%s",
                    query_index,
                    type(error).__name__,
                )
                continue

            if not isinstance(search_result, CandidateSearchResult):
                summaries.append(self._search_summary(query_index, query, "failed", requests_before))
                await self._record_query_scan(
                    QueryScan(run_id, query_index, query, SearchCoverage(stop_reason=SearchStopReason.ERROR),
                              query_started_at, datetime.now(UTC), "TypeError"),
                    query_scans, routing_failures,
                )
                query_failures.append(
                    SearchQueryFailure(
                        query=query,
                        query_index=query_index,
                        reason="Candidate search failed",
                        error_type="TypeError",
                        error_message=(
                            "candidate search returned "
                            f"{type(search_result).__name__}, expected "
                            "CandidateSearchResult"
                        ),
                    )
                )
                logger.warning(
                    "Candidate query returned an invalid result at index %d: type=%s",
                    query_index,
                    type(search_result).__name__,
                )
                continue

            if search_result.query != query:
                summaries.append(self._search_summary(query_index, query, "failed", requests_before))
                await self._record_query_scan(
                    QueryScan(run_id, query_index, query, SearchCoverage(stop_reason=SearchStopReason.ERROR),
                              query_started_at, datetime.now(UTC), "ValueError"),
                    query_scans, routing_failures,
                )
                query_failures.append(
                    SearchQueryFailure(
                        query=query,
                        query_index=query_index,
                        reason="Candidate search failed",
                        error_type="ValueError",
                        error_message="candidate search result query does not match",
                    )
                )
                logger.warning(
                    "Candidate query returned mismatched context at index %d",
                    query_index,
                )
                continue

            total_items_received += search_result.total_items_received
            await self._record_query_scan(
                QueryScan(run_id, query_index, query, search_result.coverage,
                          query_started_at, datetime.now(UTC)),
                query_scans, routing_failures,
            )
            candidates_received.extend(search_result.candidates)
            repeated = 0
            for candidate in search_result.candidates:
                source_queries.setdefault(candidate.listing_id, query.keywords)
                seen_in = appearances.setdefault(candidate.listing_id, [])
                if seen_in:
                    repeated += 1
                if query.keywords not in seen_in:
                    seen_in.append(query.keywords)
            listings = len(search_result.candidates)
            summaries.append(self._search_summary(
                query_index, query, "done", requests_before,
                listings, listings - repeated, repeated,
            ))
            item_failures.extend(
                CandidateItemFailureRecord(
                    query=query,
                    query_index=query_index,
                    failure=failure,
                )
                for failure in search_result.failures
            )

        summaries.extend(
            SearchRunSummary(index, query, "not_run", 0 if self.request_pacer is not None else None)
            for index, query in unique_queries[searches_run:]
        )
        labels = {query.keywords: query.platform_label for _, query in unique_queries}
        own_platform: dict[str, bool] = {}

        unique_candidates, duplicate_candidates = self._deduplicate_candidates(
            candidates_received
        )
        logger.info(
            "Candidate search produced %d unique candidates",
            len(unique_candidates),
        )

        # ROB-3: before any lot is asked, share the run budget fairly among them.
        self._allocate_lot_title_budget(unique_candidates)
        budget_deferred = 0

        individual_candidates: list[DetectedCandidate] = []
        lot_candidates: list[DetectedCandidate] = []
        ignored_candidates: list[CandidateRoutingRecord] = []
        ambiguous_candidates: list[CandidateRoutingRecord] = []
        undetected_candidates = 0

        for listing in unique_candidates:
            try:
                detected_games = self.game_detector.detect_games(
                    ListingText(
                        title=listing.title,
                        description=listing.description,
                    )
                )
                detected_candidate = DetectedCandidate(
                    listing=listing,
                    detected_games=tuple(detected_games),
                )
            except Exception as error:
                routing_failures.append(
                    self._routing_failure(
                        listing_id=listing.listing_id,
                        kind=CandidateRoutingFailureKind.GAME_DETECTION_ERROR,
                        reason="Game detection failed",
                        error=error,
                    )
                )
                undetected_candidates += 1
                await self._record_observation(
                    listing, (), None, source_queries[listing.listing_id], routing_failures, error
                )
                logger.warning(
                    "Game detection failed for candidate: type=%s",
                    type(error).__name__,
                )
                continue

            lot_title = is_lot_title(listing.title)
            if self.title_resolver is not None and lot_title:
                detected_candidate = await self._resolve_lot_titles(
                    self.title_resolver, detected_candidate, lot_title_resolutions, routing_failures
                )

            try:
                classification = self.candidate_eligibility_policy.classify(
                    listing,
                    detected_candidate.detected_games,
                )
                if not isinstance(classification, CandidateClassification):
                    raise TypeError(
                        "candidate eligibility policy returned an invalid classification"
                    )
            except Exception as error:
                routing_failures.append(
                    self._routing_failure(
                        listing_id=listing.listing_id,
                        kind=CandidateRoutingFailureKind.CANDIDATE_CLASSIFICATION_ERROR,
                        reason="Candidate classification failed",
                        error=error,
                    )
                )
                undetected_candidates += 1
                await self._record_observation(
                    listing, detected_candidate.detected_games, None,
                    source_queries[listing.listing_id], routing_failures, error
                )
                logger.warning(
                    "Candidate classification failed: type=%s",
                    type(error).__name__,
                )
                continue

            partial_local_identity = (
                classification.disposition is CandidateDisposition.ELIGIBLE_INDIVIDUAL
                and self._identity_is_partial(listing, classification.included_games)
            )
            if partial_local_identity:
                # A known title can be only the prefix of a newly released sequel.
                # Provider failure must never restore that unconfirmed shorter identity.
                classification = CandidateClassification(
                    CandidateDisposition.AMBIGUOUS,
                    CandidateClassificationReason.UNCONFIRMED_IDENTITY, (),
                )
            pending_content = bool(classification.unresolved_items)
            # A lot title ("lote 5 juegos") never confirms one game: no wasted query (3B-3).
            if self.unknown_game_resolver is not None and not pending_content and not lot_title and (
                classification.reason is CandidateClassificationReason.NO_INCLUDED_GAME
                or classification.disposition is CandidateDisposition.AMBIGUOUS
            ):
                try:
                    if await self.unknown_game_resolver.resolve(listing):
                        refreshed = tuple(self.game_detector.detect_games(ListingText(listing.title, listing.description)))
                        classification = self.candidate_eligibility_policy.classify(listing, refreshed)
                        detected_candidate = DetectedCandidate(listing=listing, detected_games=refreshed)
                        if (classification.disposition is CandidateDisposition.ELIGIBLE_INDIVIDUAL
                                and self._identity_is_partial(listing, classification.included_games)):
                            classification = CandidateClassification(
                                CandidateDisposition.AMBIGUOUS,
                                CandidateClassificationReason.UNCONFIRMED_IDENTITY, (),
                            )
                except MetadataBudgetExhausted:
                    budget_deferred += 1  # ROB-3: a warning for the run, not a failure
                except Exception as error:
                    routing_failures.append(CandidateRoutingFailure(
                        listing_id=listing.listing_id,
                        kind=CandidateRoutingFailureKind.METADATA_RESOLUTION_ERROR,
                        reason="External identity resolution failed; candidate remains pending",
                        error_type=type(error).__name__,
                        error_message=("Metadata query deferred by request budget or active request"
                                       if isinstance(error, MetadataDeferred)
                                       else "Metadata provider or local registry unavailable"),
                    ))

            await self._record_observation(
                listing, detected_candidate.detected_games, classification,
                source_queries[listing.listing_id], routing_failures
            )
            own_platform[listing.listing_id] = self._has_own_platform(detected_candidate)

            if (
                classification.disposition is CandidateDisposition.IGNORED
                and classification.reason
                is CandidateClassificationReason.NO_INCLUDED_GAME
            ):
                await self._record_unrecognized_candidate(listing)

            if classification.disposition is CandidateDisposition.IGNORED:
                ignored_candidates.append(
                    CandidateRoutingRecord(
                        listing_id=listing.listing_id,
                        listing_title=listing.title,
                        disposition=classification.disposition,
                        reason=classification.reason,
                        unresolved_items=classification.unresolved_items,
                        url=listing.url or None,
                    )
                )
            elif classification.disposition is CandidateDisposition.AMBIGUOUS:
                ambiguous_candidates.append(
                    CandidateRoutingRecord(
                        listing_id=listing.listing_id,
                        listing_title=listing.title,
                        disposition=classification.disposition,
                        reason=classification.reason,
                        unresolved_items=classification.unresolved_items,
                        url=listing.url or None,
                    )
                )
            elif classification.disposition is CandidateDisposition.ELIGIBLE_INDIVIDUAL:
                individual_candidates.append(
                    DetectedCandidate(
                        listing=listing,
                        detected_games=classification.included_games,
                        quantities=classification.quantities,
                    )
                )
            elif classification.disposition is CandidateDisposition.ELIGIBLE_LOT:
                lot_candidates.append(
                    DetectedCandidate(
                        listing=listing,
                        detected_games=classification.included_games,
                        quantities=classification.quantities,
                    )
                )
            else:
                raise AssertionError("unsupported candidate disposition")

        individual_result = await self._scan_individual_candidates(
            individual_candidates,
            routing_failures,
        )
        lot_results = await self._scan_lot_candidates(
            lot_candidates,
            routing_failures,
        )

        processing_time = time.perf_counter() - start_time
        logger.info(
            "Search plan completed with %d unique candidates in %.3f seconds",
            len(unique_candidates),
            processing_time,
        )
        return SearchOrchestrationResult(
            individual_result=individual_result,
            lot_results=tuple(lot_results),
            query_failures=tuple(query_failures),
            item_failures=tuple(item_failures),
            routing_failures=tuple(routing_failures),
            total_queries=len(plan.queries),
            executed_queries=searches_run,
            duplicate_queries=duplicate_queries,
            total_items_received=total_items_received,
            valid_candidates_received=len(candidates_received),
            duplicate_candidates=duplicate_candidates,
            unique_candidates=len(unique_candidates),
            individual_candidates=len(individual_candidates),
            lot_candidates=len(lot_candidates),
            undetected_candidates=undetected_candidates,
            processing_time=processing_time,
            created_at=datetime.now(UTC),
            ignored_candidates=tuple(ignored_candidates),
            ambiguous_candidates=tuple(ambiguous_candidates),
            query_scans=tuple(query_scans),
            lot_title_resolutions=tuple(lot_title_resolutions),
            title_resolution=self._title_resolution_summary(lot_title_resolutions),
            run_status=self._run_status(len(unique_queries) - searches_run),
            search_summaries=(
                tuple(summaries) if self.title_resolver is None
                else self._with_title_use(tuple(summaries), lot_title_resolutions, source_queries)
            ),
            metadata_budget_deferred=budget_deferred + sum(
                item.status is TitleResolutionStatus.DEFERRED and item.reason == "budget"
                for record in lot_title_resolutions
                for item in record.resolutions
            ),
            listing_searches=tuple(
                (listing_id, tuple(searches)) for listing_id, searches in appearances.items()
            ),
            platform_hint=self._platform_hint(appearances, labels, own_platform),
        )

    def _requests_made(self) -> int | None:
        return None if self.request_pacer is None else self.request_pacer.requests_made

    def _search_summary(
        self,
        index: int,
        query: SearchQuery,
        status: SearchRunStatus,
        requests_before: int | None,
        listings: int = 0,
        unique_listings: int = 0,
        repeated_listings: int = 0,
    ) -> SearchRunSummary:
        after = self._requests_made()
        requests = None if after is None or requests_before is None else after - requests_before
        return SearchRunSummary(
            index, query, status, requests, listings, unique_listings, repeated_listings
        )

    def _has_own_platform(self, candidate: DetectedCandidate) -> bool:
        """Whether the listing itself names a platform (a detected game or a mention)."""
        if candidate.detected_games:
            return True
        listing = candidate.listing
        try:
            return bool(tuple(
                self.game_detector.listing_platforms(ListingText(listing.title, listing.description))
            ))
        except Exception:
            return False

    @staticmethod
    def _platform_hint(
        appearances: dict[str, list[str]],
        labels: dict[str, Platform | None],
        own_platform: dict[str, bool],
    ) -> PlatformHintMeasure:
        """5-1: measured only. The label never reaches detection or classification."""
        labelled = without = resolved = conflicting = 0
        for listing_id, searches in appearances.items():
            found = {labels[search] for search in searches if labels.get(search) is not None}
            if not found or listing_id not in own_platform:
                continue
            labelled += 1
            if own_platform[listing_id]:
                continue
            without += 1
            if len(found) == 1:
                resolved += 1
            else:
                conflicting += 1
        return PlatformHintMeasure(labelled, without, resolved, conflicting)

    def _run_stopped(self) -> bool:
        return self.request_pacer is not None and self.request_pacer.stop is not None

    def _run_status(self, searches_not_run: int) -> RunStatusReport | None:
        pacer = self.request_pacer
        if pacer is None:
            return None
        return RunStatusReport.from_stop(
            pacer.stop,
            requests_made=pacer.requests_made,
            requests_refused=pacer.requests_refused,
            request_budget=pacer.max_requests,
            searches_not_run=searches_not_run,
            timings=pacer.timings,
        )

    def _allocate_lot_title_budget(self, listings: list[CandidateListing]) -> None:
        """ROB-3: tell the resolver every lot of the run and an estimate of its unknown
        titles, so it can give each lot a fair share before the first request.

        The estimate does not run the game detector: each lot is still detected in
        its turn, after the lots before it may have taught it a game, exactly as
        before. Titles the detector already knows are free for the resolver (known in
        the registry), so they take no share."""
        resolver = self.title_resolver
        if resolver is None:
            return
        requests = []
        for listing in listings:
            if not is_lot_title(listing.title):
                continue
            titles = self._lot_title_candidates(DetectedCandidate(listing, ()))
            if titles:
                requests.append((listing.listing_id, titles))
        try:
            resolver.allocate(tuple(requests))
        except Exception:
            # Without a plan the resolver keeps its per-listing and per-run limits.
            logger.warning("Lot title budget allocation failed", exc_info=True)

    def _lot_title_candidates(self, candidate: DetectedCandidate) -> tuple[TitleCandidate, ...]:
        listing = candidate.listing
        # 3B-8: the listing's own single platform when the detected games give none.
        try:
            mentioned = tuple(
                self.game_detector.listing_platforms(
                    ListingText(listing.title, listing.description)
                )
            )
        except Exception:
            logger.warning("Listing platform lookup failed", exc_info=True)
            mentioned = ()
        return extract_title_candidates(
            listing, candidate.detected_games, listing_platforms=mentioned
        )

    @staticmethod
    def _with_title_use(
        summaries: tuple[SearchRunSummary, ...],
        records: list[ListingTitleResolutions],
        source_queries: dict[str, str],
    ) -> tuple[SearchRunSummary, ...]:
        """ROB-3: IGDB use per search; a lot counts for the search that found it first."""
        use: dict[str, dict[str, int]] = {}
        for record in records:
            counts = use.setdefault(source_queries.get(record.listing_id, ""), dict.fromkeys(
                ("queries", "learned", "linked", "not_found", "deferred"), 0
            ))
            counts["queries"] += record.queries
            for item in record.resolutions:
                if item.status is TitleResolutionStatus.LEARNED:
                    counts["linked" if item.reason == "seed_link" else "learned"] += 1
                elif item.status is TitleResolutionStatus.NOT_FOUND:
                    counts["not_found"] += 1
                elif item.status is TitleResolutionStatus.DEFERRED:
                    counts["deferred"] += 1
        return tuple(
            replace(summary, igdb=SearchTitleUse(**use.get(summary.query.keywords, {})))
            for summary in summaries
        )

    async def _resolve_lot_titles(
        self,
        resolver: ITitleResolver,
        candidate: DetectedCandidate,
        records: list[ListingTitleResolutions],
        failures: list[CandidateRoutingFailure],
    ) -> DetectedCandidate:
        """Look up the unknown titles of a lot; detect ONCE more only if one is new.

        Unresolved titles change nothing: the lot stays as the policy reads it today.
        """
        listing = candidate.listing
        titles = self._lot_title_candidates(candidate)
        if not titles:
            return candidate
        try:
            before = resolver.queries_used
            resolutions = tuple(await resolver.resolve_titles(listing.listing_id, titles))
            records.append(ListingTitleResolutions(
                listing.listing_id, resolutions, max(0, resolver.queries_used - before)
            ))
            seen = {game.release_identity for game in candidate.detected_games}
            if not any(
                item.status is TitleResolutionStatus.LEARNED
                or (
                    item.status is TitleResolutionStatus.KNOWN
                    and item.entry is not None
                    and item.entry.release_identity not in seen
                )
                for item in resolutions
            ):
                return candidate
        except Exception as error:
            failures.append(
                CandidateRoutingFailure(
                    listing_id=listing.listing_id,
                    kind=CandidateRoutingFailureKind.METADATA_RESOLUTION_ERROR,
                    reason="Lot title resolution failed; unknown titles remain unknown",
                    error_type=type(error).__name__,
                    error_message="Metadata provider or local registry unavailable",
                )
            )
            return candidate
        try:
            self.game_detector.refresh()
            games = self.game_detector.detect_games(ListingText(listing.title, listing.description))
        except Exception as error:
            # The titles were learned; only this listing keeps the detection it had.
            failures.append(
                self._routing_failure(
                    listing_id=listing.listing_id,
                    kind=CandidateRoutingFailureKind.GAME_DETECTION_ERROR,
                    reason="Game detection failed after learning lot titles",
                    error=error,
                )
            )
            return candidate
        return DetectedCandidate(listing=listing, detected_games=tuple(games))

    def _title_resolution_summary(
        self, records: list[ListingTitleResolutions]
    ) -> TitleResolutionSummary | None:
        if self.title_resolver is None and self.title_resolution_notice is None:
            return None
        notice = self.title_resolution_notice
        if notice is None and self.title_resolver is not None:
            # 3B-5: IGDB refused the credentials during this run (said once).
            notice = self.title_resolver.notice
            if notice is not None:
                logger.warning("%s", notice)
        resolutions = [item for record in records for item in record.resolutions]
        learned = [item for item in resolutions if item.status is TitleResolutionStatus.LEARNED]
        return TitleResolutionSummary(
            queries_used=self.title_resolver.queries_used if self.title_resolver else 0,
            query_budget=self.title_resolver.budget.per_run if self.title_resolver else 0,
            learned=sum(item.reason != "seed_link" for item in learned),
            linked=sum(item.reason == "seed_link" for item in learned),
            deferred=sum(item.status is TitleResolutionStatus.DEFERRED for item in resolutions),
            notice=notice,
        )

    async def _record_query_scan(
        self, scan: QueryScan, records: list[QueryScan], failures: list[CandidateRoutingFailure]
    ) -> None:
        records.append(scan)
        try:
            await self.observation_recorder.record_query_scan(scan)
        except Exception as error:
            failures.append(self._routing_failure(
                listing_id=None, kind=CandidateRoutingFailureKind.SCAN_STORAGE_ERROR,
                reason="Search coverage could not be persisted", error=error,
            ))

    async def _record_observation(
        self,
        listing: CandidateListing,
        detected_games: tuple[DetectedGame, ...],
        classification: CandidateClassification | None,
        source_query: str,
        failures: list[CandidateRoutingFailure],
        error: Exception | None = None,
    ) -> None:
        status: IdentificationStatus = "error"
        if classification is not None:
            if classification.reason is CandidateClassificationReason.NO_INCLUDED_GAME:
                status = "unknown"
            elif classification.disposition is CandidateDisposition.AMBIGUOUS:
                status = "ambiguous"
            elif classification.disposition is CandidateDisposition.IGNORED:
                status = "ignored"
            else:
                status = "resolved"
        try:
            await self.observation_recorder.record_observation(ListingObservation(
                listing_id=listing.listing_id, title=listing.title,
                description=listing.description, price=listing.price, currency=listing.currency,
                observed_at=datetime.now(UTC), status=status,
                detected_games=detected_games, classification=classification,
                error_type=type(error).__name__ if error else None, source_query=source_query,
                url=listing.url or None,
            ))
        except Exception as storage_error:
            failures.append(self._routing_failure(
                listing_id=listing.listing_id,
                kind=CandidateRoutingFailureKind.OBSERVATION_STORAGE_ERROR,
                reason="Listing observation could not be persisted",
                error=storage_error,
            ))
            logger.warning("Listing observation storage failed: type=%s", type(storage_error).__name__)

    async def _record_unrecognized_candidate(self, listing: CandidateListing) -> None:
        try:
            await self.catalog_discovery_recorder.record_unrecognized_candidate(
                listing_id=listing.listing_id,
                original_title=listing.title,
                observed_at=datetime.now(UTC),
            )
        except Exception as error:
            logger.warning(
                "Catalog discovery recorder failed: type=%s",
                type(error).__name__,
            )

    @staticmethod
    def _query_key(query: SearchQuery) -> _SearchQueryKey:
        normalized_keywords = " ".join(query.keywords.strip().casefold().split())
        return _SearchQueryKey(
            normalized_keywords,
            query.latitude,
            query.longitude,
            query.max_results,
            query.category,
        )

    @classmethod
    def _deduplicate_queries(
        cls,
        plan: SearchPlan,
    ) -> tuple[list[tuple[int, SearchQuery]], int]:
        unique_queries: list[tuple[int, SearchQuery]] = []
        seen: set[_SearchQueryKey] = set()
        duplicate_queries = 0

        for query_index, query in enumerate(plan.queries):
            key = cls._query_key(query)
            if key in seen:
                duplicate_queries += 1
                logger.info("Skipping duplicate candidate query at index %d", query_index)
                continue
            seen.add(key)
            unique_queries.append((query_index, query))

        return unique_queries, duplicate_queries

    @staticmethod
    def _deduplicate_candidates(
        candidates: list[CandidateListing],
    ) -> tuple[list[CandidateListing], int]:
        unique_candidates: list[CandidateListing] = []
        seen_listing_ids: set[str] = set()
        duplicate_candidates = 0

        for candidate in candidates:
            if candidate.listing_id in seen_listing_ids:
                duplicate_candidates += 1
                continue
            seen_listing_ids.add(candidate.listing_id)
            unique_candidates.append(candidate)

        return unique_candidates, duplicate_candidates

    async def _scan_individual_candidates(
        self,
        candidates: list[DetectedCandidate],
        routing_failures: list[CandidateRoutingFailure],
    ) -> ScanResult | None:
        if not candidates:
            return None

        try:
            return await self.opportunity_scanner.scan_detected_multiple(
                tuple(candidates)
            )
        except Exception as error:
            routing_failures.append(
                self._routing_failure(
                    listing_id=None,
                    kind=CandidateRoutingFailureKind.INDIVIDUAL_SCANNER_ERROR,
                    reason="Individual scanner failed",
                    error=error,
                )
            )
            logger.warning(
                "Individual scanner batch failed: type=%s",
                type(error).__name__,
            )
            return None

    async def _scan_lot_candidates(
        self,
        candidates: list[DetectedCandidate],
        routing_failures: list[CandidateRoutingFailure],
    ) -> list[LotScanResult]:
        results: list[LotScanResult] = []
        for candidate in candidates:
            try:
                result = await self.lot_opportunity_scanner.scan_detected_lot(
                    candidate
                )
            except Exception as error:
                routing_failures.append(
                    self._routing_failure(
                        listing_id=candidate.listing.listing_id,
                        kind=CandidateRoutingFailureKind.LOT_SCANNER_ERROR,
                        reason="Lot scanner failed",
                        error=error,
                    )
                )
                logger.warning(
                    "Lot scanner failed for candidate: type=%s",
                    type(error).__name__,
                )
                continue
            results.append(result)
        return results

    @classmethod
    def _query_failure(
        cls,
        query: SearchQuery,
        query_index: int,
        error: Exception,
    ) -> SearchQueryFailure:
        return SearchQueryFailure(
            query=query,
            query_index=query_index,
            reason="Candidate search failed",
            error_type=type(error).__name__,
            error_message=cls._safe_error_message(error),
        )

    @classmethod
    def _routing_failure(
        cls,
        *,
        listing_id: str | None,
        kind: CandidateRoutingFailureKind,
        reason: str,
        error: Exception,
    ) -> CandidateRoutingFailure:
        return CandidateRoutingFailure(
            listing_id=listing_id,
            kind=kind,
            reason=reason,
            error_type=type(error).__name__,
            error_message=cls._safe_error_message(error),
        )

    @staticmethod
    def _safe_error_message(error: Exception) -> str | None:
        try:
            message = str(error)
        except Exception:
            return None
        return message or None
