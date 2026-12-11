"""ROB-1: pacing settings in [wallapop], with a floor fixed in code."""

import tomllib
from pathlib import Path

import pytest
from pydantic import ValidationError

from domain.entities.request_run import MIN_REQUEST_DELAY_FLOOR
from presentation.cli.config import WallapopConfig

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]


def test_conservative_defaults() -> None:
    config = WallapopConfig()
    assert (config.request_delay, config.request_jitter, config.max_requests_per_run) == (
        4.0,
        3.0,
        60,
    )


@pytest.mark.parametrize("value", [MIN_REQUEST_DELAY_FLOOR - 0.5, 1.0, 0.0, -1.0])
def test_a_minimum_delay_below_the_floor_is_rejected(value: float) -> None:
    with pytest.raises(ValidationError, match="request_delay"):
        WallapopConfig(request_delay=value)


def test_the_floor_itself_is_accepted() -> None:
    assert WallapopConfig(request_delay=MIN_REQUEST_DELAY_FLOOR).request_delay == 2.0


@pytest.mark.parametrize("value", [-0.5, 61.0, float("nan"), True, "3"])
def test_invalid_jitter_is_rejected(value: object) -> None:
    with pytest.raises(ValidationError, match="request_jitter"):
        WallapopConfig(request_jitter=value)


@pytest.mark.parametrize("value", [0, -1, 10_001, 2.5, True, "60"])
def test_a_zero_negative_or_invalid_budget_is_rejected(value: object) -> None:
    with pytest.raises(ValidationError, match="max_requests_per_run"):
        WallapopConfig(max_requests_per_run=value)


def test_a_budget_of_one_is_allowed() -> None:
    assert WallapopConfig(max_requests_per_run=1).max_requests_per_run == 1


@pytest.mark.parametrize("name", ["config.example.toml", "config.discovery.example.toml"])
def test_both_examples_carry_the_conservative_values(name: str) -> None:
    section = tomllib.loads((ROOT / name).read_text(encoding="utf-8"))["wallapop"]
    assert (
        section["request_delay"],
        section["request_jitter"],
        section["max_requests_per_run"],
    ) == (4.0, 3.0, 60)
    WallapopConfig(**section)
