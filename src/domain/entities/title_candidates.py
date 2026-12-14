"""Title candidates: the list elements of a lot that no detected game explains (3B-1).

Pure and deterministic. It reads the SAME item-list fragments as assess_sale_terms
(no second parser) and keeps the elements of a marked list line ("- ...", "• ...",
"2. ...", "1- ...", a bullet symbol or emoji such as "✅") split on ",", "+", "|",
"·" and "•", then on a spaced dash before a remark: "&", "y" and "and" are part of
titles ("Ratchet & Clank", "Jak y Daxter"). Each element is normalized (no bullet, price, platform or
"(PS4)") and dropped when it is a detected game, a header, sale, logistics or state
wording, a risk, a context or one of the documented TITLE_CANDIDATE_CATEGORIES.

3A-3a: an unbulleted line is read only inside a block of at least three
consecutive short list lines (see _is_block_line); a prefix followed by numerals of
one kind ("FIFA 20 y 23", "WWE 2K20 y 2K22") gives one title per numeral; a copy
count ("x 2", "2x", "(2 copias)", "repetido") is read into ``copies`` and removed
from the title. Blocking fragments (risk, exclusion, conflicts) are never read.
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
    _RANK,
    SaleFragmentKind,
    _count,
    _normalize,
    assess_sale_terms,
)
from domain.value_objects.numerals import numeral_value

_READ_KINDS: Final = frozenset({SaleFragmentKind.UNKNOWN_EXTRA, SaleFragmentKind.IDENTITY_CONFLICT})
# A price, with or without its parenthesis: "15€", "(5 euros)", "20e", "GP__22 eur".
_PRICE: Final = re.compile(
    r"\(?\s*(?<![\d.,])\d+(?:[.,]\d{1,2})?\s*(?:€|euros?\b|eur\b|e\b)\s*\)?", re.IGNORECASE
)
_ELEMENT_SEPARATOR: Final = re.compile(r"[,+;|·•]")
# A spaced dash separates an element from its remarks ("Pokémon Púrpura - Edición
# PAL"); a blocked remark ("Village - NO INCLUIDO") drops the element with it.
_REMARK_SEPARATOR: Final = re.compile(r"\s[-–—]\s")
# 3A-3a a): list markers the sale terms do not strip. Bullet symbols and the emojis
# sellers use as bullets (check marks, arrows, small shapes, a pointing hand, stars);
# a pictograph that opens a sentence ("📦 Contenido:", "📸 Las fotos...") is not one.
# Numbering with a dash needs a space after it, so "1-2-Switch" is a title.
_EXTRA_MARKER: Final = re.compile(
    r"^\s*(?:[–—·|▪▫◾◽■□●○◆◇►▶▸➡➤→✓✔☑✅🔹🔸🔷🔶👉⭐★☆]\ufe0f?\s*|\d+\s?-\s+)"
)
# 3A-3a b): an unbulleted line is a list element only inside a block of at least
# _BLOCK_MIN_LINES consecutive lines (no empty line between them) of at most
# _BLOCK_MAX_WORDS words, without sentence punctuation, read by the sale terms as
# item content (a known, an unknown or a conflicting item; never noise, a count, a
# context, a risk or an exclusion). 8 words cover 98 % of the game lines of the
# P-2 fixture (367 of 373) and all its unbulleted ones.
_BLOCK_MIN_LINES: Final = 3
_BLOCK_MAX_WORDS: Final = 8
_BLOCK_KINDS: Final = frozenset(
    {
        SaleFragmentKind.KNOWN_ITEM,
        SaleFragmentKind.UNKNOWN_EXTRA,
        SaleFragmentKind.IDENTITY_CONFLICT,
    }
)
_SENTENCE_PUNCTUATION: Final = re.compile(r"[.:;?!]\s*$|[¿¡]")
# 3A-3a d): a copy count; a capital X joined to a number is part of a title ("Mega
# Man X2"), so only a lower-case "x" or "×" is a trailing multiplier.
_TRAILING_COPIES: Final = re.compile(r"\s+[x×]\s?(\d{1,2})\s*$")
_LEADING_COPIES: Final = re.compile(r"^\s*(\d{1,2})\s?[xX×]\s+")
_UNIT_COPIES: Final = re.compile(rf"^(.*?)\s({lexicon.NUMBER}) (?:copias|unidades|ejemplares)$")
_REPEATED: Final = re.compile(r"\brepetid[oa]s?$")
# 3A-3a c): a numeral after a common prefix: arabic (up to three digits), a year of
# four digits, a roman numeral, or a "2Kxx" sports year.
_SPORTS_YEAR: Final = re.compile(r"2k\d{2}")
_ROMAN: Final = re.compile(r"[ivx]+")
_TITLE_CONNECTORS: Final = frozenset({"y", "e", "and"})
_NEUTRAL: Final = lexicon.NOISE_WORDS | lexicon.STATE_WORDS
# Trimmed from the end of an element; a lot word stays ("Hasbro Family Fun Pack").
_TRAILING_NOISE: Final = _NEUTRAL - lexicon.HEADER_LOT_WORDS
_LEADING_NOISE: Final = frozenset({"videojuego", "vendo"})
_NOT_INCLUDED: Final = re.compile(r"\bno (?:incluid[oa]s?|incluye|viene)\b")


@dataclass(frozen=True)
class TitleCandidate:
    """A title to look up: normalized text, the listing's platform, its source fragment
    and the copies the seller wrote for it (3A-3a; informative: the sale terms read
    the quantity again once the title is known)."""

    title: str
    platform: Platform | None
    fragment: str
    copies: int = 1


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
    fragments = assess_sale_terms(listing, detected_games).fragments
    kinds: dict[str, SaleFragmentKind] = {}
    for fragment in fragments:
        known = kinds.get(fragment.text)
        if known is None or _RANK[fragment.kind] < _RANK[known]:
            kinds[fragment.text] = fragment.kind
    # Only a lot lists several games: production asks for lots only (is_lot_title).
    block = (
        _block_lines(listing.description, kinds) if is_lot_title(listing.title) else frozenset()
    )
    candidates: dict[str, TitleCandidate] = {}
    for fragment in fragments:
        if fragment.kind not in _READ_KINDS:
            continue
        marker = _marker(fragment.text)
        if marker is None and fragment.text not in block:
            continue
        body = _PRICE.sub(" ", fragment.text[marker:] if marker is not None else fragment.text)
        for element in _elements(body):
            copies, element = _copies(element)
            parts = _REMARK_SEPARATOR.split(element)
            if any(_blocked(_normalize(part)) for part in parts):
                continue
            for part in parts:
                if copies == 1:
                    copies, part = _copies(part)
                for title in _titles(part, names):
                    if title not in candidates:
                        candidates[title] = TitleCandidate(title, platform, fragment.text, copies)
    return tuple(candidates.values())


def is_lot_title(title: str) -> bool:
    """A listing title that announces a lot: "lote", "lot", "pack" or "bundle", or a
    count of games ("2 juegos"); the same lexicon the sale terms read (3B-3).

    Only the title: a single-game listing that mentions another lot in its
    description ("también vendo lote...") keeps the single-game path.
    """
    normalized = _normalize(title)
    return bool(lexicon.LOT_CONTEXT.search(normalized) or lexicon.COUNT_CLAIM.search(normalized))


def _marker(text: str) -> int | None:
    """Where the list marker of a line ends, or None when the line has none."""
    match = _LIST_MARKER.match(text) or _EXTRA_MARKER.match(text)
    return match.end() if match else None


def _block_lines(description: str, kinds: dict[str, SaleFragmentKind]) -> frozenset[str]:
    """The unbulleted lines of the description that form a list block (3A-3a b)."""
    readable: set[str] = set()
    run: list[str] = []
    for line in [*description.split("\n"), ""]:
        text = line.strip()
        if text and _is_block_line(text, kinds):
            run.append(text)
            continue
        if len(run) >= _BLOCK_MIN_LINES:
            # A single word on top of the block may be a heading without its colon
            # ("Adicionales"): it still makes the block, but it is not read.
            readable.update(run[1:] if len(_normalize(run[0]).split()) == 1 else run)
        run = []
    return frozenset(readable)


def _is_block_line(text: str, kinds: dict[str, SaleFragmentKind]) -> bool:
    """A short unbulleted line that the sale terms read, whole, as item content.

    A bulleted line is read as before and never completes a block; a line split
    into several clauses (a sentence dot, ";") is not one fragment, so not a line.
    """
    if _marker(text) is not None or kinds.get(text) not in _BLOCK_KINDS:
        return False
    if _SENTENCE_PUNCTUATION.search(text):
        return False
    return len(_normalize(text).split()) <= _BLOCK_MAX_WORDS


def _elements(body: str) -> list[str]:
    """Split a list line into elements. A comma followed by numerals only ("NBA 2K19,
    2K20 y 2K21") does not split: the multi-title rule needs the whole run."""
    parts = re.split(f"({_ELEMENT_SEPARATOR.pattern})", body)
    elements = [parts[0]]
    for separator, part in zip(parts[1::2], parts[2::2], strict=True):
        if separator == "," and _continues_numerals(elements[-1], part):
            elements[-1] = f"{elements[-1]},{part}"
        else:
            elements.append(part)
    return elements


def _continues_numerals(previous: str, text: str) -> bool:
    """``text`` holds only numerals (and connectors) of the kind ``previous`` ends with."""
    words = _normalize(text.replace("&", " y ")).split()
    before = _normalize(previous).split()
    kind = _numeral_kind(before[-1]) if before else None
    numerals = [word for word in words if word not in _TITLE_CONNECTORS]
    return kind is not None and bool(numerals) and all(_numeral_kind(w) == kind for w in numerals)


def _copies(element: str) -> tuple[int, str]:
    """The copies written in an element ("x 2", "2x", "(2 copias)", "repetido")."""
    for pattern in (_TRAILING_COPIES, _LEADING_COPIES):
        match = pattern.search(element)
        if match:
            # "x 0" is no count: removed from the title, one copy as by default.
            copies = max(int(match.group(1)), 1)
            return copies, element[: match.start()] + " " + element[match.end() :]
    text = _normalize(element)
    unit = _UNIT_COPIES.match(text)
    if unit and _count(unit.group(2)) >= 1:
        return _count(unit.group(2)), unit.group(1)
    if _REPEATED.search(text):
        # "Repetido" says there is more than one copy, not how many: at least two.
        return 2, _REPEATED.sub(" ", text)
    return 1, element


def _numeral_kind(word: str) -> str | None:
    """The kind of a title numeral (3A-3a c), or None when the word is not one."""
    if _SPORTS_YEAR.fullmatch(word):
        return "sports_year"
    if not word.isascii() or numeral_value(word) is None:
        return None
    if word.isdecimal():
        return "year" if len(word) == 4 else "arabic" if len(word) <= 3 else None
    return "roman" if _ROMAN.fullmatch(word) else None


def _split_numerals(text: str) -> list[str]:
    """ "fifa 20 y 23" -> ["fifa 20", "fifa 23"]: a prefix, then two or more numerals
    of ONE kind, each pair joined by "y", "e", "and", "&" or a comma. Anything else
    stays whole ("mario y sonic", "battlefield 1 4 y v", "toy story 2 y tres")."""
    words = text.split()
    numerals: list[str] = []
    index = len(words)
    while index > 0 and _numeral_kind(words[index - 1]) is not None:
        numerals.insert(0, words[index - 1])
        index -= 1
        if index < 2 or words[index - 1] not in _TITLE_CONNECTORS:
            break
        if _numeral_kind(words[index - 2]) is None:
            break
        index -= 1
    prefix = words[:index]
    if len(numerals) < 2 or len({_numeral_kind(word) for word in numerals}) != 1 or not prefix:
        return [text]
    return [" ".join([*prefix, numeral]) for numeral in numerals]


def _titles(element: str, names: tuple[re.Pattern[str], ...]) -> list[str]:
    """The normalized titles of one list element: none, one, or one per numeral."""
    if _blocked(_normalize(element)):
        return []
    split = _split_numerals(_clean(_normalize(re.sub(r"[,&]", " y ", element))))
    if len(split) == 1:
        title = _title(element, names)
        return [title] if title else []
    return [title for part in split if (title := _title(part, names))]


def _blocked(text: str) -> bool:
    """Risk, context, "no incluido" or "vendido por separado": never a title."""
    return bool(
        lexicon.CONDITION_RISK.search(text)
        or lexicon.CONTEXT.search(text)
        or _NOT_INCLUDED.search(text)
        or lexicon.SOLD_SEPARATELY.search(text)
    )


def _clean(text: str) -> str:
    """A normalized element without platform names and leading or trailing noise."""
    text = lexicon.PLATFORM_NAMES.sub(" ", lexicon.PLATFORM_SPELLING.sub(r"ps\1", text))
    return " ".join(_trimmed(text.split()))


def _trimmed(words: list[str]) -> list[str]:
    while words and words[0] in _LEADING_NOISE:
        words.pop(0)
    while words and words[-1] in _TRAILING_NOISE:
        words.pop()
    return words


def _title(element: str, names: tuple[re.Pattern[str], ...]) -> str | None:
    """The normalized title of one list element, or None when it is not a title."""
    text = _normalize(element)
    if any(name.search(text) for name in names) or _blocked(text):
        return None
    words = _clean(text).split()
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
