"""Pure text rendering for one operational search execution."""

import re
from decimal import Decimal

from application.interfaces.candidate_search import CandidateItemFailure
from application.interfaces.lot_opportunity_scanner import (
    GameValuationFailure,
    LotScanResult,
)
from application.interfaces.opportunity_scanner import FailureInfo
from application.interfaces.search_orchestrator import (
    CandidateItemFailureRecord,
    CandidateRoutingFailure,
    CandidateRoutingRecord,
    ListingTitleResolutions,
    SearchOrchestrationResult,
    SearchQueryFailure,
)
from application.interfaces.search_plan_generator import SearchPlanGenerationResult
from application.interfaces.title_resolver import TitleResolutionStatus
from domain.contact_redaction import redact_contact_data
from domain.entities.game_valuation import GameValuation
from domain.entities.lot_opportunity import LotReasonCode
from domain.entities.request_run import RunStatusReport
from domain.entities.resale_economics import EconomicBreakdown
from domain.interfaces.arbitrage_opportunity_detector import (
    ArbitrageOpportunity,
    Recommendation,
)
from domain.value_objects.undercut_price import (
    UNDERCUT_MIN_SAMPLE,
    UndercutDecision,
    UndercutSelection,
)
from presentation.cli.cost_assumptions import (
    CostAssumptions,
    PriceMethodAssumption,
    purchase_total,
)
from presentation.cli.json_report import run_warnings

_SENSITIVE_MARKERS = (
    "authorization",
    "bearer ",
    "cookie",
    "header",
    "access_token",
    "refresh_token",
    "token",
    "traceback",
)

__all__ = ("render_terminal_report",)


def _one_line(value: str) -> str:
    printable = "".join(character if character.isprintable() else " " for character in value)
    return " ".join(printable.split()) or "N/A"


_FRAGMENT_LIMIT = 80


def _fragment(value: str) -> str:
    """Seller-written text: control characters neutralized, shortened for the terminal."""
    text = _seller_text(value)
    return text if len(text) <= _FRAGMENT_LIMIT else f"{text[: _FRAGMENT_LIMIT - 3]}..."


def _safe_error_message(value: str | None) -> str:
    if value is None:
        return "N/A"
    sanitized = _one_line(value)
    if any(marker in sanitized.casefold() for marker in _SENSITIVE_MARKERS):
        return "[redacted sensitive detail]"
    return re.sub(r"0x[0-9a-fA-F]+", "[redacted address]", sanitized)


def _safe_url(value: str) -> str:
    return _one_line(value.partition("?")[0].partition("#")[0])


def _listing_url(url: str, listing_id: str) -> str:
    """ROB-2: the public link (from the listing's web_slug) or, without it, the id;
    a link is never built from the id."""
    if not url.strip():
        return f"no disponible (id {_one_line(listing_id)})"
    return _safe_url(url)


def _seller_text(value: str) -> str:
    """ROB-2: seller-written text on one line, without contact data."""
    return redact_contact_data(_one_line(value))


def _money(value: Decimal, currency: str) -> str:
    return f"{value:.2f} {_one_line(currency)}"


def _percentage(value: Decimal) -> str:
    return f"{value:.2f}%"


def _amount(value: Decimal) -> str:
    """Money without the currency, same rounding as _money."""
    return f"{value:.2f}"


_NEUTRAL_WARNING = (
    "WARNING: neutral acquisition costs: no Protection and no lot shipping; "
    "check [economics.acquisition]"
)


def _price_method_line(price_method: PriceMethodAssumption) -> str:
    undercut = price_method.undercut
    if undercut is not None:
        return (
            f"Price method: {_one_line(price_method.method)}, the 2nd cheapest without risk "
            f"(a cheapest alone is ignored), {undercut.undercut_step:.2f} below "
            f"with >= {undercut.many_listings} at that price "
            f"(tie +/-{undercut.tie_tolerance:.2f})"
        )
    parameters = price_method.parameters
    if parameters is None:
        return f"Price method: {_one_line(price_method.method)}"
    percent = f"{(parameters.window_pct * 100).normalize():f}"
    group = parameters.group_selection.value.replace("_", " ") + " group"
    return (
        f"Price method: {_one_line(price_method.method)}, {group} "
        f"(+/-{percent} %, min. {_money(parameters.window_min, 'EUR')}, "
        f"support >= {parameters.min_support})"
    )


