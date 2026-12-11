"""IGDB alias filter (3B-2 rule 6): which alternative names may become detection aliases.

Pure. Each discarded alias keeps its reason so the registry can record it for audit.
Comparisons use the registry's normalization and EQUALITY: an alias that only
contains a generic word ("Sea Quest Deluxe") is a name, the word alone is not.

3B-5 adds a provider-level screening BEFORE those rules (screen_provider_aliases):
only aliases of an allowed kind (the provider's comment), never a file name, never
the name of another game of the same answer. 3B-7 adds the text rule (new_words):
no word the game's name does not justify, except in translated titles. Both learning
paths (lot titles and B09) use screen_learned_aliases. The documented kinds and
examples are in docs/lexicon/README.md.
"""

import re
from typing import Final

from application.interfaces.game_metadata import GameMetadata
from domain.entities import sale_text_lexicon as lexicon
from domain.entities.detected_game import Platform
from domain.value_objects.numerals import has_name, numeral_value, numerals_equivalent
from infrastructure.matching.platform_lexical_matcher import PlatformLexicalMatcher

# The registry's own platform names, plus the bare brands.
_PLATFORM_VALUES: Final = frozenset(
    PlatformLexicalMatcher.normalize_text(platform.value)
    for platform in Platform
    if platform is not Platform.UNKNOWN
) | {"playstation", "play station", "nintendo", "xbox", "sony"}


def _is_platform(normalized: str) -> bool:
    if normalized in _PLATFORM_VALUES:
        return True
    spelled = lexicon.PLATFORM_SPELLING.sub(r"ps\1", normalized)
    return bool(lexicon.PLATFORM_NAMES.fullmatch(spelled))


def _reason(normalized: str, occupied: set[str] | frozenset[str]) -> str | None:
    compact = normalized.replace(" ", "")
    if len(compact) <= 3:
        return "short"
    if compact.isdecimal():
        return "numeric"
    if _is_platform(normalized):
        return "platform"
    if normalized in lexicon.GENERIC_ALIAS_WORDS:
        return "generic"
    if has_name(occupied, normalized):  # 3B-9: up to the form of a numeral
        return "collision"
    return None


def filter_aliases(
    name: str, aliases: tuple[str, ...], occupied: set[str] | frozenset[str]
) -> tuple[tuple[str, ...], tuple[tuple[str, str], ...]]:
    """Return (kept aliases, (discarded alias, reason) pairs), both in input order.

    ``occupied`` holds the normalized names of every OTHER identity. Repeats and
    the game's own name are dropped silently: they are not new names.
    """
    normalize = PlatformLexicalMatcher.normalize_text
    seen = {normalize(name)}
    kept: list[str] = []
    discarded: list[tuple[str, str]] = []
    for alias in aliases:
        normalized = normalize(alias)
        if normalized in seen:
            continue
        seen.add(normalized)
        reason = _reason(normalized, occupied)
        if reason is None:
            kept.append(alias)
        else:
            discarded.append((alias, reason))
    return tuple(kept), tuple(discarded)


# --- 3B-5: provider-level screening ------------------------------------------------------

# Casefolded IGDB alias comments that name THIS game for a buyer: abbreviations,
# spellings, stylings and its Spanish or English title. The exact comment values are
# NOT verified against a real answer yet (3B-4 did not record them): anything else,
# and a missing comment, is discarded (the prudent default).
ALLOWED_ALIAS_KINDS: Final = frozenset(
    {
        "abbreviation",
        "acronym",
        "alternative spelling",
        "alternative title",  # 3B-6: seen in a real answer; still filtered below
        "stylized title",
        "spanish title",
        "english title",
    }
)
_LOCALIZED_KIND: Final = re.compile(r"(spanish|english) title - (translated|translation|localized)")
_FILE_NAME: Final = re.compile(
    r"\.(exe|app|apk|ipa|dmg|bat|cmd|sh|bin|elf|xex|iso|nsp|xci|pkg|cia|nds|rom)$",
    re.IGNORECASE,
)


