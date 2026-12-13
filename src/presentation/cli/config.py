"""Strict immutable configuration models for the future operational CLI."""

import math
from collections.abc import Sequence
from decimal import ROUND_DOWN, Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator, model_validator

from application.interfaces.search_plan_generator import (
    MAX_LOT_SEARCH_PAGES,
    SearchPlanGenerationStrategy,
    normalize_search_text,
)
from domain.entities.detected_game import Platform
from domain.entities.request_run import MIN_REQUEST_DELAY_FLOOR
from domain.entities.resale_economics import AcquisitionCostModel, AcquisitionMode
from domain.value_objects.buyer_protection import (
    ROUNDING_MODES,
    WALLAPOP_BUYER_PROTECTION_2026_12,
    BuyerProtectionFeeTable,
    ProtectionTier,
)
from domain.value_objects.typical_price import (
    DEFAULT_TYPICAL_PRICE_PARAMETERS,
    GroupSelection,
    TypicalPriceParameters,
)
from domain.value_objects.undercut_price import (
    DEFAULT_UNDERCUT_PRICE_PARAMETERS,
    UndercutPriceParameters,
)


class _StrictFrozenConfigModel(BaseModel):
    """Shared validation policy for every CLI configuration section."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


def _parse_decimal_string(value: object, field_name: str | None) -> Decimal:
    """Parse one finite Decimal while rejecting non-string raw inputs."""
    field_name = field_name or "decimal value"
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be provided as a string")
    normalized = value.strip()
    if not normalized:
        raise ValueError(f"{field_name} must not be empty")
    try:
        parsed = Decimal(normalized)
    except InvalidOperation as error:
        raise ValueError(f"{field_name} must be a valid decimal string") from error
    if not parsed.is_finite():
        raise ValueError(f"{field_name} must be finite")
    return parsed


def _validate_real_number(
    value: object,
    field_name: str,
    *,
    minimum: float,
    maximum: float,
) -> float:
    """Validate and snapshot a bounded finite real number as float."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{field_name} must be a real number")
    if not math.isfinite(value):
        raise ValueError(f"{field_name} must be finite")
    converted = float(value)
    if not minimum <= converted <= maximum:
        raise ValueError(
            f"{field_name} must be between {minimum:g} and {maximum:g}"
        )
    return converted


class WallapopConfig(_StrictFrozenConfigModel):
    """Operational limits for the future Wallapop client composition."""

    headless: bool = True
    timeout_ms: int = 30_000
    max_pages: int = 1
    # ROB-1: the pause before every Wallapop request but the first is
    # request_delay (minimum, never below MIN_REQUEST_DELAY_FLOOR) plus a random
    # jitter in [0, request_jitter]; a run makes at most max_requests_per_run.
    request_delay: float = 4.0
    request_jitter: float = 3.0
    max_requests_per_run: int = 60

    @field_validator("timeout_ms")
    @classmethod
    def _validate_timeout_ms(cls, value: int) -> int:
        if not 0 < value <= 120_000:
            raise ValueError("timeout_ms must be between 1 and 120000")
        return value

    @field_validator("max_pages")
    @classmethod
    def _validate_max_pages(cls, value: int) -> int:
        if not 1 <= value <= 3:
            raise ValueError("max_pages must be between 1 and 3")
        return value

    @field_validator("request_delay", mode="before")
    @classmethod
    def _validate_request_delay(cls, value: object) -> float:
        return _validate_real_number(
            value,
            "request_delay",
            minimum=MIN_REQUEST_DELAY_FLOOR,
            maximum=60.0,
        )

    @field_validator("request_jitter", mode="before")
    @classmethod
    def _validate_request_jitter(cls, value: object) -> float:
        return _validate_real_number(value, "request_jitter", minimum=0.0, maximum=60.0)

    @field_validator("max_requests_per_run", mode="before")
    @classmethod
    def _validate_max_requests_per_run(cls, value: object) -> int:
        if type(value) is not int or not 1 <= value <= 10_000:
            raise ValueError("max_requests_per_run must be an integer between 1 and 10000")
        return value


