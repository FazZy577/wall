"""IGDB alias filter (3B-2 rule 6): which alternative names may become detection aliases.

Pure. Each discarded alias keeps its reason so the registry can record it for audit.
Comparisons use the registry's normalization and EQUALITY: an alias that only
contains a generic word ("Sea Quest Deluxe") is a name, the word alone is not.
"""

from typing import Final

from domain.entities import sale_text_lexicon as lexicon
from domain.entities.detected_game import Platform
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
    if normalized in occupied:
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
