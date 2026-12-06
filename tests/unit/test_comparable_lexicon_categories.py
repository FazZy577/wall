"""3A-2: the comparable filter reads neutral state, the game's own packaging and risk.

Every probe is a SYNTHETIC phrase of its category (not copied from the real
fixtures), with case, accent and basic English variants. The counter-examples
keep rejecting: real accessories, products in the title and unknown identity.
"""

from decimal import Decimal
from pathlib import Path

import pytest

from domain.entities import sale_text_lexicon as lexicon
from domain.interfaces.comparable_filter import ComparableFilterInput
from domain.interfaces.game_detector import ListingText
from infrastructure.catalogs.packaged_game_catalog import PackagedGameCatalog
from infrastructure.detectors.fuzzy_game_detector import FuzzyGameDetector
from infrastructure.filters.rule_based_comparable_filter import RuleBasedComparableFilter

pytestmark = pytest.mark.unit

TITLE = "Super Mario Odyssey Nintendo Switch"
BASE = "Videojuego Super Mario Odyssey para Nintendo Switch."
README = Path(__file__).parents[2] / "docs" / "lexicon" / "README.md"
CATALOG = PackagedGameCatalog()
DETECTOR = FuzzyGameDetector(CATALOG)
TARGET = next(
    game
    for game in DETECTOR.detect_games(ListingText(TITLE, ""))
    if game.canonical_name == "Super Mario Odyssey"
)


def accepted(description: str, title: str = TITLE) -> bool:
    return RuleBasedComparableFilter(DETECTOR, CATALOG).is_valid_comparable(
        TARGET, ComparableFilterInput(title, description, Decimal("25"), None, "EUR")
    )


def test_the_synthetic_base_is_a_comparable():
    assert accepted(BASE)


# --- a) neutral state in the identity residue -----------------------------------


@pytest.mark.parametrize(
    "clause",
    [
        "Super Mario Odyssey para Switch, funciona perfectamente, idiomas en las fotos",
        "SUPER MARIO ODYSSEY NINTENDO SWITCH: FUNCIONA CORRECTAMENTE, TEXTOS EN CASTELLANO",
        "Super Mario Odyssey Switch, probado, multi idioma, ver fotos",
        "Super Mario Odyssey Switch works perfectly, languages: english, spanish",
    ],
)
def test_neutral_state_after_the_name_is_not_identity(clause):
    assert accepted(f"{BASE}\n{clause}")


@pytest.mark.parametrize("suffix", ["Sellado", "- Español", "(precintado)", "Castellano"])
def test_neutral_state_in_the_title_is_not_identity(suffix):
    assert accepted(BASE, title=f"{TITLE} {suffix}")


@pytest.mark.parametrize(
    ("description", "title"),
    [
        # Unknown words after the name are still identity evidence.
        (f"{BASE}\nSuper Mario Odyssey para Switch, version japonesa", TITLE),
        (f"{BASE}\nSuper Mario Odyssey para Switch funciona salvo el modo online", TITLE),
        # In the title, the box or the cartridge alone may be the whole sale.
        (BASE, f"{TITLE} Caja"),
        (BASE, f"{TITLE} Cartucho"),
        (BASE, f"{TITLE} 2"),
    ],
)
def test_other_words_after_the_name_still_reject(description, title):
    assert not accepted(description, title=title)


# --- b) the game's own packaging is not another product ---------------------------


@pytest.mark.parametrize(
    "clause",
    [
        "Formato físico con funda original",
        "FUNDA ORIGINAL CON ILUSTRACION",
        "Viene en su funda",
        "Se entrega con su estuche",
        "El plástico es un protector para el polvo",
        "Lleva protector antipolvo",
        "- Incluye la caja original y el cartucho del juego",
        "Incluye la caja original con su carátula",
    ],
)
def test_own_packaging_in_the_description_is_accepted(clause):
    assert accepted(f"{BASE}\n{clause}")


@pytest.mark.parametrize(
    ("description", "title"),
    [
        # Real accessories keep rejecting.
        (f"{BASE}\nRegalo funda para Switch", TITLE),
        (f"{BASE}\nIncluye funda de regalo", TITLE),
        (f"{BASE}\nCon protector de pantalla", TITLE),
        (f"{BASE}\nFunda original de Nintendo", TITLE),
        (f"{BASE}\nFunda original para la consola", TITLE),
        (f"{BASE}\nIncluye funda original Nintendo Switch", TITLE),
        (f"{BASE}\nCon su funda oficial de consola", TITLE),
        (f"{BASE}\nFunda original Nintendo", TITLE),
        (f"{BASE}\nFUNDA ORIGINAL SWITCH OLED", TITLE),
        (f"{BASE}\nIncluye un mando", TITLE),
        (f"{BASE}\nIncluye el pase de expansion", TITLE),
        # The same words in the title are another product.
        (BASE, f"{TITLE} + funda original"),
        (BASE, f"{TITLE} con protector"),
    ],
)
def test_real_accessories_still_reject(description, title):
    assert not accepted(description, title=title)


# --- c) a copy without its box or with only the media is not a comparable ----------


@pytest.mark.parametrize(
    "clause",
    [
        "Formato físico: solo cartucho",
        "SOLO DISCO",
        "No incluye caja",
        "No incluye la carátula",
        "No viene con caja",
        "Sin caja",
        "sin caratula",
        "Cartridge only",
        "No box",
    ],
)
def test_risk_rejects_the_comparable(clause):
    assert not accepted(f"{BASE}\n{clause}")


@pytest.mark.parametrize(
    "clause",
    # Context about another product ("cambio por", "también vendo") is not this copy.
    ["Sin abrir", "Precintado, sin estrenar", "No incluye DLC", "Cambio por Zelda solo cartucho"],
)
def test_neutral_sin_and_context_do_not_reject(clause):
    assert accepted(f"{BASE}\n{clause}")


# --- documentation -------------------------------------------------------------


def test_every_comparable_lexicon_entry_has_a_documented_category():
    text = README.read_text(encoding="utf-8")
    assert set(lexicon.COMPARABLE_LEXICON_CATEGORIES) == {"a", "b", "c"}
    for category, entries in lexicon.COMPARABLE_LEXICON_CATEGORIES.items():
        section = text.split(f"## Comparables {category})", 1)[1].split("\n## ", 1)[0]
        for entry in entries:
            assert f"`{entry}`" in section, (category, entry)
