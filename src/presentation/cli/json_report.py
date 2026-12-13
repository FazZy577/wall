"""Deterministic, safe JSON reporting for one operational execution."""

from __future__ import annotations

import json
import math
import os
import re
import stat
import tempfile
import unicodedata
from collections.abc import Mapping
from contextlib import suppress
from datetime import UTC, datetime
from pathlib import Path
from typing import Final, TypeAlias, cast

from application.interfaces.candidate_search import QueryScan, SearchQuery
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
    SearchRunSummary,
)
from application.interfaces.search_plan_generator import SearchPlanGenerationResult
from application.interfaces.title_resolver import TitleResolutionStatus
from domain.contact_redaction import redact_contact_data
from domain.entities.game_valuation import GameValuation
from domain.entities.lot_opportunity import LotOpportunity
from domain.entities.request_run import RequestTiming, RunStatusReport
from domain.entities.resale_economics import EconomicBreakdown
from domain.interfaces.arbitrage_opportunity_detector import ArbitrageOpportunity
from domain.value_objects.undercut_price import UNDERCUT_MIN_SAMPLE, UndercutSelection
from presentation.cli.cost_assumptions import CostAssumptions, PriceMethodAssumption

_JsonScalar: TypeAlias = None | bool | int | float | str
JsonValue: TypeAlias = _JsonScalar | list["JsonValue"] | dict[str, "JsonValue"]

__all__ = (
    "JsonValue",
    "JsonReportWriteError",
    "build_json_report",
    "preflight_json_report_destination",
    "write_json_report",
)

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


class JsonReportWriteError(OSError):
    """Raised when a JSON report cannot be serialized or written."""


# 5-1: 3 adds the searches block; since ROB-2 a listing url may be null.
# ROB-3: 4 adds url and searches to every listing, IGDB use per search and warnings.
REPORT_SCHEMA_VERSION: Final = 5  # 7-1: price_rule per game valuation


def run_warnings(execution: SearchOrchestrationResult) -> list[str]:
    """ROB-3: run-level warnings that are not failures (ASCII, like the report text)."""
    deferred = execution.metadata_budget_deferred
    return [f"{deferred} titulos aplazados por presupuesto de IGDB"] if deferred else []


def _validate_destination_arguments(path: Path, overwrite: bool) -> None:
    if not isinstance(path, Path):
        raise TypeError("path must be pathlib.Path")
    if type(overwrite) is not bool:
        raise TypeError("overwrite must be bool")


def _validate_destination_structure(path: Path, overwrite: bool) -> None:
    parent = path.parent
    try:
        parent_status = parent.stat()
    except FileNotFoundError as error:
        raise JsonReportWriteError(
            f"JSON report parent directory does not exist: {parent}"
        ) from error
    except NotADirectoryError as error:
        raise JsonReportWriteError(
            f"JSON report parent is not a directory: {parent}"
        ) from error
    except OSError as error:
        raise JsonReportWriteError(
            f"Could not inspect JSON report parent directory: {parent}"
        ) from error
    if not stat.S_ISDIR(parent_status.st_mode):
        parent_type_error = NotADirectoryError(str(parent))
        raise JsonReportWriteError(
            f"JSON report parent is not a directory: {parent}"
        ) from parent_type_error

    try:
        target_status = path.stat()
    except FileNotFoundError:
        return
    except OSError as error:
        raise JsonReportWriteError(
            f"Could not inspect JSON report destination: {path}"
        ) from error
    if stat.S_ISDIR(target_status.st_mode):
        destination_type_error = IsADirectoryError(str(path))
        raise JsonReportWriteError(
            f"JSON report destination is a directory: {path}"
        ) from destination_type_error
    if not overwrite:
        exists_error = FileExistsError(str(path))
        raise JsonReportWriteError(
            f"JSON report already exists and overwrite is disabled: {path}"
        ) from exists_error


