"""3B-1: extract_title_candidates reads the unrecognized titles of a lot's item list.

Pure and deterministic: it reuses the fragments of assess_sale_terms (no second
parser) and returns the list elements that are not a detected game, a header,
sale or logistics wording, state, risk or context. Every probe is SYNTHETIC; the
counter-examples are categories that must never come out as a title.
"""

from dataclasses import FrozenInstanceError
from decimal import Decimal
from pathlib import Path

import pytest

from domain.entities import sale_text_lexicon as lexicon
from domain.entities.candidate_listing import CandidateListing
from domain.entities.detected_game import DetectedGame, DetectionMethod, Platform
from domain.entities.title_candidates import TitleCandidate, extract_title_candidates

pytestmark = pytest.mark.unit


def _listing(description: str, title: str = "Lote de juegos") -> CandidateListing:
    return CandidateListing("t", title, description, Decimal("40"), "EUR", "")


def _game(name: str, matched: str, platform: Platform = Platform.PS4) -> DetectedGame:
    return DetectedGame(name, matched, platform, 1.0, DetectionMethod.EXACT_MATCH)


GTA = _game("Grand Theft Auto V", "GTA V")


def _titles(
    description: str, games: tuple[DetectedGame, ...] = (GTA,), **kwargs: object
) -> list[str]:
    return [
        candidate.title
        for candidate in extract_title_candidates(_listing(description), games, **kwargs)  # type: ignore[arg-type]
    ]


def test_unknown_list_lines_become_normalized_candidates() -> None:
    description = "- GTA V\n- Horizon Zero Dawn\n• Días de Gloria (PS4)\n2. The Order 1886 15€"
    assert _titles(description) == ["horizon zero dawn", "dias de gloria", "the order 1886"]


def test_candidate_keeps_platform_and_source_fragment() -> None:
    candidates = extract_title_candidates(_listing("- GTA V\n- Horizon Zero Dawn"), (GTA,))
    assert candidates == (TitleCandidate("horizon zero dawn", Platform.PS4, "- Horizon Zero Dawn"),)
    with pytest.raises(FrozenInstanceError):
        candidates[0].title = "x"  # type: ignore[misc]


def test_list_elements_split_on_comma_and_plus_only() -> None:
    # "&", "y" and "and" belong to titles; ";" already ends the clause.
    description = "- GTA V\n- Ratchet & Clank, Jak y Daxter + Sly 2; - Kirby"
    assert _titles(description) == ["ratchet clank", "jak y daxter", "sly 2", "kirby"]


@pytest.mark.parametrize(
    ("line", "title"),
    [
        ("- Horizon Zero Dawn para PS4", "horizon zero dawn"),
        ("- Horizon Zero Dawn PlayStation 4", "horizon zero dawn"),
        ("- Horizon Zero Dawn Nintendo Switch", "horizon zero dawn"),
        ("- Horizon Zero Dawn - 20 euros", "horizon zero dawn"),
        ("- Horizon Zero Dawn 20e", "horizon zero dawn"),
        ("- Videojuego Horizon Zero Dawn", "horizon zero dawn"),
        ("- Horizon Zero Dawn en buen estado", "horizon zero dawn"),
        ("- Horizon Zero Dawn completo con manual", "horizon zero dawn"),
        ("- Super Smash Bros. Ultimate", "super smash bros ultimate"),
        ("- Gear.Club Unlimited 2", "gear club unlimited 2"),
        ("* HORIZON ZERO DAWN", "horizon zero dawn"),
    ],
)
def test_title_noise_is_removed(line: str, title: str) -> None:
    assert _titles(f"- GTA V\n{line}") == [title]