def _render_cost_assumptions(lines: list[str], assumptions: CostAssumptions) -> None:
    lines.append("COST ASSUMPTIONS")
    if assumptions.neutral_acquisition_costs:
        lines.append(_NEUTRAL_WARNING)
    mode = assumptions.acquisition_mode
    lines.append(f"Acquisition mode: {mode if mode is not None else 'not configured'}")
    protection = assumptions.protection
    if protection is not None:
        lines.append(
            f"Buyer Protection: {protection.label}, {protection.currency} only, "
            f"rounding {protection.rounding}, unavailable above "
            f"{_money(protection.maximum_price, protection.currency)}"
        )
    elif mode == "in_person":
        lines.append("Buyer Protection: not applicable (in_person)")
    else:
        lines.append("Buyer Protection: none ([economics.acquisition] not configured)")
    lines.extend(
        (
            f"Selling fee rate: {assumptions.selling_fee_rate}",
            f"Safety buffer rate: {assumptions.safety_buffer_rate}",
            "Individual BUY thresholds: margin >= "
            f"{_percentage(assumptions.individual_min_net_profit_margin_percent)}, "
            f"confidence >= {assumptions.individual_min_confidence_score:.2f}",
            "Lot BUY thresholds: margin >= "
            f"{_percentage(assumptions.lot_min_net_profit_margin_percent)}, "
            f"confidence >= {assumptions.lot_min_aggregate_confidence_score:.2f}",
            _price_method_line(assumptions.price_method),
        )
    )
    for entry in assumptions.currencies:
        code = entry.currency
        lines.extend(
            (
                f"{_one_line(code)} costs: lot shipping "
                f"{_money(entry.acquisition_shipping_cost, code)}, acquisition overhead "
                f"{_money(entry.acquisition_overhead, code)}, fixed selling cost "
                f"{_money(entry.fixed_selling_cost_per_item, code)} per game, quick-sale "
                f"discount {_money(entry.quick_sale_discount_per_item, code)} per game",
                f"{_one_line(code)} minimum net profit: individual "
                f"{_money(entry.individual_min_net_profit, code)}, lot "
                f"{_money(entry.lot_min_net_profit, code)}",
            )
        )


def _render_cost_breakdown(
    lines: list[str],
    breakdown: EconomicBreakdown,
    assumptions: CostAssumptions | None,
) -> None:
    """Purchase and selling lines from the domain breakdown (display rounding only)."""
    currency = breakdown.currency
    total = purchase_total(breakdown)  # equals breakdown.total_acquisition_cost
    in_person = (
        assumptions is not None
        and assumptions.acquisition_mode == "in_person"
        and not breakdown.protection_fee
        and not breakdown.acquisition_shipping_cost
    )
    if in_person:
        lines.append(
            f"   Purchase: {_amount(breakdown.acquisition_price)} "
            "(in person: no Protection, no shipping) + overhead "
            f"{_amount(breakdown.acquisition_overhead)} = {_money(total, currency)}"
        )
    else:
        lines.append(
            f"   Purchase: {_amount(breakdown.acquisition_price)} + Protection "
            f"{_amount(breakdown.protection_fee)} + shipping "
            f"{_amount(breakdown.acquisition_shipping_cost)} + overhead "
            f"{_amount(breakdown.acquisition_overhead)} = {_money(total, currency)}"
        )
    per_item = assumptions.for_currency(currency) if assumptions is not None else None
    # The "(N x per game)" detail comes from the configuration, so it is shown only
    # when it explains the breakdown exactly; it never replaces a domain value.
    fixed_detail = (
        f" ({breakdown.item_count} x {_amount(per_item.fixed_selling_cost_per_item)})"
        if per_item is not None
        and breakdown.item_count * per_item.fixed_selling_cost_per_item
        == breakdown.fixed_selling_costs
        else ""
    )
    lines.append(
        f"   Selling: expected revenue {_amount(breakdown.expected_sale_revenue)} - fees "
        f"{_amount(breakdown.selling_fees)} - fixed {_amount(breakdown.fixed_selling_costs)}"
        f"{fixed_detail} - buffer {_amount(breakdown.safety_buffer)} = "
        f"{_money(breakdown.net_expected_proceeds, currency)}"
    )
    if not breakdown.protection_available:
        protection = assumptions.protection if assumptions is not None else None
        limit = (
            _money(protection.maximum_price, protection.currency)
            if protection is not None
            else "the last Protection tier"
        )
        lines.append(f"   Protection unavailable above {limit}: figures are informative only")


