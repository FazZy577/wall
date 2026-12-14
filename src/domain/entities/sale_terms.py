"""Conservative, marketplace-independent evidence about a sale's units and price."""

import re
import unicodedata
from dataclasses import dataclass, field
from decimal import Decimal
from enum import StrEnum
from typing import Final

from domain.entities import sale_text_lexicon as lexicon
from domain.entities.candidate_listing import CandidateListing
from domain.entities.detected_game import DetectedGame


class PriceBasis(StrEnum):
    TOTAL = "total"
    PER_UNIT = "per_unit"
    UNRESOLVED = "unresolved"


class SaleFragmentKind(StrEnum):
    """What one clause of the item list says about the contents of the sale."""

    KNOWN_ITEM = "known_item"
    NOISE = "noise"
    COUNT_CLAIM = "count_claim"
    CONTEXT_REFERENCE = "context_reference"
    UNKNOWN_EXTRA = "unknown_extra"
    COUNT_CONFLICT = "count_conflict"
    IDENTITY_CONFLICT = "identity_conflict"
    CONDITION_RISK = "condition_risk"
    EXCLUSION = "exclusion"


BLOCKING_FRAGMENT_KINDS: Final = frozenset(
    {
        SaleFragmentKind.UNKNOWN_EXTRA,
        SaleFragmentKind.COUNT_CONFLICT,
        SaleFragmentKind.IDENTITY_CONFLICT,
        SaleFragmentKind.CONDITION_RISK,
        SaleFragmentKind.EXCLUSION,
    }
)
# When one clause shows several kinds, the most restrictive (first) wins.
_PRECEDENCE: Final = (
    SaleFragmentKind.EXCLUSION,
    SaleFragmentKind.CONDITION_RISK,
    SaleFragmentKind.IDENTITY_CONFLICT,
    SaleFragmentKind.COUNT_CONFLICT,
    SaleFragmentKind.UNKNOWN_EXTRA,
    SaleFragmentKind.CONTEXT_REFERENCE,
    SaleFragmentKind.KNOWN_ITEM,
    SaleFragmentKind.COUNT_CLAIM,
    SaleFragmentKind.NOISE,
)
_RANK: Final = {kind: rank for rank, kind in enumerate(_PRECEDENCE)}


@dataclass(frozen=True, slots=True)
class SaleFragment:
    """One original clause of the item list and its typed reading."""

    text: str
    kind: SaleFragmentKind
    games: tuple[DetectedGame, ...] = ()
    declared_count: int | None = None
    unknown_extra_count: int = 0

    def __post_init__(self) -> None:
        if not isinstance(self.text, str) or not self.text.strip():
            raise ValueError("fragment text must be a non-empty original clause")
        if not isinstance(self.kind, SaleFragmentKind):
            raise ValueError("fragment kind must be SaleFragmentKind")
        if type(self.games) is not tuple or any(
            not isinstance(game, DetectedGame) for game in self.games
        ):
            raise ValueError("fragment games must be a tuple of DetectedGame")
        if self.declared_count is not None and (
            type(self.declared_count) is not int or self.declared_count < 0
        ):
            raise ValueError("declared_count must be a non-negative int")
        if type(self.unknown_extra_count) is not int or self.unknown_extra_count < 0:
            raise ValueError("unknown_extra_count must be a non-negative int")
        if self.unknown_extra_count and self.kind is not SaleFragmentKind.UNKNOWN_EXTRA:
            raise ValueError("only unknown extra fragments can count unknown items")

    @property
    def blocking(self) -> bool:
        return self.kind in BLOCKING_FRAGMENT_KINDS


