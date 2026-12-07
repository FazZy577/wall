"""3B-1: the clause splitter keeps the dot of a title abbreviation inside the title.

"Super Smash Bros. Ultimate" or "Brain Training del Dr. Kawashima" are one item,
not two. Every probe is a SYNTHETIC phrase; the counter-examples are sentence ends
that must keep splitting. Read through the item-list fragments of
assess_sale_terms, the only consumer of the splitter.
"""

from decimal import Decimal

import pytest

from domain.entities import sale_text_lexicon as lexicon
from domain.entities.candidate_listing import CandidateListing
from domain.entities.detected_game import DetectedGame, DetectionMethod, Platform
from domain.entities.sale_terms import SaleFragmentKind, assess_sale_terms

pytestmark = pytest.mark.unit


def _fragments(description: str) -> list[str]:
    listing = CandidateListing("t", "Lote de juegos", description, Decimal("30"), "EUR", "")
    return [fragment.text for fragment in assess_sale_terms(listing, ()).fragments][1:]


@pytest.mark.parametrize(
    "line",
    [
        "- Super Smash Bros. Ultimate",
        "- SUPER MARIO BROS. WONDER",
        "- Plants vs. Zombies Garden Warfare",
        "- Brain Training del Dr. Kawashima",
        "- Mr. Driller Drill Land",
        "- Mrs. Pac Party",
        "- Spy Kids Jr. Adventures",
        "- Jedi St. Andrews Cup",
        "- 30 in 1 Game Collection Vol. 2",
        "- Lt. Fury Squad",
        "- Gear.Club Unlimited 2",
        "- Crash Bandicoot N. Sane Trilogy",
    ],
)
def test_a_title_abbreviation_does_not_end_the_clause(line: str) -> None:
    assert _fragments(line) == [line]


@pytest.mark.parametrize(
    ("description", "expected"),
    [
        ("Incluye GTA V. Mando incluido.", ["Incluye GTA V", "Mando incluido"]),
        ("Precio fijo. Envío rápido.", ["Precio fijo", "Envío rápido"]),
        (
            "Vendo Mario Kart 8 Deluxe. Dr. Mario también",
            ["Vendo Mario Kart 8 Deluxe", "Dr. Mario también"],
        ),
        # An abbreviation only counts as a whole word: "test." ends a sentence.
        ("Probado en el test. Envío rápido.", ["Probado en el test", "Envío rápido"]),
        ("Juegos de los Bros. y amigos", ["Juegos de los Bros. y amigos"]),
        ("Todo nuevo.\nEnvío rápido", ["Todo nuevo", "Envío rápido"]),
        ("Mario Kart; Zelda", ["Mario Kart", "Zelda"]),
        # Dots without spaces between lower-case words are sentence ends.
        ("en español.estan probados.con manual", ["en español", "estan probados", "con manual"]),
        ("Precio 20.5 euros. Envío", ["Precio 20.5 euros", "Envío"]),
    ],
)
def test_sentence_ends_still_split(description: str, expected: list[str]) -> None:
    assert _fragments(description) == expected


def test_title_abbreviations_are_a_documented_lexicon_entry() -> None:
    assert {"bros", "dr", "mr", "mrs", "jr", "st", "vol", "vs", "lt"} <= (
        lexicon.TITLE_ABBREVIATIONS
    )
    assert "abreviatura de título" in lexicon.LOT_LEXICON_CATEGORIES["d"]
    assert "palabra.Palabra" in lexicon.LOT_LEXICON_CATEGORIES["d"]


@pytest.mark.parametrize(
    "description",
    [
        "Busco Super Mario Bros. Mando roto",
        "Busco Mario Bros.Mando roto",
        "También vendo Smash Bros. Cartucho roto",
        "No incluye el Vol. Disco rayado",
    ],
)
def test_context_never_absorbs_the_next_sentence(description: str) -> None:
    # Context is not content: a risk after it must stay its own clause.
    listing = CandidateListing("t", "Lote de juegos", description, Decimal("30"), "EUR", "")
    kinds = {fragment.kind for fragment in assess_sale_terms(listing, ()).fragments}
    assert SaleFragmentKind.CONDITION_RISK in kinds


@pytest.mark.parametrize(
    "description",
    [
        "Juego Super Mario Bros. Incluye funda rota",
        "Juego Super Mario Bros. Incluye cartucho rayado",
        "Juego Super Mario Bros.Contiene caja rota",
    ],
)
def test_a_sentence_with_its_own_reading_is_never_joined(description: str) -> None:
    # Outside a lot, "Incluye ..." and a risk are read as their own clause.
    wonder = DetectedGame(
        "Super Mario Bros. Wonder",
        "Super Mario Bros. Wonder",
        Platform.SWITCH,
        1.0,
        DetectionMethod.EXACT_MATCH,
    )
    listing = CandidateListing(
        "t", "Super Mario Bros. Wonder", description, Decimal("30"), "EUR", ""
    )
    kinds = {fragment.kind for fragment in assess_sale_terms(listing, (wonder,)).fragments}
    assert SaleFragmentKind.CONDITION_RISK in kinds