def preflight_json_report_destination(
    path: Path,
    *,
    overwrite: bool,
) -> None:
    """Reject structurally invalid JSON destinations before opening runtime."""
    _validate_destination_arguments(path, overwrite)
    _validate_destination_structure(path, overwrite)


def _one_line(value: str) -> str:
    printable = "".join(character if character.isprintable() else " " for character in value)
    return " ".join(printable.split())


def _safe_message(value: str | None) -> str | None:
    if value is None:
        return None
    sanitized = _one_line(value)
    if any(marker in sanitized.casefold() for marker in _SENSITIVE_MARKERS):
        return "[redacted sensitive detail]"
    return re.sub(r"0x[0-9a-fA-F]+", "[redacted address]", sanitized)


def _safe_url(value: str) -> str:
    return _one_line(value).partition("?")[0].partition("#")[0]


def _listing_url(value: str) -> str | None:
    """ROB-2: the public link built from the listing's web_slug, or None without it;
    a link is never built from the listing id (which stays in listing_id)."""
    url = _safe_url(value)
    return url or None


def _seller_text(value: str) -> str:
    """ROB-2: seller-written text on one line, without contact data."""
    return redact_contact_data(_one_line(value))


def _finite(value: float) -> float:
    if not math.isfinite(value):
        raise ValueError("JSON report contains a non-finite number")
    return value


def _json_list(values: list[dict[str, JsonValue]]) -> list[JsonValue]:
    return [cast(JsonValue, value) for value in values]


def _timestamp(value: datetime) -> str:
    if value.tzinfo is None:
        return value.isoformat()
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _query_mapping(query: SearchQuery) -> dict[str, JsonValue]:
    result: dict[str, JsonValue] = {
        "keywords": query.keywords,
        "latitude": _finite(query.latitude),
        "longitude": _finite(query.longitude),
        "max_results": query.max_results,
    }
    if query.category is not None:
        result["category"] = query.category.value
        result["platform_selection"] = "keyword" if query.keywords else "all"
    if query.free_text:  # 5-1, additive: only on free-text lot searches
        result["free_text"] = True
        result["max_pages"] = query.max_pages
        result["platform_label"] = (
            query.platform_label.value if query.platform_label is not None else None
        )
    return result


def _search_summary_mapping(summary: SearchRunSummary) -> dict[str, JsonValue]:
    query = summary.query
    return {
        "index": summary.index,
        "text": query.keywords,
        "platform_label": query.platform_label.value if query.platform_label else None,
        "free_text": query.free_text,
        "pages": query.max_pages,
        "status": summary.status,
        "requests": summary.requests,
        "listings": summary.listings,
        "unique_listings": summary.unique_listings,
        "repeated_listings": summary.repeated_listings,
        # ROB-3: IGDB use of the lots first found by this search; null without IGDB.
        "igdb": None if summary.igdb is None else {
            "queries": summary.igdb.queries,
            "learned": summary.igdb.learned,
            "linked": summary.igdb.linked,
            "not_found": summary.igdb.not_found,
            "deferred": summary.igdb.deferred,
        },
    }


def _searches_mapping(execution: SearchOrchestrationResult) -> dict[str, JsonValue]:
    """5-1: each search of the plan, the listings seen in more than one, and the
    platform-label hint, measured but never used as platform evidence."""
    hint = execution.platform_hint
    return {
        "searches": _json_list(
            [_search_summary_mapping(summary) for summary in execution.search_summaries]
        ),
        "repeated_listings": {
            listing_id: list(searches)
            for listing_id, searches in execution.listing_searches
            if len(searches) > 1
        },
        "platform_hint": None if hint is None else {
            "used": False,
            "listings_from_labelled_searches": hint.listings_from_labelled_searches,
            "without_own_platform": hint.without_own_platform,
            "would_be_resolved_by_label": hint.would_be_resolved_by_label,
            "conflicting_labels": hint.conflicting_labels,
        },
    }