def _render_generation(
    lines: list[str],
    generation: SearchPlanGenerationResult,
) -> None:
    lines.extend(
        (
            "SEARCH PLAN GENERATION",
            f"Targets received: {generation.targets_received}",
            f"Queries generated: {generation.queries_generated}",
            f"Duplicate queries removed: {generation.duplicate_queries_removed}",
            "Queries:",
        )
    )
    if not generation.plan.queries:
        lines.append("No queries.")
        return
    for position, query in enumerate(generation.plan.queries, 1):
        if query.category is not None:
            lines.append(f"   Discovery category: {query.category.value}")
            lines.append(f"   Platform keyword: {query.keywords or 'all platforms'}")
        lines.extend(
            (
                f"{position}. {_one_line(query.keywords)}",
                f"   Location: {query.latitude}, {query.longitude}",
                f"   Max results: {query.max_results}",
            )
        )


def _render_execution(
    lines: list[str],
    execution: SearchOrchestrationResult,
) -> None:
    lines.extend(
        (
            "SEARCH EXECUTION",
            f"Total queries: {execution.total_queries}",
            f"Executed queries: {execution.executed_queries}",
            f"Duplicate queries: {execution.duplicate_queries}",
            f"Total items received: {execution.total_items_received}",
            f"Duplicate candidates: {execution.duplicate_candidates}",
            f"Unique candidates: {execution.unique_candidates}",
            f"Individual candidates: {execution.individual_candidates}",
            f"Lot candidates: {execution.lot_candidates}",
            f"Undetected candidates: {execution.undetected_candidates}",
            f"Ignored candidates: {len(execution.ignored_candidates)}",
            f"Ambiguous candidates: {len(execution.ambiguous_candidates)}",
            f"Processing time: {execution.processing_time:.6f} seconds",
        )
    )
    for scan in execution.query_scans:
        pages = scan.coverage.pages_received
        limit = scan.coverage.max_pages
        lines.append(
            f"Query {scan.query_index + 1} coverage: pages={pages if pages is not None else 'unknown'}, "
            f"page limit={limit if limit is not None else 'unknown'}, "
            f"result limit={scan.query.max_results}, stop={scan.coverage.stop_reason.value}"
        )
    if execution.query_scans:
        lines.append("Coverage applies only to each requested search, not the entire marketplace.")


def _render_individual_opportunity(
    lines: list[str],
    opportunity: ArbitrageOpportunity,
    position: int,
    assumptions: CostAssumptions | None,
) -> None:
    listing = opportunity.listing
    lines.extend(
        (
            f"{position}. {_one_line(opportunity.game.canonical_name)} - "
            f"{opportunity.game.platform.value}",
            f"   Listing ID: {_one_line(listing.listing_id)}",
            f"   Title: {_seller_text(listing.title)}",
            f"   URL: {_listing_url(listing.url, listing.listing_id)}",
            f"   Purchase price: {_money(opportunity.listing_price, opportunity.currency)}",
            f"   Market value: {_money(opportunity.market_price, opportunity.currency)}",
        )
    )
    _render_cost_breakdown(lines, opportunity.economic_breakdown, assumptions)
    lines.extend(
        (
            f"   Net profit: {_money(opportunity.net_profit, opportunity.currency)}",
            f"   Net margin: {_percentage(opportunity.net_profit_margin_percentage)}",
            f"   Net ROI: {_percentage(opportunity.net_roi_percentage)}",
            f"   Confidence: {opportunity.confidence_score:.2f}",
            f"   Recommendation: {opportunity.recommendation.value.upper()}",
            f"   Reason code: {opportunity.reason.value}",
            f"   Opportunity score: {opportunity.opportunity_score:.2f}",
        )
    )
    _render_rule(
        lines,
        opportunity.price_rule,
        opportunity.currency,
        opportunity.confidence_score,
        indent="   ",
    )