class LocationConfig(_StrictFrozenConfigModel):
    """Geographic point used by generated marketplace searches."""

    latitude: float
    longitude: float

    @field_validator("latitude", mode="before")
    @classmethod
    def _validate_latitude(cls, value: object) -> float:
        return _validate_real_number(
            value,
            "latitude",
            minimum=-90.0,
            maximum=90.0,
        )

    @field_validator("longitude", mode="before")
    @classmethod
    def _validate_longitude(cls, value: object) -> float:
        return _validate_real_number(
            value,
            "longitude",
            minimum=-180.0,
            maximum=180.0,
        )


class SearchTargetConfig(_StrictFrozenConfigModel):
    """One explicit canonical game target requested by the operator."""

    canonical_name: str
    platform: Platform

    @field_validator("canonical_name")
    @classmethod
    def _validate_canonical_name(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("canonical_name must not be empty")
        return normalized

    @field_validator("platform", mode="before")
    @classmethod
    def _parse_platform(cls, value: object) -> Platform:
        if isinstance(value, Platform):
            platform = value
        elif isinstance(value, str):
            try:
                platform = Platform(value)
            except ValueError as error:
                raise ValueError("platform must be an exact Platform value") from error
        else:
            raise ValueError("platform must be Platform or an exact Platform value")
        if platform is Platform.UNKNOWN:
            raise ValueError("platform must not be UNKNOWN")
        return platform


class LotSearchConfig(_StrictFrozenConfigModel):
    """5-1: one free-text lot search, e.g. "lote juegos ps4".

    ``platform`` is only a label to group the report: it is NOT evidence of a
    listing's platform. There is no price filter: the client does not support one.
    """

    text: str
    pages: int = 1
    platform: Platform | None = None

    @field_validator("text")
    @classmethod
    def _validate_text(cls, value: str) -> str:
        text = " ".join(value.split())
        if not text:
            raise ValueError("text must not be empty")
        return text

    @field_validator("pages")
    @classmethod
    def _validate_pages(cls, value: int) -> int:
        if not 1 <= value <= MAX_LOT_SEARCH_PAGES:
            raise ValueError(f"pages must be between 1 and {MAX_LOT_SEARCH_PAGES}")
        return value

    @field_validator("platform", mode="before")
    @classmethod
    def _parse_platform(cls, value: object) -> Platform | None:
        if value is None:
            return None
        return SearchTargetConfig._parse_platform(value)


class SearchConfig(_StrictFrozenConfigModel):
    """Canonical-title or category-discovery search configuration."""

    strategy: SearchPlanGenerationStrategy = SearchPlanGenerationStrategy.CANONICAL_ONLY
    max_queries: int
    max_results_per_query: int
    targets: tuple[SearchTargetConfig, ...] = ()
    discovery_platforms: tuple[Platform, ...] = ()
    lot_searches: tuple[LotSearchConfig, ...] = ()

    @field_validator("lot_searches", mode="before")
    @classmethod
    def _snapshot_lot_searches(cls, value: object) -> tuple[Any, ...]:
        if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
            raise ValueError("lot_searches must be a sequence")
        return tuple(value)

    @field_validator("discovery_platforms", mode="before")
    @classmethod
    def _parse_discovery_platforms(cls, value: object) -> tuple[Platform, ...]:
        if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
            raise ValueError("discovery_platforms must be a sequence")
        return tuple(SearchTargetConfig._parse_platform(platform) for platform in value)

    @field_validator("strategy", mode="before")
    @classmethod
    def _parse_strategy(cls, value: object) -> SearchPlanGenerationStrategy:
        if isinstance(value, SearchPlanGenerationStrategy):
            return value
        if isinstance(value, str):
            try:
                return SearchPlanGenerationStrategy(value)
            except ValueError as error:
                raise ValueError(
                    "strategy must be an exact SearchPlanGenerationStrategy value"
                ) from error
        raise ValueError(
            "strategy must be SearchPlanGenerationStrategy or its exact value"
        )

    @field_validator("max_queries")
    @classmethod
    def _validate_max_queries(cls, value: int) -> int:
        if not 1 <= value <= 20:
            raise ValueError("max_queries must be between 1 and 20")
        return value

    @field_validator("max_results_per_query")
    @classmethod
    def _validate_max_results_per_query(cls, value: int) -> int:
        if not 1 <= value <= 50:
            raise ValueError("max_results_per_query must be between 1 and 50")
        return value

    @field_validator("targets", mode="before")
    @classmethod
    def _snapshot_targets(cls, value: object) -> tuple[Any, ...]:
        if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
            raise ValueError("targets must be a sequence")
        return tuple(value)

    @model_validator(mode="after")
    def _validate_search_mode(self) -> Self:
        if self.strategy is SearchPlanGenerationStrategy.CANONICAL_ONLY and not self.targets:
            raise ValueError("targets must contain at least one target")
        if self.strategy is SearchPlanGenerationStrategy.CANONICAL_ONLY and self.discovery_platforms:
            raise ValueError("discovery_platforms require discovery strategy")
        if self.strategy is SearchPlanGenerationStrategy.DISCOVERY and self.targets:
            raise ValueError("discovery does not accept game targets")
        if len(self.discovery_platforms) > 20:
            raise ValueError("discovery_platforms must contain at most 20 platforms")
        if self.lot_searches and self.strategy is not SearchPlanGenerationStrategy.DISCOVERY:
            raise ValueError("lot_searches require discovery strategy")
        if (
            self.strategy is SearchPlanGenerationStrategy.DISCOVERY
            and not self.lot_searches
            and not self.discovery_platforms
        ):
            raise ValueError(
                "discovery needs lot_searches or discovery_platforms "
                "(nothing to search)"
            )
        if len(self.lot_searches) > 20:
            raise ValueError("lot_searches must contain at most 20 searches")
        keys = [normalize_search_text(search.text) for search in self.lot_searches]
        duplicates = sorted({key for key in keys if keys.count(key) > 1})
        if duplicates:
            raise ValueError(f"lot_searches contain duplicate texts: {duplicates}")
        return self


class CurrencyEconomicsConfig(_StrictFrozenConfigModel):
    """Currency-specific absolute costs and profitability thresholds."""

    currency: str
    quick_sale_discount_per_item: Decimal
    fixed_selling_cost_per_item: Decimal
    acquisition_overhead: Decimal
    individual_min_net_profit: Decimal
    lot_min_net_profit: Decimal
    # Lot shipping paid on a purchase; same per-currency pattern as the overhead.
    # Only charged when [economics.acquisition] mode is "shipping" (or absent).
    acquisition_shipping_cost: Decimal = Decimal("0")

    @field_validator("currency")
    @classmethod
    def _validate_currency(cls, value: str) -> str:
        if (
            len(value) != 3
            or not value.isascii()
            or not value.isalpha()
            or value != value.upper()
        ):
            raise ValueError(
                "currency must be a three-letter uppercase ASCII code"
            )
        return value

    @field_validator(
        "quick_sale_discount_per_item",
        "fixed_selling_cost_per_item",
        "acquisition_overhead",
        "individual_min_net_profit",
        "lot_min_net_profit",
        "acquisition_shipping_cost",
        mode="before",
    )
    @classmethod
    def _parse_amount(cls, value: object, info: ValidationInfo) -> Decimal:
        return _parse_decimal_string(value, info.field_name)

    @field_validator(
        "quick_sale_discount_per_item",
        "fixed_selling_cost_per_item",
        "acquisition_overhead",
        "individual_min_net_profit",
        "lot_min_net_profit",
        "acquisition_shipping_cost",
    )
    @classmethod
    def _require_non_negative_amount(
        cls,
        value: Decimal,
        info: ValidationInfo,
    ) -> Decimal:
        if value < 0:
            raise ValueError(f"{info.field_name} must be non-negative")
        return value


class ProtectionTierConfig(_StrictFrozenConfigModel):
    """One buyer Protection tier; the domain table validates the combination."""

    upper_bound: Decimal
    fixed_fee: Decimal | None = None
    base_fee: Decimal | None = None
    rate: Decimal | None = None

    @field_validator("upper_bound", "fixed_fee", "base_fee", "rate", mode="before")
    @classmethod
    def _parse_decimal(cls, value: object, info: ValidationInfo) -> Decimal:
        return _parse_decimal_string(value, info.field_name)


class AcquisitionConfig(_StrictFrozenConfigModel):
    """How lots are bought. Shipping costs live per currency; Protection is EUR only."""

    mode: Literal["shipping", "in_person"]
    protection_rounding: str | None = None
    protection_tiers: tuple[ProtectionTierConfig, ...] | None = None

    @field_validator("protection_tiers", mode="before")
    @classmethod
    def _snapshot_tiers(cls, value: object) -> tuple[Any, ...]:
        if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
            raise ValueError("protection_tiers must be a sequence of tables")
        return tuple(value)

    @model_validator(mode="after")
    def _validate_protection(self) -> Self:
        if self.protection_rounding is not None and self.protection_tiers is None:
            raise ValueError("protection_rounding requires protection_tiers")
        if self.mode == "in_person" and self.protection_tiers is not None:
            raise ValueError("mode in_person has no buyer Protection: remove protection_tiers")
        if self.protection_rounding is not None and (
            self.protection_rounding not in ROUNDING_MODES
        ):
            raise ValueError(
                "protection_rounding must be a decimal rounding mode such as ROUND_DOWN"
            )
        self.protection_table()
        return self

    def protection_table(self) -> BuyerProtectionFeeTable | None:
        """The configured table, or the calibrated one when shipping has no tiers."""
        if self.mode == "in_person":
            return None
        if self.protection_tiers is None:
            return WALLAPOP_BUYER_PROTECTION_2026_12
        try:
            return BuyerProtectionFeeTable(
                tiers=tuple(
                    ProtectionTier(
                        upper_bound=tier.upper_bound,
                        fixed_fee=tier.fixed_fee,
                        base_fee=tier.base_fee,
                        rate=tier.rate,
                    )
                    for tier in self.protection_tiers
                ),
                rounding=self.protection_rounding or ROUND_DOWN,
            )
        except ValueError as error:
            raise ValueError(f"protection_tiers: {error}") from error

    def cost_model(self) -> AcquisitionCostModel:
        return AcquisitionCostModel(
            mode=AcquisitionMode(self.mode), protection=self.protection_table()
        )


class EconomicsConfig(_StrictFrozenConfigModel):
    """Global rates and per-currency operational economic configuration."""

    selling_fee_rate: Decimal
    safety_buffer_rate: Decimal
    individual_min_net_profit_margin_percent: Decimal
    individual_min_confidence_score: float
    currencies: tuple[CurrencyEconomicsConfig, ...]
    # Lot thresholds (2B). Defaults are the former analyzer constants; the
    # unknown-content MAYBE cap is deliberately NOT configurable.
    lot_min_net_profit_margin_percent: Decimal = Decimal("25.0")
    lot_min_aggregate_confidence_score: float = 0.50
    # Absent: no buyer Protection (old behaviour); per-currency shipping still applies.
    acquisition: AcquisitionConfig | None = None

    @field_validator(
        "selling_fee_rate",
        "safety_buffer_rate",
        "individual_min_net_profit_margin_percent",
        "lot_min_net_profit_margin_percent",
        mode="before",
    )
    @classmethod
    def _parse_decimal(cls, value: object, info: ValidationInfo) -> Decimal:
        return _parse_decimal_string(value, info.field_name)

    @field_validator("lot_min_net_profit_margin_percent")
    @classmethod
    def _validate_lot_margin_percent(cls, value: Decimal) -> Decimal:
        if value < 0:
            raise ValueError("lot_min_net_profit_margin_percent must be non-negative")
        return value

    @field_validator("lot_min_aggregate_confidence_score", mode="before")
    @classmethod
    def _validate_lot_confidence(cls, value: object) -> float:
        return _validate_real_number(
            value,
            "lot_min_aggregate_confidence_score",
            minimum=0.0,
            maximum=1.0,
        )

    @field_validator("selling_fee_rate", "safety_buffer_rate")
    @classmethod
    def _validate_rate(cls, value: Decimal, info: ValidationInfo) -> Decimal:
        if not Decimal("0") <= value < Decimal("1"):
            raise ValueError(f"{info.field_name} must be at least 0 and less than 1")
        return value

    @field_validator("individual_min_net_profit_margin_percent")
    @classmethod
    def _validate_margin_percent(cls, value: Decimal) -> Decimal:
        if value < 0:
            raise ValueError(
                "individual_min_net_profit_margin_percent must be non-negative"
            )
        return value

    @field_validator("individual_min_confidence_score", mode="before")
    @classmethod
    def _validate_confidence(cls, value: object) -> float:
        return _validate_real_number(
            value,
            "individual_min_confidence_score",
            minimum=0.0,
            maximum=1.0,
        )

    @field_validator("currencies", mode="before")
    @classmethod
    def _snapshot_currencies(cls, value: object) -> tuple[Any, ...]:
        if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
            raise ValueError("currencies must be a sequence")
        return tuple(value)

    @field_validator("currencies")
    @classmethod
    def _validate_currencies(
        cls,
        value: tuple[CurrencyEconomicsConfig, ...],
    ) -> tuple[CurrencyEconomicsConfig, ...]:
        if not value:
            raise ValueError("currencies must contain at least one currency")
        currency_codes = [entry.currency for entry in value]
        if len(currency_codes) != len(set(currency_codes)):
            raise ValueError("currencies must not contain duplicate currency codes")
        return value

    @model_validator(mode="after")
    def _validate_combined_rates(self) -> Self:
        if self.selling_fee_rate + self.safety_buffer_rate >= Decimal("1"):
            raise ValueError(
                "selling_fee_rate + safety_buffer_rate must be less than 1"
            )
        return self

    @model_validator(mode="after")
    def _require_explicit_mode_for_shipping(self) -> Self:
        # Without the section, shipping would be charged with no buyer Protection.
        if self.acquisition is None and any(
            currency.acquisition_shipping_cost > 0 for currency in self.currencies
        ):
            raise ValueError(
                "acquisition_shipping_cost requires an economics.acquisition section "
                'with mode = "shipping" or "in_person"'
            )
        return self


_TYPICAL_ONLY_FIELDS = frozenset({"group_selection", "window_pct", "window_min_eur", "min_support"})
_UNDERCUT_ONLY_FIELDS = frozenset({"undercut_min_listings", "undercut_step", "anchor_tie_tolerance"})


class PricingConfig(_StrictFrozenConfigModel):
    """How the market price of a game is estimated (3P-2, 7-1).

    "median" (default): median of the Tukey-clean asking prices, as before 3P-2.
    "typical": the reseller's typical price (mode with a tolerance);
    group_selection must be chosen explicitly (its default is never used silently).
    "undercut_cheapest" (7-1): the user's own rule (domain/value_objects/
    undercut_price.py); undercut_min_listings (K) and undercut_step must be chosen
    explicitly, and the economics quick-sale discount must be 0 (checked in
    AppConfig): the undercut already goes inside the rule.
    low_junk_ratio applies to "typical" and "undercut_cheapest"; every other field
    belongs to one method and is refused with another. Amounts and ratios are
    decimal strings.
    """

    method: Literal["median", "typical", "undercut_cheapest"] = "median"
    group_selection: Literal["largest", "cheapest_supported"] = "largest"
    low_junk_ratio: Decimal = DEFAULT_TYPICAL_PRICE_PARAMETERS.low_junk_ratio
    window_pct: Decimal = DEFAULT_TYPICAL_PRICE_PARAMETERS.window_pct
    window_min_eur: Decimal = DEFAULT_TYPICAL_PRICE_PARAMETERS.window_min
    min_support: int = DEFAULT_TYPICAL_PRICE_PARAMETERS.min_support
    undercut_min_listings: int = DEFAULT_UNDERCUT_PRICE_PARAMETERS.many_listings
    undercut_step: Decimal = DEFAULT_UNDERCUT_PRICE_PARAMETERS.undercut_step
    anchor_tie_tolerance: Decimal = DEFAULT_UNDERCUT_PRICE_PARAMETERS.tie_tolerance

    @field_validator(
        "low_junk_ratio",
        "window_pct",
        "window_min_eur",
        "undercut_step",
        "anchor_tie_tolerance",
        mode="before",
    )
    @classmethod
    def _parse_decimal(cls, value: object, info: ValidationInfo) -> Decimal:
        return _parse_decimal_string(value, info.field_name)

    @model_validator(mode="after")
    def _validate_method_settings(self) -> Self:
        chosen = self.model_fields_set - {"method"}
        typical_fields = sorted(chosen - _UNDERCUT_ONLY_FIELDS)
        undercut_fields = sorted(chosen & _UNDERCUT_ONLY_FIELDS)
        typical_only = sorted(chosen & _TYPICAL_ONLY_FIELDS)
        if self.method == "median" and typical_fields:
            shared = [name for name in typical_fields if name not in _TYPICAL_ONLY_FIELDS]
            methods = '"typical" or "undercut_cheapest"' if shared else '"typical"'
            raise ValueError(f"{', '.join(typical_fields)} only apply to method = {methods}")
        if self.method != "undercut_cheapest" and undercut_fields:
            raise ValueError(
                f'{", ".join(undercut_fields)} only apply to method = "undercut_cheapest"'
            )
        if self.method == "undercut_cheapest" and typical_only:
            raise ValueError(f'{", ".join(typical_only)} only apply to method = "typical"')
        if self.method == "typical" and "group_selection" not in self.model_fields_set:
            # Never price with a group strategy the user did not choose.
            raise ValueError(
                "con method = 'typical' debes elegir group_selection: "
                "'cheapest_supported' o 'largest'"
            )
        if self.method == "undercut_cheapest" and not {
            "undercut_min_listings",
            "undercut_step",
        } <= self.model_fields_set:
            # Never apply the user's rule with a K or a step the user did not choose.
            raise ValueError(
                "con method = 'undercut_cheapest' debes elegir undercut_min_listings y "
                "undercut_step"
            )
        self.typical_parameters()
        if self.method == "undercut_cheapest":
            self.undercut_parameters()
        return self

    def typical_parameters(self) -> TypicalPriceParameters:
        """The domain parameters of the typical price (validated there)."""
        try:
            return TypicalPriceParameters(
                low_junk_ratio=self.low_junk_ratio,
                window_pct=self.window_pct,
                window_min=self.window_min_eur,
                min_support=self.min_support,
                group_selection=GroupSelection(self.group_selection),
            )
        except (TypeError, ValueError) as error:
            raise ValueError(str(error)) from error

    def undercut_parameters(self) -> UndercutPriceParameters:
        """The domain parameters of the user's rule (validated there)."""
        try:
            return UndercutPriceParameters(
                low_junk_ratio=self.low_junk_ratio,
                many_listings=self.undercut_min_listings,
                undercut_step=self.undercut_step,
                tie_tolerance=self.anchor_tie_tolerance,
            )
        except (TypeError, ValueError) as error:
            raise ValueError(str(error)) from error


class OutputConfig(_StrictFrozenConfigModel):
    """Enabled report destinations without performing filesystem access."""

    terminal: bool = True
    json_path: Path | None = None
    overwrite: bool = False

    @field_validator("json_path", mode="before")
    @classmethod
    def _parse_json_path(cls, value: object) -> Path | None:
        if value is None or isinstance(value, Path):
            return value
        if isinstance(value, str):
            if not value.strip():
                raise ValueError("json_path must not be empty")
            return Path(value)
        raise ValueError("json_path must be Path, string, or None")


class SafetyConfig(_StrictFrozenConfigModel):
    """Defensive bounds applied before operational execution."""

    max_targets: int

    @field_validator("max_targets")
    @classmethod
    def _validate_max_targets(cls, value: int) -> int:
        if not 1 <= value <= 20:
            raise ValueError("max_targets must be between 1 and 20")
        return value


class PersistenceConfig(_StrictFrozenConfigModel):
    """Opt-in SQLite observation storage; paths are relative to the config file."""

    enabled: bool = False
    seed_catalog: bool = True
    database_path: Path | None = None

    @field_validator("database_path", mode="before")
    @classmethod
    def _parse_database_path(cls, value: object) -> Path | None:
        if value is None or isinstance(value, Path):
            return value
        if isinstance(value, str) and value.strip():
            return Path(value)
        raise ValueError("database_path must be a non-empty path")

    @model_validator(mode="after")
    def _require_enabled_path(self) -> Self:
        if self.enabled and self.database_path is None:
            raise ValueError("database_path is required when persistence is enabled")
        return self


class MetadataConfig(_StrictFrozenConfigModel):
    """Explicit opt-in; credentials are read only from environment variables."""

    enabled: bool = False
    provider: Literal["igdb"] = "igdb"
    max_queries_per_scan: int = Field(default=20, ge=1, le=200)
    maintenance_limit: int = Field(default=5, ge=0, le=100)
    metadata_ttl_seconds: int = Field(default=604800, ge=60, le=31536000)
    pending_retry_seconds: int = Field(default=86400, ge=60, le=31536000)
    error_retry_seconds: int = Field(default=300, ge=30, le=86400)
    # 3B-3: unknown titles of a lot. Provider requests per run and per listing, and
    # how long a lot title answer (found, not found or ambiguous) is reused.
    # ROB-3: 150 per run (P-2: three lot searches gave ~200 candidate titles) and 25 per
    # listing (lots of 20-24 games). Ceilings: 300 per run (about 3-4 minutes of IGDB
    # at its spacing of 0.3 s plus latency) and 50 per listing.
    lot_titles_per_run: int = Field(default=150, ge=1, le=300)
    lot_titles_per_listing: int = Field(default=25, ge=1, le=50)
    lot_title_ttl_seconds: int = Field(default=604800, ge=60, le=31536000)
    # 3B-5: this many different IGDB games named exactly the title make it generic.
    lot_title_generic_threshold: int = Field(default=3, ge=2, le=50)

    @model_validator(mode="after")
    def _validate_lot_title_budgets(self) -> Self:
        if self.lot_titles_per_listing > self.lot_titles_per_run:
            raise ValueError("lot_titles_per_listing must not exceed lot_titles_per_run")
        return self


class AppConfig(_StrictFrozenConfigModel):
    """Complete immutable configuration snapshot for one future CLI run."""

    wallapop: WallapopConfig
    location: LocationConfig
    search: SearchConfig
    economics: EconomicsConfig
    pricing: PricingConfig = Field(default_factory=PricingConfig)
    output: OutputConfig = Field(default_factory=OutputConfig)
    persistence: PersistenceConfig = Field(default_factory=PersistenceConfig)
    metadata: MetadataConfig = Field(default_factory=MetadataConfig)
    safety: SafetyConfig

    @model_validator(mode="after")
    def _validate_operational_constraints(self) -> Self:
        if not self.persistence.seed_catalog and not self.persistence.enabled:
            raise ValueError("seed_catalog=false requires persistence.enabled=true")
        if self.metadata.enabled and not self.persistence.enabled:
            raise ValueError("metadata requires persistence.enabled=true")
        if (
            self.persistence.enabled
            and self.output.json_path is not None
            and self.persistence.database_path == self.output.json_path
        ):
            raise ValueError("persistence.database_path and output.json_path must differ")
        if max(len(self.search.targets), len(self.search.discovery_platforms)) > self.safety.max_targets:
            raise ValueError("search targets exceed safety.max_targets")
        if self.pricing.method == "undercut_cheapest":
            # 7-1: no double discount, the undercut already goes inside the rule.
            discounted = [
                currency.currency
                for currency in self.economics.currencies
                if currency.quick_sale_discount_per_item != 0
            ]
            if discounted:
                raise ValueError(
                    "con method = 'undercut_cheapest' la rebaja por venta rapida "
                    "(quick_sale_discount_per_item) debe ser \"0.00\": la rebaja ya va en "
                    f"la regla (monedas con rebaja: {', '.join(discounted)})"
                )
        if not self.output.terminal and self.output.json_path is None:
            raise ValueError(
                "at least one output must be enabled: terminal or json_path"
            )
        return self