def _query_scan_mapping(scan: QueryScan) -> dict[str, JsonValue]:
    return {
        "run_id": scan.run_id,
        "query_index": scan.query_index,
        "query": _query_mapping(scan.query),
        "pages_received": scan.coverage.pages_received,
        "max_pages": scan.coverage.max_pages,
        "items_received": scan.coverage.items_received,
        "stop_reason": scan.coverage.stop_reason.value,
        "started_at": _timestamp(scan.started_at),
        "completed_at": _timestamp(scan.completed_at),
        "error_type": scan.error_type,
    }


def _opportunity_mapping(opportunity: ArbitrageOpportunity) -> dict[str, JsonValue]:
    listing = opportunity.listing
    return {
        "listing_id": listing.listing_id,
        "title": _seller_text(listing.title),
        "url": _listing_url(listing.url),
        "game": opportunity.game.canonical_name,
        "platform": opportunity.game.platform.value,
        "purchase_price": str(opportunity.listing_price),
        "estimated_market_value": str(opportunity.market_price),
        "net_profit": str(opportunity.net_profit),
        "margin": str(opportunity.net_profit_margin_percentage),
        "roi": str(opportunity.net_roi_percentage),
        "confidence": _finite(opportunity.confidence_score),
        "recommendation": opportunity.recommendation.value,
        "reason_code": opportunity.reason.value,
        "opportunity_score": _finite(opportunity.opportunity_score),
        "currency": opportunity.currency,
        **_acquisition_cost_fields(opportunity.economic_breakdown),
        "price_rule": _rule_mapping(opportunity.price_rule, opportunity.confidence_score),
    }


def _acquisition_cost_fields(breakdown: EconomicBreakdown) -> dict[str, JsonValue]:
    """Additive 2C fields, copied from the domain breakdown (money as text)."""
    return {
        "protection_fee": str(breakdown.protection_fee),
        "acquisition_shipping_cost": str(breakdown.acquisition_shipping_cost),
        "protection_available": breakdown.protection_available,
        "total_acquisition_cost": str(breakdown.total_acquisition_cost),
    }


def _price_method_mapping(price_method: PriceMethodAssumption) -> dict[str, JsonValue]:
    undercut = price_method.undercut
    if undercut is not None:
        return {
            "method": price_method.method,
            "low_junk_ratio": str(undercut.low_junk_ratio),
            "undercut_min_listings": undercut.many_listings,
            "undercut_step": str(undercut.undercut_step),
            "anchor_tie_tolerance": str(undercut.tie_tolerance),
            "min_sample": UNDERCUT_MIN_SAMPLE,
        }
    parameters = price_method.parameters
    if parameters is None:
        return {"method": price_method.method}
    return {
        "method": price_method.method,
        "group_selection": parameters.group_selection.value,
        "low_junk_ratio": str(parameters.low_junk_ratio),
        "window_pct": str(parameters.window_pct),
        "window_min_eur": str(parameters.window_min),
        "min_support": parameters.min_support,
    }