def _render_individuals(
    lines: list[str],
    execution: SearchOrchestrationResult,
    assumptions: CostAssumptions | None,
) -> list[ArbitrageOpportunity]:
    lines.append("INDIVIDUAL OPPORTUNITIES")
    opportunities = (
        execution.individual_result.opportunities
        if execution.individual_result is not None
        else []
    )
    if not opportunities:
        lines.append("No individual opportunities.")
        return []
    for position, opportunity in enumerate(opportunities, 1):
        _render_individual_opportunity(lines, opportunity, position, assumptions)
    return list(opportunities)


def _render_game_valuation(lines: list[str], valuation: GameValuation) -> None:
    lines.append(
        "   - "
        f"{_one_line(valuation.game.canonical_name)} / "
        f"{valuation.game.platform.value}: "
        f"{valuation.quantity} unit(s), "
        f"{_money(valuation.estimated_market_value, valuation.currency)}, "
        f"confidence {valuation.confidence_score:.2f}, "
        f"observations {valuation.observations_used}, "
        f"outliers removed {valuation.observations_removed}"
    )
    _render_price_rule(lines, valuation)


def _render_price_rule(lines: list[str], valuation: GameValuation) -> None:
    """7-1: how the user's rule priced this game (nothing with other methods)."""
    _render_rule(
        lines,
        valuation.market_price_estimate.price_rule,
        valuation.currency,
        valuation.confidence_score,
        indent="     ",
    )


def _render_rule(
    lines: list[str],
    rule: UndercutSelection | None,
    currency: str,
    confidence: float,
    *,
    indent: str,
) -> None:
    if rule is None:
        return
    cheapest = (
        f" (cheapest {_money(rule.cheapest, currency)} alone, ignored)"
        if rule.cheapest_ignored
        else ""
    )
    decision = (
        f"undercut {_money(rule.undercut_step, currency)}"
        if rule.decision is UndercutDecision.UNDERCUT
        else "match"
    )
    notes = [f"anchor set {rule.anchor_set_size}"]
    if rule.excluded_count:
        notes.append(f"{rule.excluded_count} left out (condition risk)")
    if rule.small_sample:
        notes.append(f"SMALL SAMPLE (< {UNDERCUT_MIN_SAMPLE})")
    if rule.fallback:
        notes.append("FALLBACK (fewer than 2 to compare)")
    notes.append(f"confidence {confidence:.2f}")
    lines.append(
        f"{indent}Price rule: anchor {_money(rule.anchor, currency)}{cheapest}, "
        f"{rule.anchor_count} at that price (K {rule.many_listings}) -> {decision}; "
        + ", ".join(notes)
    )


_UNRESOLVED_TITLES = frozenset(
    {
        TitleResolutionStatus.NOT_FOUND,
        TitleResolutionStatus.AMBIGUOUS,
        TitleResolutionStatus.DEFERRED,
        TitleResolutionStatus.UNAVAILABLE,
    }
)


def _render_lot_titles(lines: list[str], record: ListingTitleResolutions | None) -> None:
    """3B-3: titles learned in this run and the ones that still block, with why."""
    if record is None:
        return
    for item in record.resolutions:
        if item.status is TitleResolutionStatus.LEARNED:
            name = item.entry.canonical_name if item.entry is not None else item.title
            platform = item.platform.value if item.platform is not None else "N/A"
            lines.append(f"   Aprendido: {_seller_text(name)} ({platform}) via IGDB")
        elif item.status in _UNRESOLVED_TITLES:
            lines.append(
                f"   Sin resolver: {_fragment(item.title)} - {item.status.value} "
                f"({_one_line(item.reason)})"
            )


