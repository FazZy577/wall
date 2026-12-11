"""3B-10: numeral equivalence BLOCKS, it never CONFIRMS an identity without IGDB.

a) KNOWN (the local shortcut before IGDB) needs the IDENTICAL normalized name;
b) a seed link by an equivalent numeral needs the existing platform guard (the
   seed's platforms among the IGDB candidate's); otherwise AMBIGUOUS name_taken.
Synthetic rows with invented ids; no recorded IGDB response is versioned.
"""

from pathlib import Path

import pytest

from application.interfaces.game_metadata import GameMetadata
from application.interfaces.title_resolver import TitleResolutionStatus
from domain.entities.detected_game import Platform
from tests.integration.test_lot_title_resolver import RELEASED, Setup

pytestmark = pytest.mark.integration

S = TitleResolutionStatus
P = Platform


def game(external_id: str, name: str, *platforms: Platform) -> GameMetadata:
    return GameMetadata(
        "igdb", external_id, name, platforms, (), "main game", first_release_date=RELEASED
    )


@pytest.mark.asyncio
async def test_an_equivalent_numeral_is_not_known_and_a_different_game_is_name_taken(
    tmp_path: Path,
) -> None:
    mm10 = game("991010", "Mega Man 10", P.PS3, P.WII)
    s = Setup(tmp_path, {"mega man 10": (mm10,)})
    s.seed("seed-mmx", "Mega Man X", P.NINTENDO_3DS)
    (result,) = await s.resolve("mega man 10", platform=P.PS3)
    assert s.provider.calls == ["mega man 10"]  # not KNOWN: IGDB was asked
    assert (result.status, result.reason) == (S.AMBIGUOUS, "name_taken")
    assert s.rows("SELECT count(*) FROM external_game_references") == [(0,)]
    assert s.rows("SELECT count(*) FROM games") == [(1,)]


@pytest.mark.asyncio
async def test_modern_warfare_ii_never_links_to_the_2009_seed(tmp_path: Path) -> None:
    mwii = game(
        "992022",
        "Call of Duty: Modern Warfare II",
        P.PS4,
        P.PS5,
        P.XBOX_ONE,
        P.XBOX_SERIES,
    )
    s = Setup(tmp_path, {"call of duty modern warfare ii": (mwii,)})
    s.seed("seed-mw2", "Call of Duty: Modern Warfare 2", P.PS3, P.XBOX_360)
    (result,) = await s.resolve("call of duty modern warfare ii", platform=P.PS4)
    assert (result.status, result.reason) == (S.AMBIGUOUS, "name_taken")
    assert s.rows("SELECT count(*) FROM external_game_references") == [(0,)]


@pytest.mark.asyncio
async def test_black_ops_iii_links_when_the_seed_platforms_are_a_subset(tmp_path: Path) -> None:
    bo3 = game("990009", "Call of Duty: Black Ops III", P.PS4, P.XBOX_ONE)
    s = Setup(tmp_path, {"call of duty black ops iii": (bo3,)})
    s.seed("seed-bo3", "Call of Duty: Black Ops 3", P.XBOX_ONE)
    (result,) = await s.resolve("call of duty black ops iii", platform=P.PS4)
    assert (result.status, result.reason) == (S.LEARNED, "seed_link")
    assert s.rows("SELECT game_id FROM external_game_references") == [("seed-bo3",)]


@pytest.mark.asyncio
async def test_hitman_iii_is_not_known_by_hitman_3_and_links_by_platforms(tmp_path: Path) -> None:
    hitman = game("993003", "Hitman III", P.PS4, P.PS5)
    s = Setup(tmp_path, {"hitman iii": (hitman,)})
    s.seed("seed-h3", "Hitman 3", P.PS4)
    (result,) = await s.resolve("hitman iii", platform=P.PS4)
    assert s.provider.calls == ["hitman iii"]
    # Linked to the seed after IGDB; the PS4 release already existed, so the title
    # itself is reported as a known release (not KNOWN by the local shortcut).
    assert (result.status, result.reason) == (S.KNOWN, "known_release")
    assert s.rows("SELECT game_id FROM external_game_references") == [("seed-h3",)]
    assert s.rows("SELECT count(*) FROM games") == [(1,)]


@pytest.mark.asyncio
async def test_hitman_iii_stays_ambiguous_when_the_seed_has_another_platform(
    tmp_path: Path,
) -> None:
    hitman = game("993003", "Hitman III", P.PS4, P.PS5)
    s = Setup(tmp_path, {"hitman iii": (hitman,)})
    s.seed("seed-h3", "Hitman 3", P.PS4, P.SWITCH)
    (result,) = await s.resolve("hitman iii", platform=P.PS4)
    assert s.provider.calls == ["hitman iii"]
    assert (result.status, result.reason) == (S.AMBIGUOUS, "name_taken")


@pytest.mark.asyncio
async def test_the_identical_name_is_still_known_without_igdb(tmp_path: Path) -> None:
    s = Setup(tmp_path, {})
    s.seed("seed-h3", "Hitman 3", P.PS4)
    (result,) = await s.resolve("hitman 3", platform=P.PS4)
    assert (result.status, result.reason) == (S.KNOWN, "local")
    assert s.provider.calls == []
