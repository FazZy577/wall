"""Default lot opportunity analyzer implementation.

Analyzes candidate lots by computing aggregate metrics, determining
BUY/MAYBE/SKIP recommendations, and calculating opportunity scores.

Contains business rules for lot decisions — but NO market data access.
"""

import logging
from collections.abc import Mapping
from decimal import Decimal
from types import MappingProxyType

from domain._decimal import require_decimal
from domain.currency import CurrencyMismatchError, validate_currency_code
from domain.entities.candidate_listing import CandidateListing
from domain.entities.game_valuation import GameValuation
from domain.entities.lot_opportunity import (
    UNKNOWN_CONTENT_RECOMMENDATION_CAP,
    LotOpportunity,
    LotReasonCode,
)
from domain.entities.resale_economics import ResaleEconomicPolicy
from domain.entities.sale_terms import PriceBasis, assess_sale_terms
from domain.interfaces.arbitrage_opportunity_detector import Recommendation
from domain.interfaces.lot_opportunity_analyzer import ILotOpportunityAnalyzer
from domain.value_objects.buyer_protection import ProtectionUnavailableError

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Default decision thresholds (configurable since 2B; the MAYBE cap is not)
# ---------------------------------------------------------------------------

_MIN_LOT_MARGIN_PERCENTAGE = Decimal("25.0")
_MIN_AGGREGATE_CONFIDENCE = 0.50

# ---------------------------------------------------------------------------
# Opportunity score weights
# ---------------------------------------------------------------------------

_WEIGHT_MARGIN = 0.35
_WEIGHT_PROFIT = 0.30
_WEIGHT_CONFIDENCE = 0.20
_WEIGHT_COMPLETION = 0.15