def _cost_assumptions_mapping(assumptions: CostAssumptions) -> dict[str, JsonValue]:
    protection = assumptions.protection
    return {
        "acquisition_mode": assumptions.acquisition_mode,
        "neutral_acquisition_costs": assumptions.neutral_acquisition_costs,
        "protection": (
            None
            if protection is None
            else {
                "table": protection.table,
                "label": protection.label,
                "currency": protection.currency,
                "rounding": protection.rounding,
                "maximum_price": str(protection.maximum_price),
            }
        ),
        "price_method": _price_method_mapping(assumptions.price_method),
        "selling_fee_rate": str(assumptions.selling_fee_rate),
        "safety_buffer_rate": str(assumptions.safety_buffer_rate),
        "individual_buy_thresholds": {
            "min_net_profit_margin_percent": str(
                assumptions.individual_min_net_profit_margin_percent
            ),
            "min_confidence_score": _finite(assumptions.individual_min_confidence_score),
        },
        "lot_buy_thresholds": {
            "min_net_profit_margin_percent": str(assumptions.lot_min_net_profit_margin_percent),
            "min_aggregate_confidence_score": _finite(
                assumptions.lot_min_aggregate_confidence_score
            ),
        },
        "currencies": _json_list(
            [
                {
                    "currency": entry.currency,
                    "quick_sale_discount_per_item": str(entry.quick_sale_discount_per_item),
                    "fixed_selling_cost_per_item": str(entry.fixed_selling_cost_per_item),
                    "acquisition_overhead": str(entry.acquisition_overhead),
                    "acquisition_shipping_cost": str(entry.acquisition_shipping_cost),
                    "individual_min_net_profit": str(entry.individual_min_net_profit),
                    "lot_min_net_profit": str(entry.lot_min_net_profit),
                }
                for entry in assumptions.currencies
            ]
        ),
    }


def _valuation_mapping(valuation: GameValuation) -> dict[str, JsonValue]:
    return {
        "game": valuation.game.canonical_name,
        "platform": valuation.game.platform.value,
        "estimated_price": str(valuation.estimated_market_value),
        "quantity": valuation.quantity,
        "total_estimated_value": str(valuation.reference_value_for_quantity),
        "confidence": _finite(valuation.confidence_score),
        "observations_used": valuation.observations_used,
        "outliers_removed": valuation.observations_removed,
        "currency": valuation.currency,
        "price_rule": _price_rule_mapping(valuation),
    }


def _price_rule_mapping(valuation: GameValuation) -> JsonValue:
    """7-1: how the user's rule priced this game; null with any other method."""
    return _rule_mapping(valuation.market_price_estimate.price_rule, valuation.confidence_score)


def _rule_mapping(rule: UndercutSelection | None, confidence: float) -> JsonValue:
    """7-1: the rule of a game valuation or of an individual opportunity."""
    if rule is None:
        return None
    return {
        "method": "undercut_cheapest",
        "anchor": str(rule.anchor),
        "cheapest": str(rule.cheapest),
        "cheapest_ignored": rule.cheapest_ignored,
        "anchor_count": rule.anchor_count,
        "many_listings": rule.many_listings,
        "decision": rule.decision.value,
        "undercut_step": str(rule.undercut_step),
        "anchor_set_size": rule.anchor_set_size,
        "excluded_condition_risk": rule.excluded_count,
        "small_sample": rule.small_sample,
        "fallback": rule.fallback,
        "confidence": _finite(confidence),
    }


def _lot_opportunity_mapping(opportunity: LotOpportunity) -> dict[str, JsonValue]:
    return {
        "estimated_value": str(opportunity.reference_market_value),
        "net_profit": str(opportunity.net_profit),
        "margin": str(opportunity.net_profit_margin_percentage),
        "roi": str(opportunity.net_roi_percentage),
        "confidence": _finite(opportunity.aggregate_confidence_score),
        "recommendation": opportunity.recommendation.value,
        "reason_code": opportunity.reason.value,
        "opportunity_score": _finite(opportunity.opportunity_score),
        "currency": opportunity.currency,
        "buy_blocked_by_unknown_content": opportunity.buy_blocked_by_unknown_content,
        **_acquisition_cost_fields(opportunity.economic_breakdown),
    }


def _run_status_mapping(status: RunStatusReport) -> dict[str, JsonValue]:
    signal = (
        None if not status.partial
        else status.outcome.name if status.outcome is not None
        else "REQUEST_BUDGET"
    )
    return {
        "status": status.status.name,
        "partial": status.partial,
        "stopped_at_search": status.stopped_at_search,
        "stop_signal": signal,
        "stop_detail": status.detail or None,
        "requests_made": status.requests_made,
        "requests_refused": status.requests_refused,
        "request_budget": status.request_budget,
        "searches_not_run": status.searches_not_run,
        "pauses": _pauses_mapping(status),
        "requests": _json_list([_timing_mapping(timing) for timing in status.timings]),
    }


