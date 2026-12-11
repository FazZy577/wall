"""3B-9: names that differ only in the form of an equivalent numeral are the same name
for seed linking, KNOWN and name_taken; different numerals stay different names.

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
        "igdb",
        external_id,
        name,
        platforms or (P.PS4,),
        (),
        "main game",
        first_release_date=RELEASED,
    )


BO3 = game("990009", "Call of Duty: Black Ops III", P.PS3, P.PS4)


@pytest.mark.asyncio
async def test_roman_igdb_name_links_to_the_arabic_seed(tmp_path: Path) -> None:
    # The seed is on PS3 only, so the PS4 title is not KNOWN and IGDB is asked.
    s = Setup(tmp_path, {"call of duty black ops iii": (BO3,)})
    s.seed("seed-bo3", "Call of Duty: Black Ops 3", P.PS3)
    (result,) = await s.resolve("call of duty black ops iii")
    assert (result.status, result.reason) == (S.LEARNED, "seed_link")
    assert result.entry is not None and result.entry.release_identity is not None
    assert result.entry.release_identity.game_id == "seed-bo3"
    assert s.rows("SELECT count(*) FROM games") == [(1,)]


@pytest.mark.asyncio
async def test_a_different_numeral_is_a_new_game_not_a_link(tmp_path: Path) -> None:
    s = Setup(tmp_path, {"call of duty black ops iii": (BO3,)})
    s.seed("seed-bo2", "Call of Duty: Black Ops II", P.PS3)
    (result,) = await s.resolve("call of duty black ops iii")
    assert (result.status, result.reason) == (S.LEARNED, "new_game")
    assert s.rows("SELECT count(*) FROM games") == [(2,)]


@pytest.mark.asyncio
async def test_known_does_not_accept_another_form_of_the_numeral(tmp_path: Path) -> None:
    # 3B-10 (user decision): KNOWN needs the identical name; until then 3B-9 accepted
    # "black ops 3" as KNOWN for the seed "Black Ops III" without asking IGDB.
    s = Setup(tmp_path, {})
    s.seed("seed-bo3", "Call of Duty: Black Ops III", P.PS4)
    (result,) = await s.resolve("call of duty black ops 3")
    assert result.status is not S.KNOWN
    assert s.provider.calls == ["call of duty black ops 3"]


@pytest.mark.asyncio
async def test_known_refuses_a_different_numeral(tmp_path: Path) -> None:
    s = Setup(tmp_path, {})
    s.seed("seed-bo2", "Call of Duty: Black Ops II", P.PS4)
    (result,) = await s.resolve("call of duty black ops iii")
    assert result.status is not S.KNOWN


@pytest.mark.asyncio
async def test_another_identity_with_an_equivalent_name_is_name_taken(tmp_path: Path) -> None:
    first = game("990005", "Grand Theft Auto V", P.PS4)
    second = game("990055", "Grand Theft Auto Five", P.PS5)
    s = Setup(tmp_path, {"grand theft auto v": (first,), "grand theft auto five": (second,)})
    (learned,) = await s.resolve("grand theft auto v")
    assert learned.status is S.LEARNED
    (result,) = await s.resolve("grand theft auto five", platform=P.PS5)
    assert (result.status, result.reason) == (S.AMBIGUOUS, "name_taken")
    assert s.rows("SELECT count(*) FROM games") == [(1,)]
