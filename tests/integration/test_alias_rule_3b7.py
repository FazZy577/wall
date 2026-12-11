"""3B-7: the new_words alias rule in both learning paths, offline and SYNTHETIC.

Lot titles (3B-2 learning) and single-game listings (B09 record_resolution) store
aliases through the same screens. Rows are written by hand; ids are invented.
"""

import json
from dataclasses import replace
from pathlib import Path

import pytest

from application.interfaces.game_metadata import GameMetadata
from application.interfaces.title_resolver import TitleResolutionStatus
from domain.entities.detected_game import Platform
from domain.entities.game_record import GameRecord, IdentityStatus, ReleaseIdentity
from tests.integration.test_external_game_metadata import listing, metadata
from tests.integration.test_lot_title_resolver import RELEASED, Setup
from tests.integration.test_metadata_schedule import setup
from tests.integration.test_observation_persistence import rows

pytestmark = pytest.mark.integration

S = TitleResolutionStatus
P = Platform


def game(
    external_id: str, name: str, aliases: tuple[tuple[str, str], ...], *platforms: Platform
) -> GameMetadata:
    return GameMetadata(
        "igdb",
        external_id,
        name,
        platforms or (P.PS4,),
        tuple(alias for alias, _ in aliases),
        "main game",
        alias_kinds=tuple(kind for _, kind in aliases),
        first_release_date=RELEASED,
    )


FALSE_ALIASES = {
    "call of duty modern warfare": (
        game(
            "80001",
            "Call of Duty: Modern Warfare",
            (("Call of Duty: Warzone", "Alternative title"), ("CoD MW", "Acronym")),
        ),
    ),
    "dragon ball z kakarot": (
        game(
            "80002",
            "Dragon Ball Z: Kakarot",
            (("Project Z", "Alternative spelling"), ("DBZ: Kakarot", "Acronym")),
        ),
    ),
    "assassin s creed syndicate": (
        game(
            "80003",
            "Assassin's Creed Syndicate",
            (("Assassin's Creed Victory", "Alternative title"), ("AC Syndicate", "Abbreviation")),
        ),
    ),
    "asterix obelix xxl 2": (
        game(
            "80004",
            "Astérix & Obélix XXL 2",
            (
                ("Roman Rumble in Las Vegum: Asterix & Obelix XXL 2", "Alternative title"),
                ("Asterix and Obelix XXL 2", "Alternative spelling"),
            ),
        ),
    ),
    "los sims 4": (
        game(
            "80005",
            "The Sims 4",
            (("Los Sims 4", "Spanish title"), ("Sims 4", "Abbreviation"), ("Sims Cuatro", "Other")),
        ),
    ),
}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "title,kept,refused",
    [
        ("call of duty modern warfare", ("CoD MW",), "Call of Duty: Warzone"),
        ("dragon ball z kakarot", ("DBZ: Kakarot",), "Project Z"),
        ("assassin s creed syndicate", ("AC Syndicate",), "Assassin's Creed Victory"),
        (
            "asterix obelix xxl 2",
            ("Asterix and Obelix XXL 2",),
            "Roman Rumble in Las Vegum: Asterix & Obelix XXL 2",
        ),
    ],
)
async def test_the_four_false_aliases_of_3b6_are_discarded_as_new_words(
    tmp_path: Path, title: str, kept: tuple[str, ...], refused: str
) -> None:
    s = Setup(tmp_path, FALSE_ALIASES)
    (result,) = await s.resolve(title)
    assert result.status is S.LEARNED and result.entry is not None
    assert result.entry.detection_aliases == kept
    assert s.rows("SELECT alias, reason FROM discarded_aliases") == [(refused, "new_words")]


@pytest.mark.asyncio
async def test_a_spanish_title_is_kept_although_its_words_are_new(tmp_path: Path) -> None:
    s = Setup(tmp_path, FALSE_ALIASES)
    (result,) = await s.resolve("los sims 4")
    assert result.status is S.LEARNED and result.entry is not None
    assert result.entry.detection_aliases == ("Los Sims 4", "Sims 4")
    assert s.rows("SELECT alias, reason FROM discarded_aliases") == [("Sims Cuatro", "name_kind")]