@dataclass(frozen=True)
class SaleTerms:
    """Sale evidence. With fragments, unresolved_items is derived from them.

    ``content_resolved`` given by the caller carries quantity evidence found
    outside the item list; any blocking fragment always makes it False.
    """

    quantities: tuple[int, ...]
    price_basis: PriceBasis
    content_resolved: bool
    unresolved_items: tuple[str, ...] = ()
    fragments: tuple[SaleFragment, ...] = ()
    # Quantity evidence as given, before blocking fragments force content_resolved.
    quantity_evidence_resolved: bool = field(init=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "quantity_evidence_resolved", self.content_resolved)
        if not isinstance(self.unresolved_items, tuple) or any(
            not isinstance(item, str) or not item.strip() for item in self.unresolved_items
        ):
            raise ValueError("unresolved_items must be a tuple of non-empty original fragments")
        if type(self.fragments) is not tuple or any(
            not isinstance(fragment, SaleFragment) for fragment in self.fragments
        ):
            raise ValueError("fragments must be a tuple of SaleFragment")
        if self.fragments:
            derived = tuple(fragment.text for fragment in self.blocking_fragments)
            if self.unresolved_items and self.unresolved_items != derived:
                raise ValueError("unresolved_items must be the blocking fragments")
            object.__setattr__(self, "unresolved_items", derived)
        if self.unresolved_items:
            object.__setattr__(self, "content_resolved", False)

    @property
    def total_units(self) -> int:
        return sum(self.quantities)

    @property
    def resolved(self) -> bool:
        return self.content_resolved and self.price_basis is PriceBasis.TOTAL

    @property
    def blocking_fragments(self) -> tuple[SaleFragment, ...]:
        return tuple(fragment for fragment in self.fragments if fragment.blocking)

    @property
    def unknown_extras(self) -> tuple[str, ...]:
        """Original clauses naming content that could not be identified."""
        return tuple(
            fragment.text
            for fragment in self.fragments
            if fragment.kind is SaleFragmentKind.UNKNOWN_EXTRA
        )

    @property
    def only_unknown_extras_pending(self) -> bool:
        """A lot of two or more known titles, total price, whose only pending content is extras.

        Such a lot may be valued on its known games, but never above
        ``UNKNOWN_CONTENT_RECOMMENDATION_CAP``. Any other blocking kind keeps it unresolved.
        """
        blocking = self.blocking_fragments
        return (
            self.price_basis is PriceBasis.TOTAL
            and self.quantity_evidence_resolved
            and len(self.quantities) >= 2
            and bool(blocking)
            and all(fragment.kind is SaleFragmentKind.UNKNOWN_EXTRA for fragment in blocking)
        )

    @property
    def declared_counts(self) -> tuple[int, ...]:
        return tuple(
            fragment.declared_count
            for fragment in self.fragments
            if fragment.declared_count is not None
        )

    @property
    def declared_count(self) -> int | None:
        """The single declared number of games, or None if absent or inconsistent."""
        counts = set(self.declared_counts)
        return next(iter(counts)) if len(counts) == 1 else None

    @property
    def unknown_extra_count(self) -> int:
        """Lower bound of unidentified items: listed ones or a larger declared total."""
        listed = sum(fragment.unknown_extra_count for fragment in self.fragments)
        declared_excess = max(
            (count - self.total_units for count in self.declared_counts), default=0
        )
        return max(listed, declared_excess)


def _fold(text: str) -> str:
    """Casefold and remove accents, keeping punctuation."""
    text = unicodedata.normalize("NFKD", text.casefold())
    return "".join(char for char in text if not unicodedata.combining(char))


def _normalize(text: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]", " ", _fold(text)).split())


def _sequence(text: str) -> str:
    """Normalize like ``_normalize`` but keep list separators as ``+`` tokens."""
    return " ".join(re.sub(r"[^a-z0-9+]", " ", re.sub(r"[+,/&|]", " + ", _fold(text))).split())


