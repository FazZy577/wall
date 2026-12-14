"""3A-3a: list blocks without bullets, multi-title lines and copy counts.

The extractor still only proposes CANDIDATES: nothing here identifies a game or
changes a disposition. Blocking fragments (risk, exclusion, conflicts) are never
read, so a list line like "FIFA 21 no funciona" keeps blocking the lot. Every
probe is SYNTHETIC.
"""

from decimal import Decimal

import pytest

from domain.entities.candidate_listing import CandidateListing
from domain.entities.detected_game import DetectedGame, DetectionMethod, Platform
from domain.entities.sale_terms import SaleFragmentKind, assess_sale_terms
from domain.entities.title_candidates import TitleCandidate, extract_title_candidates

pytestmark = pytest.mark.unit

K = SaleFragmentKind


def _listing(description: str, title: str = "Lote de juegos PS4") -> CandidateListing:
    return CandidateListing("t", title, description, Decimal("40"), "EUR", "")


def _game(name: str, matched: str | None = None) -> DetectedGame:
    return DetectedGame(name, matched or name, Platform.PS4, 1.0, DetectionMethod.EXACT_MATCH)


GTA = _game("Grand Theft Auto V", "GTA V")
FIFA_20 = _game("FIFA 20")
FIFA_10 = _game("FIFA 10")


def _candidates(
    description: str, games: tuple[DetectedGame, ...] = (GTA,), title: str = "Lote de juegos PS4"
) -> tuple[TitleCandidate, ...]:
    return extract_title_candidates(_listing(description, title), games)


def _titles(description: str, games: tuple[DetectedGame, ...] = (GTA,), **kwargs: str) -> list[str]:
    return [candidate.title for candidate in _candidates(description, games, **kwargs)]


# --- a) block of unbulleted list lines -------------------------------------------------


def test_block_of_three_unbulleted_short_lines_gives_candidates() -> None:
    description = "Titulos:\nGTA V\nHuman Fall Flat\nDays Gone\nGod of War III"
    assert _titles(description) == ["human fall flat", "days gone", "god of war iii"]


def test_block_with_a_presentation_line_before_it() -> None:
    description = (
        "Liquidación de 12 videojuegos para Switch, todos en su caja original.\n"
        "\nWorld of Goo 2\nMoving Out 2\nOverpass\n"
        "\nConsultar precio de cada juego en anuncios independientes."
    )
    assert _titles(description) == ["world of goo 2", "moving out 2", "overpass"]


def test_lone_unbulleted_line_stays_as_today() -> None:
    assert _titles("GTA V\nHuman Fall Flat") == []
    assert _titles("Human Fall Flat") == []


def test_block_of_two_unbulleted_lines_is_not_a_block() -> None:
    assert _titles("Human Fall Flat\nDays Gone") == []


def test_empty_line_inside_the_block_breaks_it() -> None:
    assert _titles("Human Fall Flat\nDays Gone\n\nGod of War III\nOverpass") == []


def test_long_line_breaks_the_block() -> None:
    long_line = "Todos los juegos funcionan y se entregan con su caja original de siempre"
    assert _titles(f"Human Fall Flat\n{long_line}\nDays Gone\nOverpass") == []


def test_sentence_punctuation_breaks_the_block() -> None:
    assert _titles("Human Fall Flat\nDays Gone.\nOverpass\nKeyWe") == []
    assert _titles("Human Fall Flat\n¿Algo más?\nOverpass\nKeyWe") == []
    assert _titles("Titulos:\nHuman Fall Flat\nDays Gone") == []


def test_bulleted_lines_are_read_as_today_and_do_not_complete_a_block() -> None:
    # The two unbulleted lines between bullets are not a block of three.
    description = "- Human Fall Flat\nDays Gone\nOverpass\n- KeyWe"
    assert _titles(description) == ["human fall flat", "keywe"]


def test_unbulleted_remark_after_a_bulleted_list_is_not_read() -> None:
    description = "- Human Fall Flat\n- Days Gone\n- Overpass\nPrecio por separado"
    assert _titles(description) == ["human fall flat", "days gone", "overpass"]


def test_title_line_never_joins_the_block() -> None:
    # The listing title is its own section, even when it looks like a list line.
    assert _titles("Days Gone\nOverpass", title="Human Fall Flat") == []


def test_sale_and_noise_lines_break_the_block() -> None:
    # "Precio fijo" and "Envío por Correos" are noise for the sale terms: not list lines.
    assert _titles("Human Fall Flat\nDays Gone\nPrecio fijo\nEnvío por Correos\nOverpass") == []
    description = "Precio fijo\nHuman Fall Flat\nDays Gone\nOverpass\nEnvío por Correos"
    assert _titles(description) == ["human fall flat", "days gone", "overpass"]


def test_risk_line_inside_an_unbulleted_list_keeps_blocking() -> None:
    description = "GTA V\nFIFA 21 no funciona\nHuman Fall Flat\nDays Gone\nOverpass"
    listing = _listing(description)
    kinds = {f.text: f.kind for f in assess_sale_terms(listing, (GTA,)).fragments}
    assert kinds["FIFA 21 no funciona"] is K.CONDITION_RISK
    assert "fifa 21" not in _titles(description)
    assert _titles(description) == ["human fall flat", "days gone", "overpass"]