def _pauses_mapping(status: RunStatusReport) -> JsonValue:
    """ROB-2: minimum, mean and maximum pause between requests, in seconds."""
    pauses = status.pause_summary
    if pauses is None:
        return None
    return {
        "min_s": round(_finite(pauses.minimum), 3),
        "mean_s": round(_finite(pauses.mean), 3),
        "max_s": round(_finite(pauses.maximum), 3),
        "count": pauses.count,
    }


def _timing_mapping(timing: RequestTiming) -> dict[str, JsonValue]:
    """ROB-2: one request of the log; no search words, URL or listing data."""
    return {
        "request": timing.index,
        "kind": timing.kind.value,
        "at": _timestamp(timing.started_at),
        "pause_s": None if timing.pause_s is None else round(_finite(timing.pause_s), 3),
        # ROB-3: the part of the pause the pacer really slept.
        "slept_s": None if timing.slept_s is None else round(_finite(timing.slept_s), 3),
        "duration_s": round(_finite(timing.duration_s), 3),
        "outcome": timing.outcome.name,
    }


def build_internal_error_report(run_status: RunStatusReport | None) -> dict[str, JsonValue]:
    """ROB-2: the minimal report left by an internal error (exit 70): the run status
    only. The cause is in error_trace.txt, never here."""
    return {
        "schema_version": REPORT_SCHEMA_VERSION,
        "internal_error": True,
        "run_status": None if run_status is None else _run_status_mapping(run_status),
    }


def _lot_mapping(
    result: LotScanResult, titles: Mapping[str, ListingTitleResolutions] | None = None
) -> dict[str, JsonValue]:
    listing = result.listing
    return {
        "listing_id": listing.listing_id,
        "title": _seller_text(listing.title),
        "url": _listing_url(listing.url),
        "lot_price": str(listing.price),
        "detected_games": _json_list([
            {"game": game.canonical_name, "platform": game.platform.value}
            for game in result.detected_games
        ]),
        "valued_games": result.successfully_valued_games,
        "valuation_failures": result.failed_games,
        "is_complete": result.is_complete,
        "valuation_complete": result.valuation_complete,
        # Seller-written fragments, verbatim but without contact data (ROB-2);
        # invisible characters are escaped losslessly when written (_escape_invisible).
        "unknown_extras": [redact_contact_data(extra) for extra in result.unknown_extras],
        "unknown_extra_count": result.unknown_extra_count,
        "game_valuations": _json_list(
            [_valuation_mapping(item) for item in result.game_valuations]
        ),
        "opportunity": (
            _lot_opportunity_mapping(result.opportunity)
            if result.opportunity is not None
            else None
        ),
        **_lot_titles_field((titles or {}).get(listing.listing_id)),
    }


def _query_failure_mapping(failure: SearchQueryFailure) -> dict[str, JsonValue]:
    return {
        "query": _query_mapping(failure.query),
        "query_index": failure.query_index,
        "reason": _one_line(failure.reason),
        "error_type": failure.error_type,
        "message": _safe_message(failure.error_message),
    }


def _item_failure_mapping(record: CandidateItemFailureRecord) -> dict[str, JsonValue]:
    failure = record.failure
    return {
        "query": _query_mapping(record.query),
        "query_index": record.query_index,
        "item_index": failure.item_index,
        "kind": failure.kind.value,
        "listing_id": failure.listing_id,
        "reason": _one_line(failure.reason),
        "message": _safe_message(failure.error_message),
    }


def _routing_failure_mapping(failure: CandidateRoutingFailure) -> dict[str, JsonValue]:
    return {
        "listing_id": failure.listing_id,
        "kind": failure.kind.value,
        "reason": _one_line(failure.reason),
        "error_type": failure.error_type,
        "message": _safe_message(failure.error_message),
    }


