"""3B-8 in both learning paths: series aliases, and B09 collisions on FILTERED aliases.

Synthetic rows with invented ids; no recorded IGDB response is versioned.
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


def game(external_id: str, name: str, aliases: tuple[tuple[str, str], ...] = ()) -> GameMetadata:
    return GameMetadata(
        "igdb",
        external_id,
        name,
        (P.PS4,),
        tuple(alias for alias, _ in aliases),
        "main game",
        alias_kinds=tuple(kind for _, kind in aliases),
        first_release_date=RELEASED,
    )


PHANTOM = game(
    "92001",
    "Metal Gear Solid V: The Phantom Pain",
    (("MGSV", "Acronym"), ("Metal Gear Solid V", "Abbreviation"), ("MGSV: TPP", "Acronym")),
)


@pytest.mark.asyncio
async def test_lot_learning_discards_series_aliases_against_a_registry_game(
    tmp_path: Path,
) -> None:
    s = Setup(tmp_path, {"metal gear solid v the phantom pain": (PHANTOM,)})
    s.seed("seed-gz", "Metal Gear Solid V: Ground Zeroes", P.PS4)
    (result,) = await s.resolve("metal gear solid v the phantom pain")
    assert result.status is S.LEARNED and result.entry is not None
    assert result.entry.detection_aliases == ("MGSV: TPP",)
    assert sorted(s.rows("SELECT alias, reason FROM discarded_aliases")) == [
        ("MGSV", "series_prefix"),
        ("Metal Gear Solid V", "series_prefix"),
    ]


# --- B09 -------------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_b09_discards_series_aliases_against_another_game_of_the_answer(tmp_path):
    _, store, provider, _, _, resolver = setup(tmp_path)
    selected = replace(
        metadata(),
        aliases=("Zyxqv Odyssey IX", "ZOIX"),
        alias_kinds=("Abbreviation", "Acronym"),
    )
    sequel = replace(
        metadata(),
        external_id="424243",
        name="Zyxqv Odyssey IX: Dark Tide",
        aliases=(),
        alias_kinds=(),
    )
    provider.search.return_value = (selected, sequel)
    assert await resolver.resolve(listing())
    stored = dict(rows(store.database_path, "SELECT canonical_name, aliases_json FROM games"))
    assert json.loads(stored[metadata().name]) == []
    assert sorted(rows(store.database_path, "SELECT alias, reason FROM discarded_aliases")) == [
        ("ZOIX", "series_prefix"),
        ("Zyxqv Odyssey IX", "series_prefix"),
    ]


@pytest.mark.asyncio
async def test_b09_learns_the_game_when_only_a_discarded_alias_collides(tmp_path):
    _, store, provider, _, _, resolver = setup(tmp_path)
    store.save_game(GameRecord("other", "Zyxqv Galaxy Racers", status=IdentityStatus.CONFIRMED))
    store.save_release(ReleaseIdentity("other", "other-release", P.PS5))
    provider.search.return_value = (
        replace(
            metadata(),
            aliases=("Odisea Zyxqv IX: Mas Alla", "Zyxqv Galaxy Racers"),
            alias_kinds=("Spanish title", "Alternative title"),
        ),
    )
    assert await resolver.resolve(listing())
    assert rows(
        store.database_path,
        "SELECT status FROM metadata_resolutions ORDER BY attempt_id DESC LIMIT 1",
    ) == [("confirmed",)]
    learned = [g for g in store.list_games() if g.canonical_name == metadata().name]
    assert learned and learned[0].detection_aliases == ("Odisea Zyxqv IX: Mas Alla",)
    assert ("Zyxqv Galaxy Racers", "new_words") in rows(
        store.database_path, "SELECT alias, reason FROM discarded_aliases"
    )


@pytest.mark.asyncio
async def test_b09_learns_the_game_when_a_kept_alias_would_collide_and_drops_it(tmp_path):
    _, store, provider, _, _, resolver = setup(tmp_path)
    # Passes every text rule, then collides. (3B-9: not "Zyxqv Odyssey 9: Beyond Stars",
    # which is now the selected game's own name, 9 = IX, and refuses the whole game.)
    full = "Zyxqv Odyssey IX Beyond"
    store.save_game(GameRecord("other", full, status=IdentityStatus.CONFIRMED))
    store.save_release(ReleaseIdentity("other", "other-release", P.PS5))
    provider.search.return_value = (
        replace(metadata(), aliases=(full,), alias_kinds=("Alternative spelling",)),
    )
    assert await resolver.resolve(listing())
    assert (full, "collision") in rows(
        store.database_path, "SELECT alias, reason FROM discarded_aliases"
    )


@pytest.mark.asyncio
async def test_b09_still_refuses_a_name_that_belongs_to_another_game(tmp_path):
    _, store, provider, _, _, resolver = setup(tmp_path)
    store.save_game(GameRecord("other", metadata().name, status=IdentityStatus.CONFIRMED))
    store.save_release(ReleaseIdentity("other", "other-release", P.PS5))
    provider.search.return_value = (metadata(),)
    await resolver.resolve(listing())
    assert rows(
        store.database_path,
        "SELECT status FROM metadata_resolutions ORDER BY attempt_id DESC LIMIT 1",
    ) == [("ambiguous",)]
