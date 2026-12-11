"""Title candidates: the list elements of a lot that no detected game explains (3B-1).

Pure and deterministic. It reads the SAME item-list fragments as assess_sale_terms
(no second parser) and keeps the elements of a marked list line ("- ...", "• ...",
"2. ...") split on "," and "+": "&", "y" and "and" are part of titles ("Ratchet &
Clank", "Jak y Daxter"). Each element is normalized (no bullet, price, platform or
"(PS4)") and dropped when it is a detected game, a header, sale, logistics or state
wording, a risk, a context or one of the documented TITLE_CANDIDATE_CATEGORIES.
The result only says which titles to look up; it never decides a disposition.
"""

import re
from dataclasses import dataclass
from typing import Final

from domain.entities import sale_text_lexicon as lexicon
from domain.entities.candidate_listing import CandidateListing
from domain.entities.detected_game import DetectedGame, Platform
from domain.entities.sale_terms import (
    _LIST_MARKER,
    SaleFragmentKind,
    _normalize,
    assess_sale_terms,
)

_READ_KINDS: Final = frozenset({SaleFragmentKind.UNKNOWN_EXTRA, SaleFragmentKind.IDENTITY_CONFLICT})
# A price, with or without its parenthesis: "15€", "(5 euros)", "20e", "GP__22 eur".
_PRICE: Final = re.compile(
    r"\(?\s*(?<![\d.,])\d+(?:[.,]\d{1,2})?\s*(?:€|euros?\b|eur\b|e\b)\s*\)?", re.IGNORECASE
)
_ELEMENT_SEPARATOR: Final = re.compile(r"[,+;]")
_NEUTRAL: Final = lexicon.NOISE_WORDS | lexicon.STATE_WORDS
# Trimmed from the end of an element; a lot word stays ("Hasbro Family Fun Pack").
_TRAILING_NOISE: Final = _NEUTRAL - lexicon.HEADER_LOT_WORDS
_LEADING_NOISE: Final = frozenset({"videojuego", "vendo"})
_NOT_INCLUDED: Final = re.compile(r"\bno (?:incluid[oa]s?|incluye|viene)\b")


@dataclass(frozen=True)
class TitleCandidate:
    """A title to look up: normalized text, the listing's platform and its source fragment."""

    title: str
    platform: Platform | None
    fragment: str


def extract_title_candidates(
    listing: CandidateListing,
    detected_games: tuple[DetectedGame, ...],
    platform: Platform | None = None,
    listing_platforms: tuple[Platform, ...] = (),
) -> tuple[TitleCandidate, ...]:
    """Return the unrecognized titles of the lot's item list, once each, in text order.

    The platform is the given one, else the single platform of the detected games,
    else (3B-8) the listing's own platform when it mentions exactly one, else None
    (several platforms or none: the caller decides).
    """
    if platform is None:
        platforms = {game.platform for game in detected_games}
        if len(platforms) == 1:
            platform = next(iter(platforms))
        elif len(set(listing_platforms)) == 1:
            platform = listing_platforms[0]
    names = tuple(
        re.compile(rf"\b{re.escape(name)}\b")
        for name in sorted(
            {_normalize(v) for g in detected_games for v in (g.canonical_name, g.matched_text)}
            - {""}
        )
    )
    candidates: dict[str, TitleCandidate] = {}
    for fragment in assess_sale_terms(listing, detected_games).fragments:
        if fragment.kind not in _READ_KINDS or not _LIST_MARKER.match(fragment.text):
            continue
        body = _PRICE.sub(" ", _LIST_MARKER.sub("", fragment.text))
        for element in _ELEMENT_SEPARATOR.split(body):
            title = _title(element, names)
            if title and title not in candidates:
                candidates[title] = TitleCandidate(title, platform, fragment.text)
    return tuple(candidates.values())


def is_lot_title(title: str) -> bool:
    """A listing title that announces a lot: "lote", "lot", "pack" or "bundle", or a
    count of games ("2 juegos"); the same lexicon the sale terms read (3B-3).

    Only the title: a single-game listing that mentions another lot in its
    description ("también vendo lote...") keeps the single-game path.
    """
    normalized = _normalize(title)
    return bool(lexicon.LOT_CONTEXT.search(normalized) or lexicon.COUNT_CLAIM.search(normalized))


def _title(element: str, names: tuple[re.Pattern[str], ...]) -> str | None:
    """The normalized title of one list element, or None when it is not a title."""
    text = _normalize(element)
    if any(name.search(text) for name in names):
        return None
    if lexicon.CONDITION_RISK.search(text) or lexicon.CONTEXT.search(text):
        return None
    if _NOT_INCLUDED.search(text) or lexicon.SOLD_SEPARATELY.search(text):
        return None
    text = lexicon.PLATFORM_NAMES.sub(" ", lexicon.PLATFORM_SPELLING.sub(r"ps\1", text))
    words = text.split()
    while words and words[0] in _LEADING_NOISE:
        words.pop(0)
    while words and words[-1] in _TRAILING_NOISE:
        words.pop()
    if not _is_title(words):
        return None
    return " ".join(words)


def _is_title(words: list[str]) -> bool:
    if not words or all(word.isdecimal() or word in _NEUTRAL for word in words):
        return False
    if words[0] in lexicon.TITLE_REMARK_LEADS or lexicon.INCLUDES.match(" ".join(words)):
        return False
    vocabulary = set(words)
    return not (
        vocabulary & lexicon.TITLE_STOP_WORDS
        or vocabulary & lexicon.TITLE_GAME_WORDS
        or vocabulary & lexicon.TITLE_SENTENCE_WORDS
    )