_NUMBERS = lexicon.NUMBER_WORDS
_NUMBER = lexicon.NUMBER
_UNIT_PRICE = re.compile(
    r"\b(?:cada uno|cada una|cada juego|cada copia|cada unidad|"
    r"por unidad|por juego|por copia|precio unitario|unidad a|each)\b"
)
_UNCERTAIN_PRICE = re.compile(
    r"\b(?:desde|a partir de|precio a consultar|consultar precio|"
    r"precio orientativo|precio simbolico|precio por separado|"
    r"precios individuales|a elegir|por separado)\b"
)
_TOGETHER = lexicon.TOGETHER
_CONTEXT = lexicon.CONTEXT
# A dot ends a clause, except inside a number or after an initial: one capital
# letter alone ("Crash Bandicoot N. Sane Trilogy"). Roman numerals I, V and X
# are not initials ("Incluye GTA V. Envio rapido." is two clauses). 3A-1 d).
_CLAUSE_SPLIT = re.compile(r"[;\n]|(?<!\d)(?<![^A-Za-z0-9][A-HJ-UWYZ])(?<!^[A-HJ-UWYZ])\.(?!\d)")
# 3B-1 d): nor after a title abbreviation or between two letters ("Gear.Club").
_TITLE_ABBREVIATION_END = re.compile(
    r"(?<![A-Za-z0-9])(?:"
    + "|".join(sorted(lexicon.TITLE_ABBREVIATIONS, key=lambda word: (-len(word), word)))
    + r")$",
    re.IGNORECASE,
)
_LIST_MARKER = re.compile(r"^\s*(?:[-*•]\s*|\d+[.)]\s+)")
_MONEY = re.compile(r"\b\d+(?:[.,]\d{1,2})?\s*(?:€|euros?\b|eur\b)", re.IGNORECASE)


def _is_title_dot(section: str, start: int, position: int) -> bool:
    """A dot that belongs to a title: "Bros.", "Dr.", "Vol." or "Gear.Club".

    Without a space, only a capital after the dot continues the title:
    "oferta.solo lote" is still two sentences. Nothing that has its own reading
    is joined: context before the dot ("Busco Mario Bros. Mando roto"), nor a
    next sentence that is context, "incluye/contiene" or a risk ("Super Mario
    Bros. Incluye funda rota"), so the risk stays its own clause as before.
    """
    before = _normalize(section[start:position])
    if _CONTEXT.search(before) or lexicon.SOLD_SEPARATELY.search(before):
        return False
    following = _CLAUSE_SPLIT.search(section, position + 1)
    after = _normalize(section[position + 1 : following.start() if following else None])
    if (
        _CONTEXT.match(after)
        or lexicon.INCLUDES.match(after)
        or lexicon.CONDITION_RISK.search(after)
        or lexicon.SOLD_SEPARATELY.search(after)
    ):
        return False
    if _TITLE_ABBREVIATION_END.search(section, start, position):
        return True
    return (
        position > start
        and section[position - 1].isalpha()
        and section[position + 1 : position + 2].isupper()
    )


def _clauses(section: str) -> list[str]:
    """Split a section like _CLAUSE_SPLIT, keeping the title dots inside the clause."""
    clauses: list[str] = []
    start = 0
    for separator in _CLAUSE_SPLIT.finditer(section):
        if separator.group() == "." and _is_title_dot(section, start, separator.start()):
            continue
        clauses.append(section[start : separator.start()])
        start = separator.end()
    clauses.append(section[start:])
    return clauses


def _count(value: str) -> int:
    return int(value) if value.isdecimal() else _NUMBERS[value]


