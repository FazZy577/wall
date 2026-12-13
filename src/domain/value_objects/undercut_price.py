"""The user's own pricing rule, "undercut_cheapest" (7-1).

User (review sheet 7-1, 2026-12-13, looking at the listings): "miro el mas barato;
si esta solo y por debajo del resto es una ganga puntual y no me fio, miro el
siguiente; me pongo a ese precio, o 0,50 por debajo si hay 3 o mas a ese precio".

Over the clean comparables (cheap junk and Tukey's expensive outliers already
removed, as for the typical price):
1. Anchor set: the comparables that do not state a condition risk (no box,
   cartridge only, broken...: the CONDITION_RISK lexicon). "Cartucho" or
   "formato tarjeta" alone is not a risk: Wallapop writes it for every Switch
   cartridge. If every comparable states a risk, all of them are used (fallback).
2. Anchor: the second cheapest price of the anchor set, i.e. the lowest price P
   with at least 2 comparables at <= P. A cheapest price that is alone is a
   one-off bargain the user does not trust; when two share it, it is the anchor.
   With a single comparable, that one is the anchor (fallback).
3. n_anchor: comparables of the anchor set within tie_tolerance of the anchor
   (29.99 and 30 are the same price for a person).
4. n_anchor >= many_listings (K): anchor - undercut_step; otherwise the anchor.
5. Floor: an undercut never goes below the floor (the junk cut) nor 0.01, and
   never raises the price above the anchor.
The price therefore never exceeds the anchor, which never exceeds the second
cheapest comparable of the anchor set.

Confidence: the default score (sample size x dispersion) times
(1 - (median - anchor) / median), the distance between the anchor and the bulk
of the market; capped at SMALL_SAMPLE_CONFIDENCE_CAP (VERY_LOW) when the anchor
set has fewer than UNDERCUT_MIN_SAMPLE comparables or on a fallback.

Pure domain: Decimal only, no I/O. The economics quick-sale discount must be 0
with this rule: the undercut already goes inside it.
"""

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_FLOOR, ROUND_HALF_UP, Decimal
from enum import StrEnum
from typing import Final

from domain.entities import sale_text_lexicon as lexicon

CENT: Final = Decimal("0.01")
UNDERCUT_MIN_SAMPLE: Final = 4
SMALL_SAMPLE_CONFIDENCE_CAP: Final = 0.29  # below the LOW threshold (0.30): VERY_LOW


def _require_finite_decimal(name: str, value: object) -> Decimal:
    if not isinstance(value, Decimal):
        raise TypeError(f"{name} must be a Decimal")
    if not value.is_finite():
        raise ValueError(f"{name} must be finite")
    return value


class UndercutDecision(StrEnum):
    """What the rule did with the anchor price."""

    MATCH = "match"  # few listings at the anchor price: same price
    UNDERCUT = "undercut"  # many listings at the anchor price: one step below


@dataclass(frozen=True)
class UndercutPriceParameters:
    """Parameters of the user's rule; Decimal for every amount or ratio."""

    low_junk_ratio: Decimal  # prices below ratio * median are junk (shared with typical)
    many_listings: int  # K: listings at the anchor price that count as "many"
    undercut_step: Decimal  # how much below the anchor with many listings
    tie_tolerance: Decimal  # prices within this distance of the anchor are the same price

    def __post_init__(self) -> None:
        ratio = _require_finite_decimal("low_junk_ratio", self.low_junk_ratio)
        step = _require_finite_decimal("undercut_step", self.undercut_step)
        tie = _require_finite_decimal("tie_tolerance", self.tie_tolerance)
        if not Decimal("0") < ratio < Decimal("1"):
            raise ValueError("low_junk_ratio must be greater than 0 and less than 1")
        if step <= 0:
            raise ValueError("undercut_step must be greater than 0")
        if tie < 0:
            raise ValueError("tie_tolerance must be non-negative")
        if type(self.many_listings) is not int:
            raise TypeError("many_listings must be an integer")
        if self.many_listings < 2:
            raise ValueError("many_listings must be at least 2")