def _candidate_routing_mapping(
    record: CandidateRoutingRecord,
    titles: Mapping[str, ListingTitleResolutions] | None = None,
) -> dict[str, JsonValue]:
    return {
        "listing_id": record.listing_id,
        "listing_title": _seller_text(record.listing_title),
        "disposition": record.disposition.value,
        "reason": record.reason.value,
        **_lot_titles_field((titles or {}).get(record.listing_id)),
        "url": _listing_url(record.url or ""),  # ROB-3
    }


def _lot_titles_field(record: ListingTitleResolutions | None) -> dict[str, JsonValue]:
    """3B-3, additive: present only on a lot whose unknown titles were looked up."""
    if record is None:
        return {}
    learned: list[dict[str, JsonValue]] = []
    unresolved: list[dict[str, JsonValue]] = []
    for item in record.resolutions:
        if item.status is TitleResolutionStatus.LEARNED:
            learned.append(
                {
                    "title": _seller_text(item.title),
                    "game": _one_line(item.entry.canonical_name)
                    if item.entry is not None
                    else None,
                    "platform": item.platform.value if item.platform is not None else None,
                    "reason": item.reason,
                }
            )
        elif item.status is not TitleResolutionStatus.KNOWN:
            unresolved.append(
                {
                    "title": _seller_text(item.title),
                    "status": item.status.value,
                    "reason": item.reason,
                }
            )
    return {"lot_titles": {"learned": _json_list(learned), "unresolved": _json_list(unresolved)}}


def _scan_failure_mapping(failure: FailureInfo) -> dict[str, JsonValue]:
    return {
        "listing_id": failure.listing_id,
        "stage": failure.stage.value,
        "reason": _one_line(failure.reason),
        "message": _safe_message(failure.error_message),
    }


def _lot_failure_mapping(
    lot_listing_id: str,
    failure: GameValuationFailure,
) -> dict[str, JsonValue]:
    game: dict[str, JsonValue] | None = None
    if failure.game is not None:
        game = {
            "game": failure.game.canonical_name,
            "platform": failure.game.platform.value,
        }
    return {
        "listing_id": failure.listing_id or lot_listing_id,
        "game": game,
        "stage": failure.stage.value,
        "reason": _one_line(failure.reason),
        "message": _safe_message(failure.error_message),
    }