def assess_sale_terms(listing: CandidateListing, games: tuple[DetectedGame, ...]) -> SaleTerms:
    """Require clear total pricing and explicit quantity evidence; never infer copies
    from repeated mentions. Unsupported wording remains unresolved.
    """
    raw = f"{listing.title}\n{listing.description}"
    text = _normalize(raw)
    active_clauses: list[str] = []
    names = {
        _normalize(value) for game in games for value in (game.matched_text, game.canonical_name)
    } - {""}
    for clause in re.split(r"[;\n]|\.(?!\d)", raw):
        normalized = _normalize(clause)
        if _CONTEXT.match(normalized):
            continue
        if re.search(r"\b(?:vendido|disponible) por separado\b", normalized) and not any(
            re.search(rf"\b{re.escape(name)}\b", normalized) for name in names
        ):
            continue
        active_clauses.append(clause)
    price_text = _normalize(" ".join(active_clauses))
    price_text = re.sub(r"\bdlcs? (?:disponible|vendido) por separado\b", "", price_text)
    price_basis = PriceBasis.TOTAL
    if _UNIT_PRICE.search(price_text):
        price_basis = PriceBasis.PER_UNIT
    elif _UNCERTAIN_PRICE.search(price_text) or listing.price <= 0:
        price_basis = PriceBasis.UNRESOLVED
    # An explicit textual total must agree with the structured asking price.
    for value in re.findall(
        r"(\d+(?:[.,]\d{1,2})?)\s*(?:€|euros?|EUR)(?!\w)", " ".join(active_clauses), re.I
    ):
        if Decimal(value.replace(",", ".")) != listing.price:
            price_basis = PriceBasis.UNRESOLVED

    quantities: list[int] = []
    resolved = re.search(
        r"(?:[-−]\s*\d+|\d+[.,]\d+)\s*(?:copias|unidades|ejemplares)\b", raw, re.I
    ) is None
    for game in games:
        variants = {_normalize(game.matched_text), _normalize(game.canonical_name)} - {""}
        pattern = re.compile(
            r"\b(?:"
            + "|".join(re.escape(v) for v in sorted(variants, key=len, reverse=True))
            + r")\b"
        )
        counts: set[int] = set()
        reliable_occurrence = False
        contextual_occurrence = False
        for section in (listing.title, listing.description):
            for raw_clause in re.split(r"[.;\n]", section):
                clause = _normalize(raw_clause)
                for mention in pattern.finditer(clause):
                    before, after = clause[: mention.start()], clause[mention.end() :]
                    if _CONTEXT.search(before):
                        contextual_occurrence = True
                        continue
                    reliable_occurrence = True
                    for platform_name in (game.platform.value, game.platform.value.removeprefix("Nintendo ")):
                        after = re.sub(rf"^\s+{re.escape(_normalize(platform_name))}\b", "", after)
                    prefix = re.search(
                        rf"\b({_NUMBER})\s+(?:copias|unidades|ejemplares)\s+(?:de\s+)?$", before
                    )
                    suffix = re.match(
                        rf"\s+(?:x\s*({_NUMBER})|({_NUMBER})\s+(?:copias|unidades|ejemplares))\b",
                        after,
                    )
                    multiplier = re.search(rf"\b({_NUMBER})\s*x\s*$", before)
                    quantity_prefix = prefix or multiplier
                    if quantity_prefix is not None:
                        counts.add(_count(quantity_prefix.group(1)))
                    if suffix:
                        counts.add(_count(suffix.group(1) or suffix.group(2)))
        if contextual_occurrence and not reliable_occurrence:
            resolved = False
        if len(counts) > 1 or any(count < 1 or count > 100 for count in counts):
            resolved = False
        quantities.append(
            next(iter(counts)) if len(counts) == 1 and all(1 <= n <= 100 for n in counts) else 1
        )

    units = sum(quantities)
    if units > 1 and not (
        _TOGETHER.search(text)
        or "+" in raw
        or any(q > 1 for q in quantities)
        or re.search(rf"\b{_NUMBER}\s+(?:juegos|games)\b", text)
    ):
        resolved = False
    # Unassigned copy counts must not silently become one copy of each title.
    declared_copies = re.findall(rf"\b({_NUMBER})\s+(?:copias|unidades|ejemplares)\b", text)
    unassigned_multiplier = re.search(r"\b(?:x\s*\d+|\d+\s*x)\b", text)
    if (declared_copies or unassigned_multiplier) and all(q == 1 for q in quantities):
        resolved = False
    # Item-list clauses become typed fragments; the other clauses only carry
    # quantity evidence (a stated number of games, "otros juegos"), checked there.
    fragments, outside_list_resolved = _ItemListReader(games, units).read(listing)
    resolved = resolved and outside_list_resolved
    return SaleTerms(tuple(quantities), price_basis, resolved, (), fragments)


_OUTSIDE_LIST_COUNT = re.compile(rf"\b({_NUMBER})\s+juegos\b")
_OUTSIDE_LIST_OPEN_ENDED = re.compile(
    r"\b(?:otros? juegos?|mas juegos|varias copias|varias unidades|etc)\b"
)