def allowed_alias_kind(kind: str) -> bool:
    kind = kind.strip().casefold()
    return kind in ALLOWED_ALIAS_KINDS or bool(_LOCALIZED_KIND.fullmatch(kind))


def screen_provider_aliases(
    aliases: tuple[str, ...], kinds: tuple[str, ...], foreign: frozenset[str]
) -> tuple[tuple[str, ...], tuple[tuple[str, str], ...]]:
    """Return (kept, (discarded alias, reason)) in input order.

    ``kinds`` follows ``aliases`` (empty: no kind known). ``foreign`` holds the
    normalized names and aliases of the OTHER games of the same provider answer.
    Reasons: file_name, other_game, no_kind (no comment), name_kind (a codename, a
    working title or any other kind).
    """
    normalize = PlatformLexicalMatcher.normalize_text
    kept: list[str] = []
    discarded: list[tuple[str, str]] = []
    for index, alias in enumerate(aliases):
        kind = kinds[index] if index < len(kinds) else ""
        if _FILE_NAME.search(alias.strip()):
            reason: str | None = "file_name"
        elif has_name(foreign, normalize(alias)):
            reason = "other_game"
        elif not kind.strip():
            reason = "no_kind"
        elif not allowed_alias_kind(kind):
            reason = "name_kind"
        else:
            reason = None
        if reason is None:
            kept.append(alias)
        else:
            discarded.append((alias, reason))
    return tuple(kept), tuple(discarded)


def foreign_names(selected: GameMetadata, candidates: tuple[GameMetadata, ...]) -> frozenset[str]:
    """Normalized names and aliases of the other games of one answer.

    The selected game's own family stays out: the rows derived from it (its editions,
    DLC, ports) and the row it derives from.
    """
    normalize = PlatformLexicalMatcher.normalize_text
    family = {selected.external_id, selected.parent_external_id} - {""}
    return frozenset(
        normalize(name)
        for candidate in candidates
        if candidate.external_id not in family and candidate.parent_external_id not in family
        for name in (candidate.name, *candidate.aliases)
    )


# --- 3B-7: the alias text decides ------------------------------------------------------
# IGDB's alias kind is not reliable (3B-6 stored "Call of Duty: Warzone" as an alternative
# title of Modern Warfare): an alias is kept only when every word of it comes from the
# game's own name. Translated titles are the exception: buyers write them that way.

_EMPTY_WORDS: Final = frozenset(
    {"the", "of", "and", "a", "an", "de", "del", "la", "el", "los", "las", "y", "e", "en"}
    | {"in", "on", "to", "s"}
)
_TRANSLATION_KIND: Final = re.compile(
    r"(spanish|english) title( - (translated|translation|localized))?"
)


def _numeral(word: str) -> int | None:
    """3B-9: the domain's numeral reading (arabic, roman i-xx, english/spanish words)."""
    return numeral_value(word)


def _initials(head: str, words: tuple[str, ...], index: int) -> bool:
    """``head`` spells the initials of the words from ``index`` on; empty words may be skipped."""
    if not head:
        return True
    if index >= len(words):
        return False
    word = words[index]
    if word[0] == head[0] and _initials(head[1:], words, index + 1):
        return True
    return word in _EMPTY_WORDS and _initials(head, words, index + 1)


def _acronym(token: str, names: tuple[tuple[str, ...], ...], numbers: tuple[str, ...]) -> bool:
    """d) initials of a run of name words, optionally followed by a numeral of the name."""
    splits = [(token, "")] + [(token[:cut], token[cut:]) for cut in range(2, len(token))]
    for head, tail in splits:
        if tail and not any(numerals_equivalent(tail, number) for number in numbers):
            continue
        if len(head) >= 2 and any(
            _initials(head, words, start)
            for words in names
            for start in range(len(words))
            if words[start][0] == head[0]
        ):
            return True
    return False


def _joined(token: str, names: tuple[tuple[str, ...], ...]) -> bool:
    """e) a run of two or more name words written together ("watchdogs")."""
    return any(
        "".join(words[start:end]) == token
        for words in names
        for start in range(len(words))
        for end in range(start + 2, len(words) + 1)
    )