def build_json_report(
    generation: SearchPlanGenerationResult,
    execution: SearchOrchestrationResult,
    cost_assumptions: CostAssumptions | None = None,
) -> dict[str, JsonValue]:
    """Build an explicit, deterministic JSON-safe report mapping."""
    if not isinstance(generation, SearchPlanGenerationResult):
        raise TypeError("generation must be SearchPlanGenerationResult")
    if not isinstance(execution, SearchOrchestrationResult):
        raise TypeError("execution must be SearchOrchestrationResult")
    if cost_assumptions is not None and not isinstance(cost_assumptions, CostAssumptions):
        raise TypeError("cost_assumptions must be CostAssumptions or None")

    individual_opportunities = (
        execution.individual_result.opportunities
        if execution.individual_result is not None
        else []
    )
    individual_failures = (
        execution.individual_result.failures
        if execution.individual_result is not None
        else []
    )
    lot_failures: list[dict[str, JsonValue]] = []
    for result in execution.lot_results:
        lot_failures.extend(
            _lot_failure_mapping(result.listing.listing_id, failure)
            for failure in result.failures
        )
        if result.analysis_failure is not None:
            lot_failures.append(_scan_failure_mapping(result.analysis_failure))

    individual_counts = {"buy": 0, "maybe": 0, "skip": 0}
    for opportunity in individual_opportunities:
        individual_counts[opportunity.recommendation.value] += 1
    lot_counts = {"buy": 0, "maybe": 0, "skip": 0}
    for result in execution.lot_results:
        if result.opportunity is not None:
            lot_counts[result.opportunity.recommendation.value] += 1

    structured_failure_count = (
        len(execution.query_failures)
        + len(execution.item_failures)
        + len(execution.routing_failures)
        + len(individual_failures)
        + len(lot_failures)
    )
    generation_queries = _json_list(
        [_query_mapping(query) for query in generation.plan.queries]
    )
    individual_json = _json_list(
        [_opportunity_mapping(opportunity) for opportunity in individual_opportunities]
    )
    titles = {record.listing_id: record for record in execution.lot_title_resolutions}
    partial_run = execution.run_status is not None and execution.run_status.partial
    lot_json = _json_list([
        {**_lot_mapping(result, titles),
         **({"partial": partial_run} if execution.run_status is not None else {})}
        for result in execution.lot_results
    ])
    ignored_candidates_json = _json_list(
        [_candidate_routing_mapping(record, titles) for record in execution.ignored_candidates]
    )
    ambiguous_candidates_json = _json_list(
        [
            _candidate_routing_mapping(record, titles)
            for record in execution.ambiguous_candidates
        ]
    )
    # ROB-3: the searches each listing came from, even when it is a single one.
    provenance = dict(execution.listing_searches)
    for entries in (individual_json, lot_json, ignored_candidates_json, ambiguous_candidates_json):
        for entry in entries:
            if isinstance(entry, dict):
                entry["searches"] = list(provenance.get(str(entry["listing_id"]), ()))
    title_summary = execution.title_resolution
    lot_titles_summary: dict[str, JsonValue] = (
        {}
        if title_summary is None
        else {
            "lot_titles": {
                "queries_used": title_summary.queries_used,
                "query_budget": title_summary.query_budget,
                "learned": title_summary.learned,
                "linked": title_summary.linked,
                "deferred": title_summary.deferred,
                "notice": title_summary.notice,
            }
        }
    )
    query_failures_json = _json_list(
        [_query_failure_mapping(failure) for failure in execution.query_failures]
    )
    item_failures_json = _json_list(
        [_item_failure_mapping(record) for record in execution.item_failures]
    )
    routing_failures_json = _json_list(
        [_routing_failure_mapping(failure) for failure in execution.routing_failures]
    )
    individual_failures_json = _json_list(
        [_scan_failure_mapping(failure) for failure in individual_failures]
    )
    lot_failures_json = _json_list(lot_failures)
    run_status: dict[str, JsonValue] = (
        {} if execution.run_status is None
        else {"run_status": _run_status_mapping(execution.run_status)}
    )
    return {
        # 3 (5-1): "searches" block; a listing url may be null (ROB-2).
        # 4 (ROB-3): url and searches on every listing, IGDB use per search, warnings.
        "schema_version": REPORT_SCHEMA_VERSION,
        "warnings": cast(JsonValue, run_warnings(execution)),
        "searches": _searches_mapping(execution),
        # ROB-1, additive: present when the run had a request pacer.
        **run_status,
        # Additive (2C); null when the caller did not pass the configuration.
        "cost_assumptions": (
            _cost_assumptions_mapping(cost_assumptions)
            if cost_assumptions is not None
            else None
        ),
        "generation": {
            "targets_received": generation.targets_received,
            "queries_generated": generation.queries_generated,
            "duplicate_queries_removed": generation.duplicate_queries_removed,
            "queries": generation_queries,
        },
        "execution": {
            **({"query_scans": _json_list([_query_scan_mapping(scan) for scan in execution.query_scans])}
               if execution.query_scans else {}),
            "created_at": _timestamp(execution.created_at),
            "processing_time_seconds": _finite(execution.processing_time),
            "queries": {
                "total": execution.total_queries,
                "executed": execution.executed_queries,
                "duplicates": execution.duplicate_queries,
                "failed": len(execution.query_failures),
            },
            "candidates": {
                "received": execution.total_items_received,
                "duplicates": execution.duplicate_candidates,
                "unique": execution.unique_candidates,
                "individual": execution.individual_candidates,
                "lots": execution.lot_candidates,
                "undetected": execution.undetected_candidates,
                "ignored": len(execution.ignored_candidates),
                "ambiguous": len(execution.ambiguous_candidates),
            },
        },
        "individual_opportunities": individual_json,
        "lot_results": lot_json,
        "ignored_candidates": ignored_candidates_json,
        "ambiguous_candidates": ambiguous_candidates_json,
        "failures": {
            "queries": query_failures_json,
            "items": item_failures_json,
            "routing": routing_failures_json,
            "individual_pipeline": individual_failures_json,
            "lots": lot_failures_json,
        },
        "summary": {
            "queries_generated": generation.queries_generated,
            "queries_executed": execution.executed_queries,
            "unique_candidates": execution.unique_candidates,
            "individual_opportunities": len(individual_opportunities),
            "lot_results": len(execution.lot_results),
            "ignored_candidates": len(execution.ignored_candidates),
            "ambiguous_candidates": len(execution.ambiguous_candidates),
            "structured_failures": structured_failure_count,
            "recommendations": {
                "individual": cast(JsonValue, individual_counts),
                "lots": cast(JsonValue, lot_counts),
            },
            **lot_titles_summary,
        },
    }