def test_bulleted_risk_line_is_never_a_candidate() -> None:
    assert _titles("- GTA V\n- FIFA 21 no funciona\n- Days Gone") == ["days gone"]


def test_unbulleted_block_outside_a_lot_is_not_read() -> None:
    # Without a lot (no "lote", "+", "juntos") the lines are not an item list.
    description = "Human Fall Flat\nDays Gone\nOverpass"
    assert _titles(description, title="Human Fall Flat PS4") == []


# --- a) bullets: emojis, numbering ---------------------------------------------------


@pytest.mark.parametrize("bullet", ["✅", "✔️", "▪️", "►", "➡️", "👉", "🔹", "–", "·"])
def test_bullet_emojis_and_symbols_mark_list_lines(bullet: str) -> None:
    assert _titles(f"{bullet} GTA V\n{bullet} Human Fall Flat") == ["human fall flat"]


@pytest.mark.parametrize("decoration", ["📦", "📸", "⚡️", "💬", "🎮", "💥", "🏷️", "✈️"])
def test_decorative_emojis_are_not_bullets(decoration: str) -> None:
    assert _titles(f"- GTA V\n{decoration} Human Fall Flat") == []


@pytest.mark.parametrize("number", ["1.", "1)", "1-", "1 -", "12-"])
def test_numbering_marks_list_lines(number: str) -> None:
    assert _titles(f"- GTA V\n{number} Human Fall Flat") == ["human fall flat"]


def test_title_starting_with_numbers_and_dashes_is_not_numbering() -> None:
    # "1-2-Switch" alone is not "1-" numbering, so the lone line stays unread.
    assert _titles("- GTA V\n1-2-Switch") == []


def test_inline_separators_split_elements() -> None:
    description = "- GTA V\n- Human Fall Flat | Days Gone · Overpass • KeyWe"
    assert _titles(description) == ["human fall flat", "days gone", "overpass", "keywe"]


def test_spaced_dash_splits_a_remark_but_not_a_hyphenated_title() -> None:
    assert _titles("- GTA V\n- Spider-Man\n- Overpass - Edición PAL ESP") == [
        "spider man",
        "overpass",
    ]


# --- c) several games in one line -------------------------------------------------------


@pytest.mark.parametrize(
    ("line", "titles"),
    [
        ("FIFA 20 y 23", ["fifa 23"]),  # FIFA 20 is detected
        ("UFC 3 y 4", ["ufc 3", "ufc 4"]),
        ("WWE 2K20 y 2K22", ["wwe 2k20", "wwe 2k22"]),
        (
            "Call of Duty Black Ops II y III",
            ["call of duty black ops ii", "call of duty black ops iii"],
        ),
        ("NBA 2K19, 2K20 y 2K21", ["nba 2k19", "nba 2k20", "nba 2k21"]),
        (
            "Pro Evolution Soccer 2016 y 2017",
            ["pro evolution soccer 2016", "pro evolution soccer 2017"],
        ),
        ("UFC 3 & 4", ["ufc 3", "ufc 4"]),
    ],
)
def test_prefix_with_numerals_of_one_kind_splits(line: str, titles: list[str]) -> None:
    assert _titles(f"- GTA V\n- {line}", (GTA, FIFA_20)) == titles


@pytest.mark.parametrize(
    ("line", "split_half"),
    [
        ("Mario y Sonic en los Juegos Olímpicos", "sonic en los juegos olimpicos"),
        ("Jak y Daxter", "daxter"),
        ("Pokémon X y Y", "pokemon y"),
        ("Ratchet & Clank", "clank"),
    ],
)
def test_names_joined_by_y_are_not_split(line: str, split_half: str) -> None:
    titles = _titles(f"- GTA V\n- {line}")
    assert split_half not in titles
    assert len(titles) <= 1


@pytest.mark.parametrize(
    ("line", "expanded"),
    [
        ("Battlefield 1, 4 y V", ["battlefield 4", "battlefield v"]),  # arabic and roman mixed
        ("Resident Evil 2 y 2023", ["resident evil 2023"]),  # arabic and a 4-digit year
        ("Toy Story 2 y tres", ["toy story tres"]),  # number words are not split
        ("Halo 3 y ODST", ["halo odst"]),
    ],
)
def test_mixed_or_non_numeral_suffixes_are_not_split(line: str, expanded: list[str]) -> None:
    titles = _titles(f"- GTA V\n- {line}")
    assert not set(expanded) & set(titles)


def test_multi_title_split_in_an_unbulleted_block() -> None:
    description = "GTA V\nHuman Fall Flat\nUFC 3 y 4\nDays Gone"
    assert _titles(description) == ["human fall flat", "ufc 3", "ufc 4", "days gone"]