_KNOWN = "knownitem"
# Words that never identify content in an item part (1B-2 noise + 3A-1 c state).
_NEUTRAL_WORDS: Final = lexicon.NOISE_WORDS | lexicon.STATE_WORDS
_HEADER_WORDS: Final = (
    lexicon.HEADER_LOT_WORDS
    | lexicon.HEADER_GAME_WORDS
    | lexicon.HEADER_CONNECTORS
    | lexicon.HEADER_ADJECTIVES
)
_HEADER_ANCHORS: Final = lexicon.HEADER_LOT_WORDS | lexicon.HEADER_GAME_WORDS
_PART_SEPARATORS: Final = frozenset({"+", "y", "e", "and"})
_REPEATED_ITEM: Final = re.compile(rf"\b{_KNOWN} repetid[oa]s?\b")


def _name_pattern(name: str) -> re.Pattern[str]:
    """Match a normalized name as whole words, tolerating list separators between them."""
    words = r"(?: \+)? ".join(re.escape(word) for word in name.split())
    return re.compile(rf"(?<![a-z0-9]){words}(?![a-z0-9])")


def _game_names(game: DetectedGame) -> tuple[str, ...]:
    names = {_normalize(game.matched_text), _normalize(game.canonical_name)} - {""}
    return tuple(sorted(names, key=lambda name: (-len(name), name)))