def introduces_new_words(alias: str, names: tuple[str, ...]) -> bool:
    """True when ``alias`` has a word none of ``names`` justifies, or no distinctive word.

    Each word must be a name word, an empty word, a numeral equal to one of the name, the
    acronym of a run of name words or name words written together; several alias words
    written apart may also form one name word ("snipper clips"). Empty words and numerals
    are allowed but say nothing alone.
    """
    normalize = PlatformLexicalMatcher.normalize_text
    name_words = tuple(tuple(normalize(name).split()) for name in names)
    vocabulary = {word for words in name_words for word in words}
    numbers = tuple(word for word in vocabulary if _numeral(word) is not None)
    tokens = normalize(alias).split()

    def single(token: str) -> tuple[bool, bool]:
        """(allowed, distinctive) for one alias word."""
        if token in vocabulary:
            plain = token not in _EMPTY_WORDS and _numeral(token) is None
            return True, plain
        if token in _EMPTY_WORDS:
            return True, False
        if _numeral(token) is not None:
            return any(numerals_equivalent(token, number) for number in numbers), False
        if _acronym(token, name_words, numbers) or _joined(token, name_words):
            return True, True
        return False, False

    # reach[k]: the alias words before k are covered; the value says if one was distinctive.
    reach: dict[int, bool] = {0: False}
    for start in range(len(tokens)):
        if start not in reach:
            continue
        allowed, distinctive = single(tokens[start])
        if allowed:
            reach[start + 1] = reach.get(start + 1, False) or reach[start] or distinctive
        for end in range(start + 2, len(tokens) + 1):
            if "".join(tokens[start:end]) in vocabulary:
                reach[end] = True
    return not reach.get(len(tokens), False)


def translated_title(kind: str) -> bool:
    return bool(_TRANSLATION_KIND.fullmatch(kind.strip().casefold()))


def screen_new_words(
    aliases: tuple[str, ...], kinds: tuple[str, ...], names: tuple[str, ...]
) -> tuple[tuple[str, ...], tuple[tuple[str, str], ...]]:
    """Return (kept, (discarded alias, "new_words")); translated titles are exempt."""
    kept: list[str] = []
    discarded: list[tuple[str, str]] = []
    for index, alias in enumerate(aliases):
        kind = kinds[index] if index < len(kinds) else ""
        if translated_title(kind) or not introduces_new_words(alias, names):
            kept.append(alias)
        else:
            discarded.append((alias, "new_words"))
    return tuple(kept), tuple(discarded)


# --- 3B-8: aliases that point at the series --------------------------------------------
# An alias may keep only some words of the name. It never drops a numeral ("Metal Gear
# Solid" for "Metal Gear Solid V": drops_numeral), and when it drops the subtitle it is
# kept only if no OTHER game of the answer or the registry starts with it
# ("Metal Gear Solid V" for The Phantom Pain while Ground Zeroes exists: series_prefix).

_SUBTITLE: Final = re.compile(r":| - ")


def _initial_indices(head: str, words: tuple[str, ...], index: int) -> tuple[int, ...] | None:
    """The indices of the words whose initials spell ``head`` (empty words may be skipped)."""
    if not head:
        return ()
    if index >= len(words):
        return None
    word = words[index]
    if word[0] == head[0]:
        rest = _initial_indices(head[1:], words, index + 1)
        if rest is not None:
            return (index, *rest)
    return _initial_indices(head, words, index + 1) if word in _EMPTY_WORDS else None


