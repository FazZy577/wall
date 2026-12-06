"""3A-1: template headers, logistics, neutral state and format no longer read as content.

Every probe is a SYNTHETIC phrase of its category (not copied from the real
fixtures), with case, accent and basic English variants. The counter-examples
must keep blocking: the lexicon never hides a product, a risk or a sentence.
"""

from decimal import Decimal
from pathlib import Path

import pytest

from domain.entities import sale_text_lexicon as lexicon
from domain.entities.candidate_classification import CandidateDisposition
from domain.entities.candidate_listing import CandidateListing
from domain.entities.sale_terms import SaleFragmentKind, assess_sale_terms
from domain.interfaces.game_detector import ListingText
from infrastructure.catalogs.packaged_game_catalog import PackagedGameCatalog
from infrastructure.classifiers.rule_based_candidate_eligibility_policy import (
    RuleBasedCandidateEligibilityPolicy,
)
from infrastructure.detectors.fuzzy_game_detector import FuzzyGameDetector

pytestmark = pytest.mark.unit

K = SaleFragmentKind
TWO_KNOWN = "GTA V\nRDR2"
README = Path(__file__).parents[2] / "docs" / "lexicon" / "README.md"


@pytest.fixture(scope="module")
def detector() -> FuzzyGameDetector:
    return FuzzyGameDetector(PackagedGameCatalog())


def _fragments(detector, title: str, description: str):
    listing = CandidateListing("lot", title, description, Decimal("30"), "EUR", "")
    games = tuple(detector.detect_games(ListingText(title, description)))
    return assess_sale_terms(listing, games).fragments


def kind_of(detector, probe: str, *, known: str = TWO_KNOWN, title: str = "Lote PS4"):
    fragments = _fragments(detector, title, f"{known}\n{probe}")
    matches = [fragment for fragment in fragments if fragment.text == probe]
    assert len(matches) == 1, [(f.text, f.kind) for f in fragments]
    return matches[0].kind


def _ids(value):
    return value if isinstance(value, str) else value.value


# --- a) template headers ------------------------------------------------------


@pytest.mark.parametrize(
    ("probe", "expected"),
    [
        # With a count equal to the detected games: a count claim.
        ("Lote de 2 juegos para PS4", K.COUNT_CLAIM),
        ("COLECCION DE DOS VIDEOJUEGOS PARA LA CONSOLA PLAYSTATION 4", K.COUNT_CLAIM),
        ("Conjunto de dos títulos variados para PlayStation 4", K.COUNT_CLAIM),
        ("Pack de 2 juegos originales PS4", K.COUNT_CLAIM),
        ("Colección de dos juegos físicos para las consolas PS4", K.COUNT_CLAIM),
        ("Bundle of 2 games for PS4", K.COUNT_CLAIM),
        # Without a count: noise.
        ("Lote de juegos para PS4", K.NOISE),
        ("coleccion de videojuegos variados para la consola ps4", K.NOISE),
        ("Conjunto de títulos físicos", K.NOISE),
        # The count is still checked against the detected games, as before.
        ("Lote de 5 juegos para PS4", K.UNKNOWN_EXTRA),
        ("Colección de doce videojuegos para PS4", K.UNKNOWN_EXTRA),
    ],
    ids=_ids,
)
def test_template_headers(detector, probe, expected):
    assert kind_of(detector, probe) is expected


def test_the_title_repeated_as_a_header_counts_as_a_claim(detector):
    fragments = _fragments(detector, "Lote de 2 juegos para PS4", TWO_KNOWN)
    assert fragments[0].kind is K.COUNT_CLAIM
    assert not any(fragment.blocking for fragment in fragments)


@pytest.mark.parametrize(
    "probe",
    [
        "Lote de juegos: FIFA 19",  # an unknown game inside a "header"
        "Lote de juegos y mando",  # a header with another product
        "Lote de 2 juegos y consola",
        "Colección de juegos con funda",
        # The console is only a destination after the games, never the lot itself.
        "Lote de consola y juegos",
        "Pack de la consola con juegos",
        "Bundle of console and games",
    ],
)
def test_headers_never_hide_other_content(detector, probe):
    assert kind_of(detector, probe) is K.UNKNOWN_EXTRA


# --- b) logistics and commerce --------------------------------------------------


@pytest.mark.parametrize(
    "probe",
    [
        "Envío rápido",
        "ENVIOS RAPIDOS",
        "Precio fijo",
        "Precio no negociable",
        "Los precios no son negociables",
        "Acepto ofertas",
        "No acepto ofertas",
        "No hago cambios",
        "No cambio",
        "Solo recogida",
        "Solo envío",
        "Envío por Wallapop o en mano",
        "Envíos por InPost o Correos",
        "📦 Envío rápido 🚚",
        "📍 Recogida en mano",
        "Descuento por lote",
        "Fast shipping",
        "Fixed price",
        "No trades",
    ],
)
def test_logistics_and_commerce_are_noise(detector, probe):
    assert kind_of(detector, probe) is K.NOISE


@pytest.mark.parametrize(
    ("probe", "expected"),
    [
        # 1B-2: a delivery word cannot hide a product written after it.
        ("Entrega en mano FIFA 19", K.UNKNOWN_EXTRA),
        ("Precio fijo FIFA 19", K.UNKNOWN_EXTRA),
        ("Envío rápido y mando", K.UNKNOWN_EXTRA),
        ("Solo recogida, regalo un mando", K.UNKNOWN_EXTRA),
    ],
    ids=_ids,
)
def test_logistics_never_hides_a_product(detector, probe, expected):
    assert kind_of(detector, probe) is expected