def _titles_by_listing(
    execution: SearchOrchestrationResult,
) -> dict[str, ListingTitleResolutions]:
    return {record.listing_id: record for record in execution.lot_title_resolutions}


def _render_lot_result(
    lines: list[str],
    result: LotScanResult,
    position: int,
    assumptions: CostAssumptions | None,
    titles: ListingTitleResolutions | None = None,
    partial: bool = False,
) -> None:
    listing = result.listing
    marker = "[PARCIAL] " if partial else ""
    lines.extend(
        (
            f"{position}. {marker}{_seller_text(listing.title)}",
            f"   Listing ID: {_one_line(listing.listing_id)}",
            f"   URL: {_listing_url(listing.url, listing.listing_id)}",
            f"   Lot price: {_money(listing.price, listing.currency)}",
            f"   Detected games: {result.total_detected_games}",
            f"   Valued games: {result.successfully_valued_games}",
            f"   Valuation failures: {result.failed_games}",
        )
    )
    if result.unknown_extras:
        lines.extend(
            (
                "   Complete valuation: No (unknown content pending)",
                f"   Known games valued: {result.successfully_valued_games}/"
                f"{result.total_detected_games}",
                f"   Unknown content: {result.unknown_extra_count} item(s) valued at "
                f"{_money(Decimal('0'), listing.currency)}",
            )
        )
        lines.extend(f"   - {_fragment(extra)}" for extra in result.unknown_extras)
    else:
        lines.append(f"   Complete valuation: {'Yes' if result.is_complete else 'No'}")
    if result.detected_games:
        lines.append("   Detected game identities:")
        for game in result.detected_games:
            lines.append(
                f"   - {_one_line(game.canonical_name)} / {game.platform.value}"
            )
    _render_lot_titles(lines, titles)
    lines.append("   Game valuations:")
    if result.game_valuations:
        for valuation in result.game_valuations:
            _render_game_valuation(lines, valuation)
    else:
        lines.append("   No games valued.")

    opportunity = result.opportunity
    if opportunity is None:
        lines.append("   Opportunity status: No lot opportunity produced.")
        return
    lines.extend(
        (
            "   Opportunity status: Produced",
            f"   Total market value: "
            f"{_money(opportunity.reference_market_value, opportunity.currency)}",
        )
    )
    _render_cost_breakdown(lines, opportunity.economic_breakdown, assumptions)
    lines.extend(
        (
            f"   Net profit: {_money(opportunity.net_profit, opportunity.currency)}",
            f"   Net margin: {_percentage(opportunity.net_profit_margin_percentage)}",
            f"   Net ROI: {_percentage(opportunity.net_roi_percentage)}",
            f"   Aggregate confidence: {opportunity.aggregate_confidence_score:.2f}",
        )
    )
    recommendation = opportunity.recommendation.value.upper()
    if opportunity.reason is LotReasonCode.UNKNOWN_CONTENT_CAPPED:
        lines.append(f"   Recommendation: {recommendation} (capped: unknown content)")
        if opportunity.buy_blocked_by_unknown_content:
            lines.append("   Would be BUY without unknown content - review manually")
    else:
        lines.append(f"   Recommendation: {recommendation}")
    lines.extend(
        (
            f"   Reason code: {opportunity.reason.value}",
            f"   Opportunity score: {opportunity.opportunity_score:.2f}",
        )
    )


def _render_lots(
    lines: list[str],
    execution: SearchOrchestrationResult,
    assumptions: CostAssumptions | None,
) -> list[LotScanResult]:
    lines.append("LOT OPPORTUNITIES")
    if not execution.lot_results:
        lines.append("No lot results.")
        return []
    titles = _titles_by_listing(execution)
    partial = execution.run_status is not None and execution.run_status.partial
    for position, result in enumerate(execution.lot_results, 1):
        _render_lot_result(
            lines, result, position, assumptions, titles.get(result.listing.listing_id),
            partial,
        )
    return list(execution.lot_results)


_BANNER = "=" * 72