DEFAULT_UNDERCUT_PRICE_PARAMETERS: Final = UndercutPriceParameters(
    low_junk_ratio=Decimal("0.50"),
    many_listings=3,
    undercut_step=Decimal("0.50"),
    tie_tolerance=Decimal("0.10"),
)


@dataclass(frozen=True)
class AnchorCandidate:
    """One clean comparable: its price and whether it states a condition risk."""

    price: Decimal
    excluded: bool = False


@dataclass(frozen=True)
class UndercutSelection:
    """The price of the rule and every step that led to it (for the report)."""

    price: Decimal
    anchor: Decimal
    cheapest: Decimal  # cheapest price of the anchor set
    cheapest_ignored: bool  # the cheapest was alone and the next price was used
    anchor_count: int  # n_anchor: anchor-set prices within the tie tolerance
    decision: UndercutDecision
    many_listings: int
    undercut_step: Decimal
    anchor_set_size: int
    excluded_count: int  # left out of the anchor set for a condition risk
    small_sample: bool  # anchor set below UNDERCUT_MIN_SAMPLE, or fallback
    fallback: bool  # fewer than 2 to compare (or every comparable excluded)


def _cents(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def select_undercut_price(
    candidates: Sequence[AnchorCandidate],
    floor: Decimal,
    parameters: UndercutPriceParameters,
) -> UndercutSelection:
    """Steps 1-5 of the rule over already clean comparables."""
    if not candidates:
        raise ValueError("undercut price needs at least one comparable")
    floor = _require_finite_decimal("floor", floor)
    if floor < 0:
        raise ValueError("floor must be non-negative")
    for candidate in candidates:
        _require_finite_decimal("price", candidate.price)

    kept = sorted(candidate.price for candidate in candidates if not candidate.excluded)
    excluded_count = len(candidates) - len(kept)
    fallback = len(kept) < 2
    pool = kept if kept else sorted(candidate.price for candidate in candidates)
    if len(pool) < 2:
        fallback = True
    anchor = pool[1] if len(pool) >= 2 else pool[0]
    tie = parameters.tie_tolerance
    anchor_count = sum(1 for price in pool if abs(price - anchor) <= tie)
    cheapest_ignored = anchor - pool[0] > tie

    if anchor_count >= parameters.many_listings:
        decision = UndercutDecision.UNDERCUT
        lowest = max(floor, CENT)
        price = min(max(anchor - parameters.undercut_step, lowest), anchor)
    else:
        decision = UndercutDecision.MATCH
        price = anchor
    rounded = _cents(price)
    if rounded > anchor:  # rounding must never lift the price above the anchor
        rounded = anchor.quantize(CENT, rounding=ROUND_FLOOR)
    return UndercutSelection(
        price=rounded,
        anchor=anchor,
        cheapest=pool[0],
        cheapest_ignored=cheapest_ignored,
        anchor_count=anchor_count,
        decision=decision,
        many_listings=parameters.many_listings,
        undercut_step=parameters.undercut_step,
        anchor_set_size=len(pool),
        excluded_count=excluded_count,
        small_sample=fallback or len(pool) < UNDERCUT_MIN_SAMPLE,
        fallback=fallback,
    )


def undercut_confidence(base: float, selection: UndercutSelection, median: Decimal) -> float:
    """The default confidence times the anchor's distance to the median, capped if small."""
    _require_finite_decimal("median", median)
    factor = 1.0
    if median > 0 and selection.anchor < median:
        factor = float(1 - (median - selection.anchor) / median)
    confidence = round(base * factor, 2)
    if selection.small_sample:
        return min(confidence, SMALL_SAMPLE_CONFIDENCE_CAP)
    return confidence


def _normalize(text: str) -> str:
    folded = unicodedata.normalize("NFKD", text.casefold())
    folded = "".join(char for char in folded if not unicodedata.combining(char))
    return " ".join(re.sub(r"[^a-z0-9]", " ", folded).split())


def states_condition_risk(title: str, description: str) -> bool:
    """Whether a clause of the listing states a condition risk (no box, broken...)."""
    for section in (title, description):
        for clause in re.split(r"[.;\n]", section):
            text = lexicon.MISSING_PART.sub("sin ", _normalize(clause))
            if lexicon.CONDITION_RISK.search(text):
                return True
    return False
