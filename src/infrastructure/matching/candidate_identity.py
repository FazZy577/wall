"""Local completeness check for an individual candidate's product name."""

import re

from domain.entities import sale_text_lexicon as lexicon
from domain.entities.candidate_listing import CandidateListing
from domain.entities.detected_game import DetectedGame, DetectionMethod
from domain.interfaces.game_names import IGameNameSource
from infrastructure.matching.platform_lexical_matcher import PlatformLexicalMatcher

_CONTEXT = re.compile(
    r"\b(?:busco|buscando|cambio por|tambien vendo|no incluye|no viene con|compatible con)\b"
)
_SALE_TEXT = re.compile(
    r"\b(?:vendo|se vende|videojuego|juego|game|fisico|completo|precintado|nuevo|usado|"
    r"individual|original|impecable|en perfecto estado|(?:en )?buen estado|como nuevo|"
    r"con caja(?: y manual)?|envio incluido|edicion estandar|standard edition|"
    r"premium condition|deluxe estado|especial para regalo|ultima unidad|"
    r"sin contenido adicional|dlc (?:no incluido|disponible por separado))\b"
)
# 3A-2 a): neutral state (category c of docs/lexicon/README.md) is not identity.
# A description sentence after the name is read with the same neutral words as
# the lot reader (sale wording, grammar and c). The title only admits c), and
# not the game's paperwork or media: "X caja" or "X cartucho" may be the whole sale.
_DESCRIPTION_NEUTRAL = lexicon.NOISE_WORDS | lexicon.STATE_WORDS
_TITLE_NEUTRAL = lexicon.NEUTRAL_STATE_WORDS - lexicon.PACKAGING_WORDS
_MONEY = re.compile(r"(?<!\w)\d+(?:[.,]\d{1,2})?\s*(?:€|euros?\b|eur\b)", re.IGNORECASE)
_PRODUCT_ASSERTION = re.compile(r"^(?:vendo|se vende|el juego es)\s+")


def needs_identity_resolution(
    listing: CandidateListing,
    games: tuple[DetectedGame, ...],
    game_names: IGameNameSource,
) -> bool:
    """Flag unmatched title text without consulting an external provider.

    Names and aliases are matched whole before removing selling descriptions.
    Numerals and unknown subtitle words remain evidence of incomplete identity.
    Context in the description cannot replace the product named in the title.
    """
    if len(games) != 1:
        return False
    game = games[0]
    if game.detection_method is DetectionMethod.FUZZY_MATCH:
        return True
    matcher = PlatformLexicalMatcher()

    def without_platform(text: str) -> str:
        # Preserve currency evidence before normalization discards symbols.
        normalized = matcher.normalize_text(_MONEY.sub(" ", text))
        for mention in reversed(matcher.find_mentions(normalized)):
            prefix = re.sub(r"\bpara\s*$", "", normalized[:mention.start])
            normalized = prefix + " " + normalized[mention.end:]
        return " ".join(normalized.split())

    # Every name of THIS identity (canonical, matched text and registry aliases),
    # longest first so "grand theft auto v" goes before "gta v". Names of other
    # identities are never removed: they stay as leftover text.
    raw_names = (game.canonical_name, game.matched_text, *game_names.names_for(game))
    names = sorted({without_platform(name) for name in raw_names} - {""}, key=lambda name: (-len(name), name))
    patterns = [re.compile(rf"(?<!\w){re.escape(name)}(?!\w)") for name in names]
    # Only these two start a description product check, as before 3P-1.
    detected_names = {without_platform(game.canonical_name), without_platform(game.matched_text)} - {""}

    def partial(text: str, *, in_title: bool = False) -> bool | None:
        title = without_platform(text)
        if not any(pattern.search(title) for pattern in patterns):
            return None
        residual = title
        for pattern in patterns:
            residual = pattern.sub(" ", residual)
        residual = _CONTEXT.split(residual, maxsplit=1)[0]
        residual = lexicon.PHOTO_REFERENCE.sub(" ", _SALE_TEXT.sub(" ", residual))
        neutral = _TITLE_NEUTRAL if in_title else _DESCRIPTION_NEUTRAL
        return any(word not in neutral for word in residual.split())

    title_partial = partial(listing.title, in_title=True)
    if title_partial is None:
        description_partial = partial(listing.description)
        return description_partial is not False
    if title_partial:
        return True
    # A direct name or explicit product assertion can contradict the title.
    # Contextual references and nameless commercial descriptions are not names.
    for clause in re.split(r"[.!?;\n]+", listing.description):
        normalized = without_platform(clause)
        if _CONTEXT.match(normalized):
            continue
        assertion = _PRODUCT_ASSERTION.match(normalized)
        product = normalized[assertion.end():] if assertion else normalized
        named_product = any(re.match(rf"{re.escape(name)}(?!\w)", product) for name in detected_names)
        if not assertion and not named_product:
            continue
        product_partial = partial(product)
        if product_partial is True:
            return True
        if product_partial is None and assertion and _SALE_TEXT.sub(" ", product).strip():
            # No known name: remaining non-commercial text still asserts an
            # unconfirmed identity, rather than confirming the title by default.
            return True
    return False