class DefaultLotOpportunityAnalyzer(ILotOpportunityAnalyzer):
    """Default implementation that analyzes lot opportunities.

    Computes aggregate metrics, determines BUY/MAYBE/SKIP using
    explicit decision rules, and calculates opportunity scores.

    The analyzer contains NO knowledge of:
    - Wallapop or any marketplace
    - Price collection or comparable listings
    - Statistical calculations
    """

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    DEFAULT_MIN_NET_PROFIT_BY_CURRENCY: Mapping[str, Decimal] = MappingProxyType(
        {"EUR": Decimal("10.0")}
    )

    def __init__(
        self,
        economic_policy: ResaleEconomicPolicy,
        min_net_profit_by_currency: Mapping[str, Decimal] | None = None,
        min_net_profit_margin_percent: Decimal | None = None,
        min_aggregate_confidence_score: float | None = None,
    ) -> None:
        configured_thresholds = (
            self.DEFAULT_MIN_NET_PROFIT_BY_CURRENCY
            if min_net_profit_by_currency is None
            else min_net_profit_by_currency
        )
        validated_thresholds: dict[str, Decimal] = {}
        for currency, threshold in configured_thresholds.items():
            validate_currency_code(currency, "min_net_profit_by_currency key")
            require_decimal(
                f"min_net_profit_by_currency[{currency!r}]", threshold
            )
            validated_thresholds[currency] = threshold

        margin = (
            _MIN_LOT_MARGIN_PERCENTAGE
            if min_net_profit_margin_percent is None
            else min_net_profit_margin_percent
        )
        require_decimal("min_net_profit_margin_percent", margin, non_negative=True)
        confidence = (
            _MIN_AGGREGATE_CONFIDENCE
            if min_aggregate_confidence_score is None
            else min_aggregate_confidence_score
        )
        if isinstance(confidence, bool) or not isinstance(confidence, (int, float)):
            raise TypeError("min_aggregate_confidence_score must be a real number")
        if not 0.0 <= confidence <= 1.0:
            raise ValueError("min_aggregate_confidence_score must be between 0 and 1")

        self.economic_policy = economic_policy
        self.min_net_profit_by_currency: Mapping[str, Decimal] = MappingProxyType(
            validated_thresholds
        )
        self.min_net_profit_margin_percent = margin
        self.min_aggregate_confidence_score = float(confidence)

    def analyze(
        self,
        listing: CandidateListing,
        game_valuations: list[GameValuation],
        total_detected_games: int,
    ) -> LotOpportunity:
        """Analyze a candidate listing with its game valuations.

        Args:
            listing: The candidate listing (lot) being evaluated
            game_valuations: Successfully obtained game valuations
            total_detected_games: Total games detected in the listing

        Returns:
            LotOpportunity with recommendation, reason, and score
    """

        for valuation in game_valuations:
            from domain.entities.game_identity import GameIdentity
            GameIdentity.from_game(valuation.game)
            if valuation.currency != listing.currency:
                raise CurrencyMismatchError(
                    listing.currency,
                    valuation.currency,
                    "LotOpportunityAnalyzer",
                )

        terms = assess_sale_terms(listing, tuple(v.game for v in game_valuations))
        if listing.price > 0 and terms.price_basis is not PriceBasis.TOTAL:
            raise ValueError("Unresolved total purchase price; valuation is not safe")

        # Compute aggregate metrics. ProtectionUnavailableError is caught here, where
        # the decision is made: the policy reports it, the scan must go on.
        reference_item_prices = [
            valuation.estimated_market_value
            for valuation in game_valuations
            for _ in range(valuation.quantity)
        ]
        protection_unavailable = False
        try:
            economic_breakdown = self.economic_policy.calculate(
                reference_item_prices=reference_item_prices,
                acquisition_price=listing.price,
                currency=listing.currency,
            )
        except ProtectionUnavailableError:
            protection_unavailable = True
            economic_breakdown = self.economic_policy.calculate_without_protection(
                reference_item_prices=reference_item_prices,
                acquisition_price=listing.price,
                currency=listing.currency,
            )
        net_profit = economic_breakdown.net_profit
        net_profit_margin = economic_breakdown.net_profit_margin_percentage
        aggregate_confidence = self._compute_aggregate_confidence(game_valuations)
        min_net_profit = self._min_net_profit_for_currency(
            economic_breakdown.currency
        )

        # Determine recommendation and reason
        valued_count = len(game_valuations)
        recommendation, reason = self._determine_recommendation_and_reason(
            listing=listing,
            total_detected_games=total_detected_games,
            valued_count=valued_count,
            net_profit=net_profit,
            net_profit_margin=net_profit_margin,
            aggregate_confidence=aggregate_confidence,
            min_net_profit=min_net_profit,
        )

        # Extras are derived from the listing text here, so no caller can hide them.
        # Only with a complete valuation: an unvalued known game would otherwise
        # read as an "extra" (the incomplete-lot rule stays as it was).
        extras_only = (
            terms.only_unknown_extras_pending
            and len(game_valuations) == total_detected_games
        )
        unresolved = (
            not (terms.resolved or extras_only)
            or terms.quantities != tuple(v.quantity for v in game_valuations)
        )
        buy_blocked = False
        if unresolved and recommendation is not Recommendation.SKIP:
            recommendation, reason = Recommendation.SKIP, LotReasonCode.UNRESOLVED_SALE_TERMS
        elif extras_only and recommendation is not Recommendation.SKIP:
            # Safety invariant: unidentified content caps the lot at MAYBE, never BUY.
            buy_blocked = recommendation is Recommendation.BUY
            recommendation = UNKNOWN_CONTENT_RECOMMENDATION_CAP
            reason = LotReasonCode.UNKNOWN_CONTENT_CAPPED

        # Calculate opportunity score
        opportunity_score = self._calculate_opportunity_score(
            net_profit_margin=net_profit_margin,
            net_profit=net_profit,
            aggregate_confidence=aggregate_confidence,
            total_detected_games=total_detected_games,
            valued_count=valued_count,
        )

        if unresolved and reason is LotReasonCode.UNRESOLVED_SALE_TERMS:
            opportunity_score = 0.0
        if protection_unavailable:
            # Cannot be bought with shipping: SKIP whatever the economics said.
            recommendation, reason = Recommendation.SKIP, LotReasonCode.PROTECTION_UNAVAILABLE
            buy_blocked = False
            opportunity_score = 0.0
        carries_extras = extras_only and not unresolved
        return LotOpportunity.from_valuations(
            listing=listing,
            game_valuations=game_valuations,
            recommendation=recommendation,
            reason=reason,
            opportunity_score=opportunity_score,
            economic_breakdown=economic_breakdown,
            unknown_extras=terms.unknown_extras if carries_extras else (),
            unknown_extra_count=terms.unknown_extra_count if carries_extras else 0,
            buy_blocked_by_unknown_content=buy_blocked,
        )

    # ------------------------------------------------------------------
    # Metric computation
    # ------------------------------------------------------------------

    @staticmethod
    def _compute_aggregate_confidence(
        game_valuations: list[GameValuation],
    ) -> float:
        """Compute arithmetic mean of individual confidence scores."""
        if not game_valuations:
            return 0.0
        return round(
            sum(v.confidence_score for v in game_valuations)
            / len(game_valuations),
            4,
        )

    # ------------------------------------------------------------------
    # Decision rules
    # ------------------------------------------------------------------

    def _determine_recommendation_and_reason(
        self,
        listing: CandidateListing,
        total_detected_games: int,
        valued_count: int,
        net_profit: Decimal,
        net_profit_margin: Decimal,
        aggregate_confidence: float,
        min_net_profit: Decimal,
    ) -> tuple[Recommendation, LotReasonCode]:
        """Determine BUY/MAYBE/SKIP using explicit priority rules.

        Rules are evaluated in priority order. The first matching
        rule determines the outcome.
        """
        is_complete = total_detected_games > 0 and valued_count == total_detected_games

        # Rule 1: No games detected
        if total_detected_games == 0:
            return Recommendation.SKIP, LotReasonCode.NO_GAMES_DETECTED

        # Rule 2: Invalid lot price
        if listing.price <= 0:
            return Recommendation.SKIP, LotReasonCode.INVALID_LOT_PRICE

        # Rule 3: No games could be valued
        if valued_count == 0:
            return Recommendation.SKIP, LotReasonCode.INCOMPLETE_VALUATION

        # Rule 4: Incomplete valuation
        if not is_complete:
            if net_profit > 0:
                return Recommendation.MAYBE, LotReasonCode.INCOMPLETE_VALUATION
            return Recommendation.SKIP, LotReasonCode.INCOMPLETE_VALUATION

        # Rule 5: Low aggregate confidence
        if aggregate_confidence < self.min_aggregate_confidence_score:
            return Recommendation.SKIP, LotReasonCode.LOW_AGGREGATE_CONFIDENCE

        # Rule 6: Overpriced lot
        if net_profit < 0:
            return Recommendation.SKIP, LotReasonCode.OVERPRICED_LOT

        # Rule 7: Fair value (exactly at market price)
        if net_profit == 0:
            return Recommendation.SKIP, LotReasonCode.FAIR_VALUE_LOT

        # Rule 8: Clear BUY opportunity
        if (
            net_profit >= min_net_profit
            and net_profit_margin >= self.min_net_profit_margin_percent
            and aggregate_confidence >= self.min_aggregate_confidence_score
        ):
            return Recommendation.BUY, LotReasonCode.UNDERVALUED_LOT

        # Rule 9: Positive profit but below thresholds
        return Recommendation.MAYBE, LotReasonCode.FAIR_VALUE_LOT

    def _min_net_profit_for_currency(self, currency: str) -> Decimal:
        """Return the configured lot threshold for the breakdown currency."""
        try:
            return self.min_net_profit_by_currency[currency]
        except KeyError:
            raise ValueError(
                "No minimum lot net profit threshold configured for currency "
                f"{currency}"
            ) from None

    # ------------------------------------------------------------------
    # Opportunity score
    # ------------------------------------------------------------------

    def _calculate_opportunity_score(
        self,
        net_profit_margin: Decimal,
        net_profit: Decimal,
        aggregate_confidence: float,
        total_detected_games: int,
        valued_count: int,
    ) -> float:
        """Calculate opportunity score (0-100) using weighted components.

        The score is informative — it does NOT override safety rules.
        An incomplete or low-confidence lot may have a high score but
        will never receive a BUY recommendation.
        """
        completion_ratio = (
            valued_count / total_detected_games if total_detected_games > 0 else 0.0
        )

        margin_component = self._normalize_margin(net_profit_margin)
        profit_component = self._normalize_profit(net_profit)
        confidence_component = self._normalize_confidence(aggregate_confidence)
        completion_component = self._normalize_completion(completion_ratio)

        score = (
            margin_component * _WEIGHT_MARGIN
            + profit_component * _WEIGHT_PROFIT
            + confidence_component * _WEIGHT_CONFIDENCE
            + completion_component * _WEIGHT_COMPLETION
        )

        return round(max(0.0, min(100.0, score)), 1)

    @staticmethod
    def _normalize_margin(net_profit_margin: Decimal) -> float:
        """Normalize profit margin: 0%→0, 50%+→100."""
        return max(
            0.0,
            min(100.0, float(net_profit_margin / Decimal("50") * Decimal("100"))),
        )

    @staticmethod
    def _normalize_profit(net_profit: Decimal) -> float:
        """Normalize absolute profit: 0€→0, 50€+→100."""
        return max(
            0.0,
            min(100.0, float(net_profit / Decimal("50") * Decimal("100"))),
        )

    @staticmethod
    def _normalize_confidence(aggregate_confidence: float) -> float:
        """Normalize confidence: 0.0→0, 1.0→100."""
        return max(0.0, min(100.0, aggregate_confidence * 100.0))

    @staticmethod
    def _normalize_completion(completion_ratio: float) -> float:
        """Normalize completion: 0.0→0, 1.0→100."""
        return max(0.0, min(100.0, completion_ratio * 100.0))