def _render_partial_banner(lines: list[str], status: RunStatusReport) -> None:
    """ROB-1: a stopped run is never presented as complete."""
    lines.extend(
        (
            _BANNER,
            "INFORME PARCIAL",
            f"La ejecucion se detuvo ({status.status.name}) en la busqueda "
            f"\"{_one_line(status.stopped_at_search or '')}\": los resultados no estan completos.",
            _BANNER,
        )
    )


def _render_lot_searches(lines: list[str], execution: SearchOrchestrationResult) -> None:
    """5-1: each search, its requests and listings, and the listings seen in several."""
    lines.append("LOT SEARCHES")
    for summary in execution.search_summaries:
        query = summary.query
        label = query.platform_label.value if query.platform_label is not None else "-"
        requests = "?" if summary.requests is None else str(summary.requests)
        lines.append(
            f"- {_one_line(query.keywords)}: {summary.status} (label {label}; "
            f"requests {requests}; listings {summary.listings}, new {summary.unique_listings}, "
            f"repeated {summary.repeated_listings})"
        )
        if summary.igdb is not None:  # ROB-3
            use = summary.igdb
            lines.append(
                f"  IGDB: queries {use.queries}, learned {use.learned}, linked {use.linked}, "
                f"not found {use.not_found}, deferred {use.deferred}"
            )
    for listing_id, searches in execution.listing_searches:
        if len(searches) > 1:
            found_in = ", ".join(_one_line(search) for search in searches)
            lines.append(f"  Listing {_one_line(listing_id)} found in: {found_in}")
    hint = execution.platform_hint
    if hint is not None:
        lines.append(
            "Platform label (measured, NOT used as evidence): "
            f"{hint.would_be_resolved_by_label} of {hint.without_own_platform} listings "
            f"without their own platform would get one ({hint.conflicting_labels} with "
            "conflicting labels)"
        )


def _render_run_status(lines: list[str], status: RunStatusReport) -> None:
    lines.extend(("RUN STATUS", f"Run status: {status.status.name}"))
    if status.partial:
        lines.append(f"Stopped at search: {_one_line(status.stopped_at_search or '')}")
        signal = status.outcome.name if status.outcome is not None else "REQUEST_BUDGET"
        lines.append(f"Stop signal: {signal}")
        if status.detail:
            lines.append(f"Stop detail: {_one_line(status.detail)}")
    lines.extend(
        (
            f"Requests made: {status.requests_made} of a budget of {status.request_budget}",
            f"Requests refused after the stop: {status.requests_refused}",
            f"Searches not run: {status.searches_not_run}",
        )
    )
    pauses = status.pause_summary
    lines.append(
        "Pauses between requests: none (fewer than two requests)"
        if pauses is None
        else f"Pauses between requests: min {pauses.minimum:.2f} s, mean {pauses.mean:.2f} s, "
        f"max {pauses.maximum:.2f} s ({pauses.count})"
    )


def _render_candidate_records(
    lines: list[str],
    heading: str,
    empty_message: str,
    records: tuple[CandidateRoutingRecord, ...],
    titles: dict[str, ListingTitleResolutions] | None = None,
) -> None:
    lines.append(heading)
    if not records:
        lines.append(empty_message)
        return
    for position, record in enumerate(records, 1):
        lines.extend(
            (
                f"{position}. {_seller_text(record.listing_title)}",
                f"   Listing ID: {_one_line(record.listing_id)}",
                f"   Reason: {record.reason.value}",
            )
        )
        _render_lot_titles(lines, (titles or {}).get(record.listing_id))


def _append_verbose_error(
    lines: list[str],
    error_type: str | None,
    error_message: str | None,
) -> None:
    if error_type is not None:
        lines.append(f"  Error type: {_one_line(error_type)}")
    if error_message is not None:
        lines.append(f"  Error message: {_safe_error_message(error_message)}")


def _render_query_failure(
    lines: list[str],
    failure: SearchQueryFailure,
    verbose: bool,
) -> None:
    lines.append(
        f"- Query index {failure.query_index} "
        f"({_one_line(failure.query.keywords)}): {_one_line(failure.reason)}"
    )
    if verbose:
        _append_verbose_error(lines, failure.error_type, failure.error_message)


