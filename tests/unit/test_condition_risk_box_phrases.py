"""7-1: explicit "no box" phrases that CONDITION_RISK did not cover.

P-2 accepted two Pokemon Sword comparables the user would not use ("Cartucho sin
carcasa", "no tiene caja"). The comparable filter already rejects CONDITION_RISK
clauses and the undercut rule leaves them out of its anchor set, so they go in
the shared risk lexicon. "Cartucho" or "formato tarjeta" alone is NOT a risk:
Wallapop's listing card writes it for every Switch cartridge.
"""

import pytest

from domain.entities.sale_text_lexicon import CONDITION_RISK

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "text",
    [
        "cartucho sin carcasa",
        "sin estuche",
        "sin funda",
        "sin carcasas",
        "no tiene caja",
        "no tiene la caja",
        "no tengo su caja",
        "no lleva caja",
        "no trae caratula",
        "no tiene carcasa",
    ],
)
def test_new_no_box_phrases_are_a_condition_risk(text: str) -> None:
    assert CONDITION_RISK.search(text)


@pytest.mark.parametrize(
    "text",
    [
        "cartucho original",
        "formato tarjeta de juego",
        "formato fisico en tarjeta",
        "con su carcasa original",
        "incluye estuche",
        "con funda de regalo",
        "no tiene ni un rasguno",
        "no tiene cajas de envio",  # only caja/caratula/carcasa right after
    ],
)
def test_wording_that_is_not_a_missing_box_is_not_a_risk(text: str) -> None:
    assert not CONDITION_RISK.search(text)