def _is_invisible(character: str) -> bool:
    """Characters json.dumps leaves raw that can act on a terminal or hide text."""
    return (
        character == "\x7f"
        or "\x80" <= character <= "\x9f"
        or character in "\u2028\u2029"
        # Cf: format (bidi, zero-width, BOM); Cs: lone surrogates, unencodable in UTF-8.
        or unicodedata.category(character) in {"Cf", "Cs"}
    )


def _json_escape(character: str) -> str:
    code = ord(character)
    if code <= 0xFFFF:
        return f"\\u{code:04x}"
    code -= 0x10000  # astral format characters need a surrogate pair
    return f"\\u{0xD800 + (code >> 10):04x}\\u{0xDC00 + (code & 0x3FF):04x}"


def _escape_invisible(serialized: str) -> str:
    """Escape DEL, C1, Unicode format (Cf) and line/paragraph separators losslessly.

    Outside strings, json.dumps only emits ASCII structure and whitespace, so
    these characters can only occur inside strings, where \\uXXXX decodes back
    to exactly the same text. Other non-ASCII text (ñ, emoji) stays readable.
    """
    return "".join(
        _json_escape(character) if _is_invisible(character) else character
        for character in serialized
    )


def write_json_report(
    report: Mapping[str, JsonValue],
    path: Path,
    *,
    overwrite: bool,
) -> None:
    """Serialize and atomically write a JSON report beside its target."""
    if not isinstance(report, Mapping):
        raise TypeError("report must be a Mapping")
    _validate_destination_arguments(path, overwrite)

    try:
        serialized = _escape_invisible(
            json.dumps(
                dict(report),
                ensure_ascii=False,
                indent=2,
                allow_nan=False,
            )
        ) + "\n"
    except (TypeError, ValueError) as error:
        raise JsonReportWriteError(
            f"Could not serialize JSON report for {path}"
        ) from error

    _validate_destination_structure(path, overwrite)

    temporary_path: Path | None = None
    replaced = False
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as temporary:
            temporary_path = Path(temporary.name)
            temporary.write(serialized)
            temporary.flush()
            os.fsync(temporary.fileno())
        os.replace(temporary_path, path)
        replaced = True
    except (OSError, TypeError, ValueError) as error:
        raise JsonReportWriteError(f"Could not write JSON report to {path}") from error
    finally:
        if not replaced and temporary_path is not None:
            with suppress(OSError):
                temporary_path.unlink(missing_ok=True)