def _render_item_failure(
    lines: list[str],
    record: CandidateItemFailureRecord,
    verbose: bool,
) -> None:
    failure: CandidateItemFailure = record.failure
    listing_id = _one_line(failure.listing_id) if failure.listing_id else "N/A"
    lines.append(
        f"- Query index {record.query_index}, item {failure.item_index}, "
        f"listing {listing_id}: {failure.kind.value} - {_one_line(failure.reason)}"
    )
    if verbose:
        _append_verbose_error(lines, None, failure.error_message)


def _render_routing_failure(
    lines: list[str],
    failure: CandidateRoutingFailure,
    verbose: bool,
) -> None:
    listing_id = _one_line(failure.listing_id) if failure.listing_id else "N/A"
    lines.append(
        f"- Listing {listing_id}: {failure.kind.value} - {_one_line(failure.reason)}"
    )
    if verbose:
        _append_verbose_error(lines, failure.error_type, failure.error_message)


def _render_scan_failure(
    lines: list[str],
    failure: FailureInfo,
    verbose: bool,
) -> None:
    lines.append(
        f"- Listing {_one_line(failure.listing_id)}: "
        f"{failure.stage.value} - {_one_line(failure.reason)}"
    )
    if verbose:
        _append_verbose_error(lines, None, failure.error_message)


def _render_lot_failure(
    lines: list[str],
    lot_listing_id: str,
    failure: GameValuationFailure,
    verbose: bool,
) -> None:
    game = (
        f"{_one_line(failure.game.canonical_name)} / {failure.game.platform.value}"
        if failure.game is not None
        else "N/A"
    )
    lines.append(
        f"- Lot {_one_line(lot_listing_id)}, game {game}: "
        f"{failure.stage.value} - {_one_line(failure.reason)}"
    )
    if verbose:
        _append_verbose_error(lines, None, failure.error_message)


def _render_failures(
    lines: list[str],
    execution: SearchOrchestrationResult,
    verbose: bool,
) -> int:
    query_failures = execution.query_failures
    item_failures = execution.item_failures
    routing_failures = execution.routing_failures
    individual_failures = (
        execution.individual_result.failures
        if execution.individual_result is not None
        else []
    )
    lot_failure_count = sum(
        len(result.failures) + (1 if result.analysis_failure is not None else 0)
        for result in execution.lot_results
    )
    total = (
        len(query_failures)
        + len(item_failures)
        + len(routing_failures)
        + len(individual_failures)
        + lot_failure_count
    )

    lines.extend(
        (
            "FAILURES",
            f"Query failures: {len(query_failures)}",
        )
    )
    for query_failure in query_failures:
        _render_query_failure(lines, query_failure, verbose)
    lines.append(f"Item failures: {len(item_failures)}")
    for item_failure_record in item_failures:
        _render_item_failure(lines, item_failure_record, verbose)
    lines.append(f"Routing failures: {len(routing_failures)}")
    for routing_failure in routing_failures:
        _render_routing_failure(lines, routing_failure, verbose)
    lines.append(f"Individual scanner failures: {len(individual_failures)}")
    for scan_failure in individual_failures:
        _render_scan_failure(lines, scan_failure, verbose)
    lines.append(f"Lot failures: {lot_failure_count}")
    for result in execution.lot_results:
        for lot_failure in result.failures:
            _render_lot_failure(
                lines,
                result.listing.listing_id,
                lot_failure,
                verbose,
            )
        if result.analysis_failure is not None:
            _render_scan_failure(lines, result.analysis_failure, verbose)
    if total == 0:
        lines.append("No failures.")
    return total


def _recommendation_counts(
    recommendations: list[Recommendation],
) -> tuple[int, int, int]:
    return (
        recommendations.count(Recommendation.BUY),
        recommendations.count(Recommendation.MAYBE),
        recommendations.count(Recommendation.SKIP),
    )


