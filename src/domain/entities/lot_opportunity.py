"""Lot opportunity entity.

Represents the economic opportunity of buying a lot (bundle) of games.
"""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Final

from domain._decimal import require_decimal
from domain.currency import CurrencyMismatchError
from domain.entities.candidate_listing import CandidateListing
from domain.entities.game_valuation import GameValuation
from domain.entities.resale_economics import EconomicBreakdown
from domain.interfaces.arbitrage_opportunity_detector import Recommendation


class LotReasonCode(StrEnum):
    """Reason code for lot opportunity decisions.

    Separate from the individual ReasonCode because lot semantics differ:
    a lot can be undervalued even if individual games have varying prices.
    """

    UNDERVALUED_LOT = "undervalued_lot"
    FAIR_VALUE_LOT = "fair_value_lot"
    OVERPRICED_LOT = "overpriced_lot"
    LOW_AGGREGATE_CONFIDENCE = "low_aggregate_confidence"
    INCOMPLETE_VALUATION = "incomplete_valuation"
    NO_GAMES_DETECTED = "no_games_detected"
    INVALID_LOT_PRICE = "invalid_lot_price"
    UNRESOLVED_SALE_TERMS = "unresolved_sale_terms"
    UNKNOWN_CONTENT_CAPPED = "unknown_content_capped"
    # Above the last buyer Protection tier: the lot cannot be bought with shipping.
    PROTECTION_UNAVAILABLE = "protection_unavailable"


# Safety invariant, fixed in code and never configurable: a lot whose listing
# mentions content that could not be identified can be at most MAYBE.
UNKNOWN_CONTENT_RECOMMENDATION_CAP: Final = Recommendation.MAYBE
_CAP_GUARDED_FIELDS: Final = frozenset(
    {
        "recommendation",
        "reason",
        "unknown_extras",
        "unknown_extra_count",
        "buy_blocked_by_unknown_content",
    }
)