# --- d) copies --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "line",
    [
        "Days Gone x 2",
        "Days Gone x2",
        "2x Days Gone",
        "2 x Days Gone",
        "Days Gone (2 copias)",
        "Days Gone 2 unidades",
        "Days Gone ×2",
    ],
)
def test_copy_counts_are_read_and_removed_from_the_title(line: str) -> None:
    candidates = _candidates(f"- GTA V\n- {line}")
    assert [(c.title, c.copies) for c in candidates] == [("days gone", 2)]


def test_repeated_gives_two_copies_at_least() -> None:
    candidates = _candidates("- GTA V\n- Days Gone (repetido)")
    assert [(c.title, c.copies) for c in candidates] == [("days gone", 2)]


def test_single_copy_by_default() -> None:
    assert [c.copies for c in _candidates("- GTA V\n- Days Gone")] == [1]


@pytest.mark.parametrize("line", ["Mega Man X2", "Mega Man X 4"])
def test_capital_x_inside_a_title_is_not_a_multiplier(line: str) -> None:
    candidates = _candidates(f"- GTA V\n- {line}")
    assert [c.copies for c in candidates] == [1]
    assert candidates[0].title.startswith("mega man x")


def test_copies_of_a_known_game_are_already_valued_as_units() -> None:
    # The pipeline supports several units: "x 2" after a detected name is quantity 2.
    terms = assess_sale_terms(_listing("- GTA V\n- FIFA 10 x 2"), (GTA, FIFA_10))
    assert terms.quantities == (1, 2)
    assert {f.kind for f in terms.fragments} <= {K.KNOWN_ITEM, K.NOISE, K.COUNT_CLAIM}


def test_repeated_known_game_leaves_the_extra_copy_unknown() -> None:
    # "repetido" does not say how many copies: the extra copy is unknown content
    # (MAYBE cap), never a second valued unit.
    terms = assess_sale_terms(_listing("- GTA V\n- FIFA 10 (repetido)"), (GTA, FIFA_10))
    assert terms.quantities == (1, 1)
    kinds = {f.text: f.kind for f in terms.fragments}
    assert kinds["- FIFA 10 (repetido)"] is K.UNKNOWN_EXTRA
    assert not terms.content_resolved


def test_repeated_gift_without_a_game_is_still_noise() -> None:
    terms = assess_sale_terms(_listing("- GTA V\n- Regalo de cumpleaños repetido"), (GTA,))
    kinds = {f.text: f.kind for f in terms.fragments}
    assert kinds["- Regalo de cumpleaños repetido"] is K.NOISE


# --- the extractor never changes the reading of the lot --------------------------------


def test_new_reading_does_not_change_the_fragments() -> None:
    description = "GTA V\nHuman Fall Flat\nUFC 3 y 4\nDays Gone x 2\nFIFA 21 no funciona"
    listing = _listing(description)
    before = assess_sale_terms(listing, (GTA,))
    extract_title_candidates(listing, (GTA,))
    assert assess_sale_terms(listing, (GTA,)) == before
    assert not before.content_resolved


# --- guards found by the R1 benchmark (no new lexicon) ----------------------------------


def test_unbulleted_block_needs_a_lot_title() -> None:
    # A single-game listing whose sale wording mentions "lote" is not a list of games.
    description = (
        "Ofertas solo en lote\nOffres disponibles uniquement par lot\nCombinable con el perfil"
    )
    assert _titles(description, (), title="Nuevo! Persona 3 Reload (PS4)") == []
    assert _titles("- Human Fall Flat\n- Days Gone", (), title="Persona 3 Reload lote") == [
        "human fall flat",
        "days gone",
    ]


def test_single_word_first_line_of_a_block_is_a_heading() -> None:
    description = "- FIFA 17\nAdicionales\nMinecraft Edition\nRatchet and clank\nRocket league"
    assert _titles(description, ()) == [
        "fifa 17",
        "minecraft edition",
        "ratchet and clank",
        "rocket league",
    ]
    # Not first: a one-word title inside the block is read.
    assert _titles("Days Gone\nOverpass\nKeyWe", ()) == ["days gone", "overpass", "keywe"]


def test_blocked_remark_after_a_spaced_dash_drops_its_element() -> None:
    assert _titles("- GTA V\n- Village - NO INCLUIDO\n- Days Gone") == ["days gone"]
    # A risk anywhere in the line makes the whole fragment CONDITION_RISK: never read.
    assert _titles("- GTA V\n- Overpass - sin manual, Days Gone") == []
    assert _titles("- GTA V\n- Overpass - no incluido, Days Gone") == ["days gone"]


# --- review fixes -----------------------------------------------------------------------


def test_zero_multiplier_is_removed_from_the_title() -> None:
    assert [(c.title, c.copies) for c in _candidates("- GTA V\n- Days Gone x 0")] == [
        ("days gone", 1)
    ]


def test_copies_after_a_spaced_dash_belong_to_the_title() -> None:
    assert [(c.title, c.copies) for c in _candidates("- GTA V\n- Days Gone - x2")] == [
        ("days gone", 2)
    ]


def test_comma_numerals_of_another_kind_keep_the_old_split() -> None:
    assert _titles("- GTA V\n- Battlefield 1, 4 y V") == ["battlefield 1", "4 y v"]