def _render_summary(
    lines: list[str],
    generation: SearchPlanGenerationResult,
    execution: SearchOrchestrationResult,
    individual_opportunities: list[ArbitrageOpportunity],
    lot_results: list[LotScanResult],
    total_failures: int,
) -> None:
    individual_counts = _recommendation_counts(
        [opportunity.recommendation for opportunity in individual_opportunities]
    )
    lot_counts = _recommendation_counts(
        [
            result.opportunity.recommendation
            for result in lot_results
            if result.opportunity is not None
        ]
    )
    lines.extend(
        (
            "SUMMARY",
            f"Queries generated: {generation.queries_generated}",
            f"Queries executed: {execution.executed_queries}",
            f"Unique candidates: {execution.unique_candidates}",
            f"Individual opportunities: {len(individual_opportunities)}",
            f"Lot results: {len(lot_results)}",
            f"Ignored candidates: {len(execution.ignored_candidates)}",
            f"Ambiguous candidates: {len(execution.ambiguous_candidates)}",
            f"Structured failures: {total_failures}",
            "Individual recommendations: "
            f"BUY={individual_counts[0]}, MAYBE={individual_counts[1]}, "
            f"SKIP={individual_counts[2]}",
            "Lot recommendations: "
            f"BUY={lot_counts[0]}, MAYBE={lot_counts[1]}, SKIP={lot_counts[2]}",
        )
    )
    summary = execution.title_resolution
    if summary is None:
        return
    if summary.query_budget:
        lines.append(
            f"Titulos de lote (IGDB): consultas {summary.queries_used}/{summary.query_budget}, "
            f"aprendidos {summary.learned}, enlazados con la semilla {summary.linked}, "
            f"aplazados {summary.deferred}"
        )
    if summary.notice is not None:
        lines.append(f"Aviso: {_one_line(summary.notice)}")


def render_terminal_report(
    generation: SearchPlanGenerationResult,
    execution: SearchOrchestrationResult,
    *,
    verbose: bool = False,
    cost_assumptions: CostAssumptions | None = None,
) -> str:
    """Return a deterministic terminal report without I/O or recalculation.

    The only arithmetic is the Purchase line sum, which equals the domain
    total_acquisition_cost (see purchase_total).
    """
    if not isinstance(generation, SearchPlanGenerationResult):
        raise TypeError("generation must be SearchPlanGenerationResult")
    if not isinstance(execution, SearchOrchestrationResult):
        raise TypeError("execution must be SearchOrchestrationResult")
    if type(verbose) is not bool:
        raise TypeError("verbose must be bool")
    if cost_assumptions is not None and not isinstance(cost_assumptions, CostAssumptions):
        raise TypeError("cost_assumptions must be CostAssumptions or None")

    lines: list[str] = []
    status = execution.run_status
    if status is not None and status.partial:
        _render_partial_banner(lines, status)
        lines.append("")
    if cost_assumptions is not None:
        _render_cost_assumptions(lines, cost_assumptions)
        lines.append("")
    _render_generation(lines, generation)
    lines.append("")
    _render_execution(lines, execution)
    lines.append("")
    if status is not None:
        _render_run_status(lines, status)
        lines.append("")
    if any(summary.query.free_text for summary in execution.search_summaries):
        _render_lot_searches(lines, execution)
        lines.append("")
    for warning in run_warnings(execution):  # ROB-3: a warning, never a failure
        lines.append(f"WARNING: {warning}")
        lines.append("")
    individual_opportunities = _render_individuals(lines, execution, cost_assumptions)
    lines.append("")
    lot_results = _render_lots(lines, execution, cost_assumptions)
    lines.append("")
    _render_candidate_records(
        lines,
        "IGNORED CANDIDATES",
        "No ignored candidates.",
        execution.ignored_candidates,
        _titles_by_listing(execution),
    )
    lines.append("")
    _render_candidate_records(
        lines,
        "AMBIGUOUS CANDIDATES",
        "No ambiguous candidates.",
        execution.ambiguous_candidates,
        _titles_by_listing(execution),
    )
    lines.append("")
    total_failures = _render_failures(lines, execution, verbose)
    lines.append("")
    _render_summary(
        lines,
        generation,
        execution,
        individual_opportunities,
        lot_results,
        total_failures,
    )
    return "\n".join(line.rstrip() for line in lines) + "\n"