class _ItemListReader:
    """Read the item list of a sale (lot lines, '+' lists, 'incluye' lines) as fragments.

    Clauses outside the item list are not fragments; their quantity evidence is
    judged by ``assess_sale_terms`` as before. Each fragment keeps its original
    text, so unresolved content is reported exactly as the seller wrote it.
    """

    def __init__(self, games: tuple[DetectedGame, ...], units: int) -> None:
        self._units = units
        self._names = tuple((game, _game_names(game)) for game in games)
        all_names = sorted(
            {name for _, names in self._names for name in names}, key=lambda name: (-len(name), name)
        )
        self._patterns = {name: _name_pattern(name) for name in all_names}
        platforms = sorted(
            {
                _normalize(value)
                for game in games
                for value in (game.platform.value, game.platform.value.removeprefix("Nintendo "))
            }
            - {""},
            key=lambda value: (-len(value), value),
        )
        self._platforms = (
            re.compile(r"\b(?:" + "|".join(re.escape(value) for value in platforms) + r")\b")
            if platforms
            else None
        )
        platform_words = {word for platform in platforms for word in platform.split()}
        # Distinctive name words for partial references; platforms and numbers are not.
        self._words = tuple(
            (
                game,
                frozenset(
                    word
                    for name in names
                    for word in name.split()
                    if word not in platform_words and not word.isdecimal()
                ),
            )
            for game, names in self._names
        )

    def read(self, listing: CandidateListing) -> tuple[tuple[SaleFragment, ...], bool]:
        """Return the item-list fragments and the quantity evidence outside the list."""
        fragments: list[SaleFragment] = []
        outside_list_resolved = True
        lot_context = False
        item_list_seen = False
        for section in (listing.title, listing.description):
            for clause in _clauses(section):
                sequence = _sequence(_MONEY.sub("", _LIST_MARKER.sub("", clause)))
                normalized = " ".join(sequence.replace("+", " ").split())
                if not normalized:
                    continue
                text = clause.strip()
                referenced = self._referenced(sequence)
                listed = bool(_TOGETHER.search(normalized) or "+" in clause)
                context = _CONTEXT.match(normalized)
                if context or (lexicon.SOLD_SEPARATELY.search(normalized) and not referenced):
                    # Once an item list exists ("lote", "+", "juntos"), context about it counts.
                    if lot_context or item_list_seen or (listed and referenced):
                        fragments.append(
                            self._context_fragment(text, normalized[context.end():])
                            if context
                            else SaleFragment(text, SaleFragmentKind.CONTEXT_REFERENCE)
                        )
                    elif not context:
                        outside_list_resolved &= self._outside_list_resolved(normalized)
                    continue
                lot_context = lot_context or bool(lexicon.LOT_CONTEXT.search(normalized))
                includes = bool(lexicon.INCLUDES.match(normalized))
                if not (lot_context or (listed and (referenced or includes))):
                    outside_list_resolved &= self._outside_list_resolved(normalized)
                    continue
                item_list_seen = True
                if not lot_context and not referenced:
                    fragments.append(self._included_without_name(text, normalized))
                    continue
                fragments.append(self._item_fragment(text, sequence, normalized, referenced))
        return tuple(fragments), outside_list_resolved

    @staticmethod
    def _included_without_name(text: str, normalized: str) -> SaleFragment:
        """Outside a lot, "incluye X" without a known name (3A-2).

        Only the game's own packaging (b) and neutral state (c) are noise: "la
        caja original y el cartucho del juego". Risk keeps its kind, and any
        other word is extra content ("el modo Funky", "funda de regalo").
        """
        if lexicon.CONDITION_RISK.search(normalized):
            return SaleFragment(text, SaleFragmentKind.CONDITION_RISK)
        words = lexicon.OWN_PACKAGING.sub(" ", lexicon.PHOTO_REFERENCE.sub(" ", normalized))
        if all(word in _NEUTRAL_WORDS for word in words.split()):
            return SaleFragment(text, SaleFragmentKind.NOISE)
        return SaleFragment(text, SaleFragmentKind.UNKNOWN_EXTRA, unknown_extra_count=1)

    def _outside_list_resolved(self, normalized: str) -> bool:
        """A stated game count or open-ended wording outside the item list."""
        if _CONTEXT.search(normalized):
            return True
        if _OUTSIDE_LIST_OPEN_ENDED.search(normalized):
            return False
        return all(
            _count(match.group(1)) == self._units
            for match in _OUTSIDE_LIST_COUNT.finditer(normalized)
        )

    def _referenced(self, sequence: str) -> tuple[DetectedGame, ...]:
        return tuple(
            game
            for game, names in self._names
            if any(self._patterns[name].search(sequence) for name in names)
        )

    def _touches_lot(self, text: str) -> tuple[DetectedGame, ...]:
        """Games named in full or partially ("el GTA", "el RDR", "el Red Dead").

        A distinctive word of at least three letters that starts any word of a
        game's names counts as a reference. Over-matching only blocks a lot.
        """
        words = [
            word
            for word in text.split()
            if len(word) >= 3
            and word not in lexicon.GENERIC_NAME_LEADS
            and word not in lexicon.NOISE_WORDS
        ]
        return tuple(
            game
            for (game, names), (_, name_words) in zip(self._names, self._words, strict=True)
            if any(self._patterns[name].search(text) for name in names)
            or any(name_word.startswith(word) for word in words for name_word in name_words)
        )

    def _context_fragment(self, text: str, subject: str) -> SaleFragment:
        touched = self._touches_lot(subject)
        if touched:
            return SaleFragment(text, SaleFragmentKind.EXCLUSION, touched)
        return SaleFragment(text, SaleFragmentKind.CONTEXT_REFERENCE)

    def _item_fragment(
        self,
        text: str,
        sequence: str,
        normalized: str,
        referenced: tuple[DetectedGame, ...],
    ) -> SaleFragment:
        kinds: list[SaleFragmentKind] = [SaleFragmentKind.NOISE]
        contextual_suffix = _CONTEXT.search(normalized)
        own_text = normalized[: contextual_suffix.start()] if contextual_suffix else normalized
        if lexicon.CONDITION_RISK.search(own_text):
            kinds.append(SaleFragmentKind.CONDITION_RISK)
        work = sequence
        for pattern in self._patterns.values():  # longest names first
            work = pattern.sub(_KNOWN, work)
        work = lexicon.PLATFORM_SPELLING.sub(r"ps\1", work)
        if self._platforms is not None:
            work = self._platforms.sub(" ", work)
        work = " ".join(lexicon.PLATFORM_BRANDS.sub(" ", work).split())
        # A contextual suffix ("- no incluye caja") keeps the identity before it.
        head = _CONTEXT.split(work, maxsplit=1)[0]
        if contextual_suffix and self._touches_lot(normalized[contextual_suffix.end():]):
            kinds.append(SaleFragmentKind.EXCLUSION)
        declared = [
            _count(match.group(1) or match.group(2))
            for match in lexicon.COUNT_CLAIM.finditer(head)
        ]
        for count in declared:
            if count == self._units:
                kinds.append(SaleFragmentKind.COUNT_CLAIM)
            elif count > self._units:
                kinds.append(SaleFragmentKind.UNKNOWN_EXTRA)
            else:
                kinds.append(SaleFragmentKind.COUNT_CONFLICT)
        if len(set(declared)) > 1 or lexicon.UNCERTAIN_COPIES.search(head):
            kinds.append(SaleFragmentKind.COUNT_CONFLICT)
        header = self._is_template_header(head, counted=bool(declared))
        work = lexicon.COUNT_CLAIM.sub(" ", lexicon.POSITIVE_SIN_PHRASES.sub(" ", head))
        work = lexicon.COMMERCE_PHRASES.sub(" ", work)
        work = lexicon.PHOTO_REFERENCE.sub(" ", work)
        work = lexicon.UNIT_QUANTITY.sub(" ", work)
        work = lexicon.LEADING_MULTIPLIER.sub(" ", work)
        work = " ".join(lexicon.TRAILING_MULTIPLIER.sub(" ", work).split())
        unknown_parts = 0
        # 3A-3a d): "FIFA 10 (repetido)" says there are more copies, not how many:
        # the extra copy is unknown content, never a second valued unit.
        if _REPEATED_ITEM.search(work):
            kinds.append(SaleFragmentKind.UNKNOWN_EXTRA)
            unknown_parts += 1
        if not (header or lexicon.LOT_HEADING.fullmatch(work.replace(" + ", " "))):
            for part in self._parts(work):
                part_kind = self._part_kind(part)
                kinds.append(part_kind)
                unknown_parts += part_kind is SaleFragmentKind.UNKNOWN_EXTRA
        kind = min(kinds, key=_RANK.__getitem__)
        return SaleFragment(
            text,
            kind,
            referenced,
            declared[0] if declared else None,
            unknown_parts if kind is SaleFragmentKind.UNKNOWN_EXTRA else 0,
        )

    @staticmethod
    def _is_template_header(head: str, *, counted: bool) -> bool:
        """A clause made only of lot, game, connector and generic words (3A-1 a).

        Its count, if any, was already read as a claim and is checked against
        the detected games by the caller; any other word keeps it content.
        """
        words = lexicon.HEADER_CONSOLE.sub(r"\1 para", head).replace("+", " ").split()
        return any(word in _HEADER_ANCHORS for word in words) and all(
            word in _HEADER_WORDS
            or (counted and (word.isdecimal() or word in lexicon.NUMBER_WORDS))
            for word in words
        )

    @staticmethod
    def _parts(work: str) -> list[list[str]]:
        parts: list[list[str]] = [[]]
        for word in work.split():
            if word in _PART_SEPARATORS:
                parts.append([])
            else:
                parts[-1].append(word)
        return [part for part in parts if part]

    @staticmethod
    def _without_logistics(words: list[str]) -> list[str]:
        """Drop delivery wording and a place it introduces ("en Madrid").

        Any other word after the delivery wording is kept, so a product named
        there ("entrega en mano FIFA 19") is still read as content.
        """
        part = " ".join(words)
        delivery = lexicon.DELIVERY.search(part)
        if delivery is None or _KNOWN in part[delivery.start():]:
            return words
        kept: list[str] = []
        after_preposition = False
        for word in lexicon.DELIVERY.sub(" ", part[delivery.start():]).split():
            if word in lexicon.DELIVERY_PLACE_PREPOSITIONS:
                after_preposition = True
            elif word == "toda" and after_preposition:
                continue
            elif word in _NEUTRAL_WORDS or word in lexicon.DELIVERY_CONNECTORS:
                after_preposition = False
            elif after_preposition:
                after_preposition = False  # the place itself
            else:
                kept.append(word)
        return part[: delivery.start()].split() + kept

    @classmethod
    def _part_kind(cls, words: list[str]) -> SaleFragmentKind:
        words = cls._without_logistics(words)
        residual = [word for word in words if word != _KNOWN and word not in _NEUTRAL_WORDS]
        if _KNOWN in words:
            return SaleFragmentKind.IDENTITY_CONFLICT if residual else SaleFragmentKind.KNOWN_ITEM
        return SaleFragmentKind.UNKNOWN_EXTRA if residual else SaleFragmentKind.NOISE
