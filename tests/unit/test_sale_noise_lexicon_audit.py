"""1B-2 audit: noise words decide money, so risky words must never be noise."""

from decimal import Decimal

import pytest

from domain.entities.candidate_listing import CandidateListing
from domain.entities.sale_terms import SaleFragmentKind, assess_sale_terms
from domain.entities.sale_text_lexicon import NOISE_WORDS
from domain.interfaces.game_detector import ListingText
from infrastructure.catalogs.packaged_game_catalog import PackagedGameCatalog
from infrastructure.detectors.fuzzy_game_detector import FuzzyGameDetector

pytestmark = pytest.mark.unit

K = SaleFragmentKind
REMOVED_WORDS = ("completa", "completas", "original", "originales", "sin", "o")


@pytest.fixture(scope="module")
def detector() -> FuzzyGameDetector:
    return FuzzyGameDetector(PackagedGameCatalog())


def kind_of(
    detector, probe: str, *, known: str = "RDR2", title: str = "Lote PS4"
) -> SaleFragmentKind:
    description = f"{known}\n{probe}" if known else probe
    listing = CandidateListing("lot", title, description, Decimal("30"), "EUR", "")
    games = tuple(detector.detect_games(ListingText(title, description)))
    terms = assess_sale_terms(listing, games)
    matches = [fragment for fragment in terms.fragments if fragment.text == probe]
    assert len(matches) == 1, [(f.text, f.kind) for f in terms.fragments]
    return matches[0].kind


@pytest.mark.parametrize("word", REMOVED_WORDS)
def test_risky_words_are_not_noise(word):
    assert word not in NOISE_WORDS


@pytest.mark.parametrize(
    ("probe", "expected"),
    [
        # Identity: these words can turn a game into another product.
        ("GTA V Completa", K.IDENTITY_CONFLICT),
        ("GTA V Edición Completa", K.IDENTITY_CONFLICT),
        ("GTA V y Red Dead Redemption 2 completas", K.IDENTITY_CONFLICT),
        ("GTA V Original", K.IDENTITY_CONFLICT),
        ("GTA V y Red Dead Redemption 2 originales", K.IDENTITY_CONFLICT),
        # Composition: "o" offers alternatives, not a bundle.
        ("GTA V o Red Dead Redemption 2", K.IDENTITY_CONFLICT),
        # Format: a missing box or manual is not a neutral remark.
        ("GTA V sin caja", K.CONDITION_RISK),
        ("Sin manual", K.CONDITION_RISK),
        ("Sin carátula", K.CONDITION_RISK),
        ("GTA V solo disco", K.CONDITION_RISK),
        ("disc only", K.CONDITION_RISK),
    ],
    ids=lambda value: value if isinstance(value, str) else value.value,
)
def test_risky_wording_is_no_longer_noise(detector, probe, expected):
    assert kind_of(detector, probe) is expected


@pytest.mark.parametrize(
    ("probe", "expected"),
    [
        # Positive "sin" phrases stay neutral.
        ("Sin estrenar", K.NOISE),
        ("GTA V sin abrir", K.KNOWN_ITEM),
        ("Sin rayas", K.NOISE),
        # Delivery wording, including alternatives, stays neutral.
        ("Envío o entrega en mano", K.NOISE),
        ("Entrega en mano en Madrid", K.NOISE),
        ("Envío a toda España", K.NOISE),
        # Delivery wording cannot hide a product named after it.
        ("Entrega en mano FIFA 19", K.UNKNOWN_EXTRA),
        ("Envío GTA V Premium", K.IDENTITY_CONFLICT),
        # Lot words stay neutral, but whatever they add is not.
        ("GTA V pack con mando", K.IDENTITY_CONFLICT),
        ("GTA V bundle con DLC", K.IDENTITY_CONFLICT),
        ("Todos completos con caja y manual", K.NOISE),
    ],
    ids=lambda value: value if isinstance(value, str) else value.value,
)
def test_kept_words_stay_neutral_without_hiding_products(detector, probe, expected):
    assert kind_of(detector, probe) is expected