@dataclass
class LotOpportunity:
    """Economic opportunity of buying a complete lot of games.

    Computes aggregate metrics from individual game valuations.
    The lot price is compared against the sum of all game market values.

    Attributes:
        listing: The candidate listing (lot) being evaluated
        game_valuations: Individual valuations for each game in the lot
        lot_price: Total price of the lot (= listing.price)
        economic_breakdown: Single source of financial values and metrics
        aggregate_confidence_score: Mean of individual confidence scores
        recommendation: BUY, MAYBE, or SKIP
        reason: Why this recommendation was made
        opportunity_score: Numeric score 0-100 for ranking
        created_at: Opportunity detection timestamp
    """

    listing: CandidateListing
    game_valuations: tuple[GameValuation, ...]
    lot_price: Decimal
    aggregate_confidence_score: float
    recommendation: Recommendation
    reason: LotReasonCode
    opportunity_score: float
    created_at: datetime
    economic_breakdown: EconomicBreakdown
    # Unidentified extra content: 0 EUR of revenue and costs; caps the decision.
    unknown_extras: tuple[str, ...] = ()
    unknown_extra_count: int = 0
    # True when the lot would have been BUY without the unknown-content cap.
    buy_blocked_by_unknown_content: bool = False

    def __setattr__(self, name: str, value: object) -> None:
        """Re-check the unknown-content cap when a guarded field is reassigned."""
        if name not in _CAP_GUARDED_FIELDS or not getattr(self, "_cap_checked", False):
            object.__setattr__(self, name, value)
            return
        previous = getattr(self, name)
        object.__setattr__(self, name, value)
        try:
            self._check_unknown_content_cap()
        except ValueError:
            object.__setattr__(self, name, previous)
            raise

    def _check_unknown_content_cap(self) -> None:
        if type(self.unknown_extras) is not tuple or any(
            not isinstance(item, str) or not item.strip() for item in self.unknown_extras
        ):
            raise ValueError("unknown content fragments must be a tuple of non-empty text")
        if type(self.unknown_extra_count) is not int or self.unknown_extra_count < 0:
            raise ValueError("unknown content count must be a non-negative int")
        has_extras = bool(self.unknown_extras)
        if has_extras != (self.unknown_extra_count > 0):
            raise ValueError("unknown content fragments and count must be given together")
        if has_extras and self.recommendation is Recommendation.BUY:
            raise ValueError("A lot with unknown content can never be BUY")
        if has_extras and self.recommendation is Recommendation.MAYBE and (
            self.reason is not LotReasonCode.UNKNOWN_CONTENT_CAPPED
        ):
            raise ValueError("A MAYBE lot with unknown content must say it is capped")
        if self.reason is LotReasonCode.UNKNOWN_CONTENT_CAPPED and not has_extras:
            raise ValueError("The unknown content cap requires unknown content")
        if self.buy_blocked_by_unknown_content and (
            not has_extras or self.recommendation is not UNKNOWN_CONTENT_RECOMMENDATION_CAP
        ):
            raise ValueError("A BUY blocked by unknown content must be capped at MAYBE")

    def __post_init__(self) -> None:
        self._check_unknown_content_cap()
        object.__setattr__(self, "_cap_checked", True)
        if not isinstance(self.game_valuations, tuple):
            self.game_valuations = tuple(self.game_valuations)
        require_decimal("lot_price", self.lot_price, non_negative=True)
        if self.listing.currency != self.economic_breakdown.currency:
            raise CurrencyMismatchError(
                self.listing.currency,
                self.economic_breakdown.currency,
                "LotOpportunity",
            )
        for valuation in self.game_valuations:
            if valuation.currency != self.listing.currency:
                raise CurrencyMismatchError(
                    self.listing.currency,
                    valuation.currency,
                    "LotOpportunity",
                )

    @property
    def total_units(self) -> int:
        return sum(valuation.quantity for valuation in self.game_valuations)

    @property
    def reference_market_value(self) -> Decimal:
        return self.economic_breakdown.reference_market_value

    @property
    def expected_sale_revenue(self) -> Decimal:
        return self.economic_breakdown.expected_sale_revenue

    @property
    def net_expected_proceeds(self) -> Decimal:
        return self.economic_breakdown.net_expected_proceeds

    @property
    def net_profit(self) -> Decimal:
        return self.economic_breakdown.net_profit

    @property
    def net_profit_margin_percentage(self) -> Decimal:
        return self.economic_breakdown.net_profit_margin_percentage

    @property
    def net_roi_percentage(self) -> Decimal:
        return self.economic_breakdown.net_roi_percentage

    @property
    def acquisition_discount_to_reference_market_percentage(self) -> Decimal:
        return self.economic_breakdown.acquisition_discount_to_reference_market_percentage

    @property
    def break_even_sale_revenue(self) -> Decimal:
        return self.economic_breakdown.break_even_sale_revenue

    @property
    def currency(self) -> str:
        return self.economic_breakdown.currency

    @classmethod
    def from_valuations(
        cls,
        listing: CandidateListing,
        game_valuations: list[GameValuation],
        recommendation: Recommendation,
        reason: LotReasonCode,
        opportunity_score: float,
        economic_breakdown: EconomicBreakdown,
        unknown_extras: tuple[str, ...] = (),
        unknown_extra_count: int = 0,
        buy_blocked_by_unknown_content: bool = False,
    ) -> "LotOpportunity":
        """Create a LotOpportunity from individual game valuations.

        Uses the supplied economic breakdown as the sole source of financial
        values. The recommendation and opportunity_score are set by the caller.

        Calculations:
            lot_price = listing.price
            aggregate_confidence_score = mean of individual confidence scores

        Note: aggregate_confidence_score currently uses arithmetic mean.
        This may be replaced by a weighted mean in the future.

        Args:
            listing: The candidate lot listing
            game_valuations: Individual game valuations
            recommendation: BUY, MAYBE, or SKIP
            reason: Reason for the recommendation
            opportunity_score: Numeric score 0-100

        Returns:
            LotOpportunity with computed aggregate metrics
        """
        valuation_snapshot = tuple(game_valuations)
        lot_price = listing.price

        # Aggregate confidence: arithmetic mean of individual scores
        # Future: may be replaced by a weighted mean based on sample size
        if valuation_snapshot:
            aggregate_confidence_score = round(
                sum(v.confidence_score for v in valuation_snapshot)
                / len(valuation_snapshot),
                4,
            )
        else:
            aggregate_confidence_score = 0.0

        return cls(
            listing=listing,
            game_valuations=valuation_snapshot,
            lot_price=lot_price,
            aggregate_confidence_score=aggregate_confidence_score,
            recommendation=recommendation,
            reason=reason,
            opportunity_score=opportunity_score,
            created_at=datetime.now(),
            economic_breakdown=economic_breakdown,
            unknown_extras=unknown_extras,
            unknown_extra_count=unknown_extra_count,
            buy_blocked_by_unknown_content=buy_blocked_by_unknown_content,
        )