def _covered(tokens: list[str], words: tuple[str, ...]) -> set[int]:
    """Indices of the name words the alias words stand for (every reading, united)."""
    covered: set[int] = set()

    def equivalent(numeral: str) -> set[int]:
        # 3B-9: the domain's equivalence ("v" = "5" = "five", "17" = "2017").
        return {index for index, word in enumerate(words) if numerals_equivalent(numeral, word)}

    for token in tokens:
        covered |= {index for index, word in enumerate(words) if word == token}
        covered |= equivalent(token)
        for start in range(len(words)):
            for end in range(start + 2, len(words) + 1):
                if "".join(words[start:end]) == token:
                    covered |= set(range(start, end))
        splits = [(token, "")] + [(token[:cut], token[cut:]) for cut in range(2, len(token))]
        for head, tail in splits:
            if (tail and _numeral(tail) is None) or len(head) < 2:
                continue
            for start in range(len(words)):
                indices = _initial_indices(head, words, start)
                if indices:
                    covered |= set(indices)
                    if tail:
                        covered |= equivalent(tail)
    for start in range(len(tokens)):
        for end in range(start + 2, len(tokens) + 1):
            joined = "".join(tokens[start:end])
            covered |= {index for index, word in enumerate(words) if word == joined}
    return covered


def drops_numeral(alias: str, names: tuple[str, ...]) -> bool:
    """True when a numeral of any of the names has no equivalent in the alias."""
    normalize = PlatformLexicalMatcher.normalize_text
    tokens = normalize(alias).split()
    for name in names:
        words = tuple(normalize(name).split())
        covered = _covered(tokens, words)
        for index, word in enumerate(words):
            if _numeral(word) is not None and index not in covered:
                return True
    return False


def series_prefixes(alias: str, names: tuple[str, ...], translated: bool) -> frozenset[str]:
    """What an alias that drops a subtitle of the names would also name; empty otherwise.

    The alias itself (normalized) and, unless it is a translated title, what its words
    stand for in the name ("mgsv" -> "metal gear solid v").
    """
    normalize = PlatformLexicalMatcher.normalize_text
    tokens = normalize(alias).split()
    prefixes: set[str] = set()
    for name in names:
        parts = _SUBTITLE.split(name, maxsplit=1)
        if len(parts) < 2:
            continue
        words = tuple(normalize(name).split())
        head = len(normalize(parts[0]).split())
        covered = _covered(tokens, words)
        keeps_subtitle = any(
            index >= head and words[index] not in _EMPTY_WORDS for index in covered
        )
        # It must name the head with a real word; a shared numeral alone names nothing.
        names_head = any(
            index < head and words[index] not in _EMPTY_WORDS and _numeral(words[index]) is None
            for index in covered
        )
        if keeps_subtitle or not names_head:
            continue
        prefixes.add(normalize(alias))
        if not translated:
            prefixes.add(" ".join(words[index] for index in sorted(covered) if index < head))
    return frozenset(prefixes - {""})


def _starts_another(prefixes: frozenset[str], others: frozenset[str]) -> bool:
    return any(
        other == prefix or other.startswith(f"{prefix} ") for prefix in prefixes for other in others
    )


def screen_learned_aliases(
    selected: GameMetadata,
    candidates: tuple[GameMetadata, ...],
    names: tuple[str, ...],
    registry_names: frozenset[str] = frozenset(),
) -> tuple[tuple[str, ...], tuple[tuple[str, str], ...]]:
    """Every provider-level screen, in order: kind, file name, other game, new words,
    then the series rules (drops_numeral, series_prefix).

    ``names`` are the registry names of the identity (its canonical name); the
    provider's own name is always added. ``registry_names`` are the normalized names
    and aliases of the OTHER games of the registry.
    """
    foreign = foreign_names(selected, candidates)
    screened, refused = screen_provider_aliases(selected.aliases, selected.alias_kinds, foreign)
    kinds = dict(zip(selected.aliases, selected.alias_kinds, strict=False))
    all_names = (selected.name, *names)
    kept, discarded = screen_new_words(
        screened, tuple(kinds.get(alias, "") for alias in screened), all_names
    )
    others = foreign | registry_names
    final: list[str] = []
    series: list[tuple[str, str]] = []
    for alias in kept:
        if drops_numeral(alias, all_names):
            series.append((alias, "drops_numeral"))
        elif _starts_another(
            series_prefixes(alias, all_names, translated_title(kinds.get(alias, ""))), others
        ):
            series.append((alias, "series_prefix"))
        else:
            final.append(alias)
    return tuple(final), (*refused, *discarded, *series)