# --- B09: single-game listings ----------------------------------------------------------------

TYPED = replace(
    metadata(),
    aliases=("Odisea Zyxqv IX: Mas Alla", "Zyxqv Odyssey 9", "Zyxqv Galaxy Racers", "zyxqv.exe"),
    alias_kinds=(
        "Spanish title",
        "Alternative spelling",
        "Alternative title",
        "Windows Executable",
    ),
)


@pytest.mark.asyncio
async def test_b09_stores_only_the_screened_aliases_and_records_the_discards(tmp_path):
    _, store, provider, _, _, resolver = setup(tmp_path)
    provider.search.return_value = (TYPED,)
    assert await resolver.resolve(listing())
    (game_row,) = rows(store.database_path, "SELECT aliases_json FROM games")
    assert json.loads(game_row[0]) == ["Odisea Zyxqv IX: Mas Alla", "Zyxqv Odyssey 9"]
    assert sorted(rows(store.database_path, "SELECT alias, reason FROM discarded_aliases")) == [
        ("Zyxqv Galaxy Racers", "new_words"),
        ("zyxqv.exe", "file_name"),
    ]


@pytest.mark.asyncio
async def test_b09_without_alias_kinds_stores_no_provider_alias(tmp_path):
    _, store, provider, _, _, resolver = setup(tmp_path)
    provider.search.return_value = (replace(metadata(), alias_kinds=()),)
    assert await resolver.resolve(listing())
    (game_row,) = rows(store.database_path, "SELECT aliases_json FROM games")
    assert json.loads(game_row[0]) == []
    assert rows(store.database_path, "SELECT alias, reason FROM discarded_aliases") == [
        ("Odisea Zyxqv IX: Mas Alla", "no_kind")
    ]


@pytest.mark.asyncio
async def test_b09_refresh_adds_only_screened_aliases(tmp_path):
    clock, store, provider, _, _, resolver = setup(tmp_path)
    provider.search.return_value = (TYPED,)
    assert await resolver.resolve(listing())
    game_id = store.list_games()[0].release_identity.game_id
    provider.search.return_value = (
        replace(
            TYPED,
            aliases=(*TYPED.aliases, "Zyxqv Odyssey IX: Remastered", "ZOIX"),
            alias_kinds=(*TYPED.alias_kinds, "Alternative title", "Acronym"),
        ),
    )
    clock.advance(604800)
    assert await resolver.begin_run() == ()
    assert store.get_game(game_id).aliases == (
        "Odisea Zyxqv IX: Mas Alla",
        "Zyxqv Odyssey 9",
        "ZOIX",
    )
    assert ("Zyxqv Odyssey IX: Remastered", "new_words") in rows(
        store.database_path, "SELECT alias, reason FROM discarded_aliases"
    )


@pytest.mark.asyncio
async def test_b09_drops_an_alias_that_names_another_game_and_learns_the_game(tmp_path):
    # 3B-8 (user decision): B09 checks collisions on the SCREENED aliases; until 3B-7 a
    # raw alias naming another game made the whole identity ambiguous.
    _, store, provider, _, _, resolver = setup(tmp_path)
    store.save_game(GameRecord("other", "Zyxqv Odyssey 9", status=IdentityStatus.CONFIRMED))
    store.save_release(ReleaseIdentity("other", "other-release", Platform.PS5))
    provider.search.return_value = (TYPED,)
    await resolver.resolve(listing())
    assert rows(
        store.database_path,
        "SELECT status FROM metadata_resolutions ORDER BY attempt_id DESC LIMIT 1",
    ) == [("confirmed",)]
    assert sorted(game.canonical_name for game in store.list_games()) == [
        "Zyxqv Odyssey 9",
        metadata().name,
    ]
    assert ("Zyxqv Odyssey 9", "series_prefix") in rows(
        store.database_path, "SELECT alias, reason FROM discarded_aliases"
    )