@pytest.mark.parametrize(
    "line",
    [
        "- Lote de 5 juegos",  # header
        "- 3 juegos de PS4",  # header with a count
        "- Precio fijo",  # sale
        "- Hago descuentos por compras en lote",  # sale
        "- Revisa mi perfil",  # sale
        "- Vendido",  # sale state
        "- Envío por Correos",  # logistics
        "- Solo envíos por Inpost",  # logistics
        "- En perfecto estado",  # state
        "- Usadas pero en buen estado",  # state
        "- Discos con señales de uso",  # wear
        "- Cajas en mal estado",  # wear
        "- Carátula falsa",  # wear
        "- PAL España",  # region
        "- Clasificación PEGI 16",  # rating
        "- Edición completa en español",  # edition and language
        "- Juegos completamente en español",  # language
        "- Mario Kart rayado",  # risk
        "- Busco Zelda",  # context
        "- Mandos de PS4",  # accessory
        "- Incluye 2 volantes para los mandos Joy-Con",  # accessory
        "- Muñeca en su caja original",  # other product
        "- Cuando trata de instalar me da un fallo",  # working state
        "- 45€",  # price only
        "- 2/3",  # numbers only
        "- PS4",  # platform only
        "- GTA V Edición Premium",  # a detected game with extra words
        "- Village no incluido",  # excluded item
        "- Perfecto regalo para Navidad",  # sale
    ],
)
def test_non_titles_never_become_candidates(line: str) -> None:
    assert _titles(f"- GTA V\n{line}") == []


def test_only_list_elements_are_read() -> None:
    # A sentence without a list marker is not a list element.
    assert _titles("GTA V y Horizon Zero Dawn, los dos juntos") == []


def test_duplicates_are_returned_once_in_text_order() -> None:
    assert _titles("- GTA V\n- Kirby\n- Zelda\n- KIRBY") == ["kirby", "zelda"]


def test_platform_comes_from_the_argument_or_the_single_platform_of_the_games() -> None:
    listing = _listing("- Kirby")
    switch = _game("Mario Kart 8 Deluxe", "Mario Kart 8", Platform.SWITCH)
    assert extract_title_candidates(listing, (GTA,))[0].platform is Platform.PS4
    assert extract_title_candidates(listing, (GTA, switch))[0].platform is None
    assert extract_title_candidates(listing, ())[0].platform is None
    explicit = extract_title_candidates(listing, (GTA, switch), platform=Platform.PS5)
    assert explicit[0].platform is Platform.PS5


def test_empty_listing_has_no_candidates() -> None:
    assert extract_title_candidates(_listing("", title="Lote"), ()) == ()
    assert extract_title_candidates(_listing("-\n- \n•"), ()) == ()


def test_extraction_is_deterministic_and_does_not_change_its_inputs() -> None:
    listing = _listing("- GTA V\n- Kirby, Zelda\n- Precio fijo")
    games = (GTA,)
    first = extract_title_candidates(listing, games)
    assert extract_title_candidates(listing, games) == first
    assert listing.description == "- GTA V\n- Kirby, Zelda\n- Precio fijo"
    assert games == (GTA,)


def test_title_stop_words_are_documented_lexicon_categories() -> None:
    categories = lexicon.TITLE_CANDIDATE_CATEGORIES
    assert set(categories) == {
        "venta",
        "logística",
        "desgaste",
        "unidades",
        "región y clasificación",
        "accesorios y otros productos",
        "funcionamiento",
    }
    assert (
        frozenset(word for words in categories.values() for word in words)
        == lexicon.TITLE_STOP_WORDS
    )


def test_every_title_stop_word_is_documented_in_its_category() -> None:
    readme = Path(__file__).parents[2] / "docs" / "lexicon" / "README.md"
    section = readme.read_text(encoding="utf-8").split("## Candidatos a título (3B-1)", 1)[1]
    section = section.split("\n## ", 1)[0]
    for category, words in lexicon.TITLE_CANDIDATE_CATEGORIES.items():
        line = section.split(f"- `{category}`:", 1)[1].split("\n- ", 1)[0]
        for word in words:
            assert f"`{word}`" in line, (category, word)