# --- c) neutral or positive state -----------------------------------------------


@pytest.mark.parametrize(
    "probe",
    [
        "Funciona perfectamente",
        "Funcionan correctamente",
        "Todos probados y funcionando",
        "Idiomas disponibles: español, inglés, francés",
        "Textos en castellano",
        "Multi idioma",
        "Disco, caja y portada como nuevos",
        "Con su caja y manual",
        "Incluye el mapa del juego",
        "Incluye folleto y manual",
        "Works perfectly",
        "Languages: Spanish, English",
        # 3A-2: the game's own cartridge, a sealed copy and the listing's photos.
        "Cartucho y caja en buen estado",
        "SELLADOS",
        "Idiomas en la última foto",
        "Ver fotos",
    ],
)
def test_neutral_state_is_noise(detector, probe):
    assert kind_of(detector, probe) is K.NOISE


@pytest.mark.parametrize(
    ("probe", "expected"),
    [
        # The risk lexicon is untouched.
        ("No funciona", K.CONDITION_RISK),
        ("Sin caja", K.CONDITION_RISK),
        ("Solo cartucho", K.CONDITION_RISK),
        ("Disco rayado", K.CONDITION_RISK),
        ("Falta el manual", K.CONDITION_RISK),
        ("Funciona perfectamente pero no lee el disco", K.CONDITION_RISK),
        # Negative state in disguise, or paperwork that is not the game's.
        ("Funciona perfectamente salvo el GTA", K.UNKNOWN_EXTRA),
        ("Carátula falsa", K.UNKNOWN_EXTRA),
        ("Lote de seis carátulas", K.UNKNOWN_EXTRA),
        ("Lote de tres cartuchos", K.UNKNOWN_EXTRA),
        ("Ver fotos del mando", K.UNKNOWN_EXTRA),
    ],
    ids=_ids,
)
def test_state_never_hides_a_risk(detector, probe, expected):
    assert kind_of(detector, probe) is expected


# --- d) format ---------------------------------------------------------------------


def test_an_initial_with_a_dot_does_not_split_a_title(detector):
    probe = "Crash Bandicoot N. Sane Trilogy"
    fragments = _fragments(detector, "Lote PS4", f"{TWO_KNOWN}\n{probe}")
    assert [fragment.text for fragment in fragments][-1] == probe


def test_a_dot_after_a_roman_numeral_still_separates_sentences(detector):
    fragments = _fragments(detector, "Lote PS4", "RDR2\nIncluye GTA V. Envío rápido.")
    assert [(f.text, f.kind) for f in fragments][-2:] == [
        ("Incluye GTA V", K.KNOWN_ITEM),
        ("Envío rápido", K.NOISE),
    ]
    fragments = _fragments(detector, "Lote PS4", "RDR2\nIncluye GTA V. Mando.")
    assert [(f.text, f.kind) for f in fragments][-1] == ("Mando", K.UNKNOWN_EXTRA)


@pytest.mark.parametrize(
    ("probe", "expected"),
    [
        ("(PS4)", K.NOISE),
        ("(PlayStation 4)", K.NOISE),
        ("RDR2 (Play Station 4)", K.KNOWN_ITEM),
    ],
    ids=_ids,
)
def test_platform_only_parentheses(detector, probe, expected):
    known = "GTA V" if probe.startswith("RDR2") else TWO_KNOWN
    assert kind_of(detector, probe, known=known) is expected


def test_a_price_per_game_in_parentheses_keeps_the_lot_ambiguous(detector):
    title, description = "Lote PS4", "GTA V (5€)\nRDR2 (5€)"
    listing = CandidateListing("lot", title, description, Decimal("30"), "EUR", "")
    games = tuple(detector.detect_games(ListingText(title, description)))
    classification = RuleBasedCandidateEligibilityPolicy().classify(listing, games)
    assert classification.disposition is CandidateDisposition.AMBIGUOUS


# --- whole lot and lexicon documentation -------------------------------------------


def test_a_template_lot_is_no_longer_ambiguous(detector):
    title = "Lote de 2 juegos para PS4"
    description = (
        "Colección de dos videojuegos para la consola PlayStation 4.\n"
        "- GTA V\n- RDR2\n\nFuncionan perfectamente, con su caja y manual.\n"
        "Idiomas: español, inglés.\n📦 Envío rápido. Precio fijo."
    )
    listing = CandidateListing("lot", title, description, Decimal("30"), "EUR", "")
    games = tuple(detector.detect_games(ListingText(title, description)))
    terms = assess_sale_terms(listing, games)
    assert [(f.text, f.kind) for f in terms.fragments if f.blocking] == []
    classification = RuleBasedCandidateEligibilityPolicy().classify(listing, games)
    assert classification.disposition is CandidateDisposition.ELIGIBLE_LOT


def test_every_new_lexicon_entry_has_a_documented_category():
    text = README.read_text(encoding="utf-8")
    assert set(lexicon.LOT_LEXICON_CATEGORIES) == {"a", "b", "c", "d"}
    for category, entries in lexicon.LOT_LEXICON_CATEGORIES.items():
        section = text.split(f"## {category})", 1)[1].split("\n## ", 1)[0]
        for entry in entries:
            assert f"`{entry}`" in section, (category, entry)
