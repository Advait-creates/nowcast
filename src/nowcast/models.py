"""Typed metadata and result objects shared across the package."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Literal

Frequency = Literal["daily", "weekly", "biweekly", "monthly", "quarterly", "annual"]
Transform = Literal["level", "diff", "log", "log_diff", "pch", "pca"]
SeasonalAdjustment = Literal["sa", "nsa", "saar", "unknown"]

VALID_FREQUENCIES: frozenset[str] = frozenset(
    {"daily", "weekly", "biweekly", "monthly", "quarterly", "annual"}
)
VALID_TRANSFORMS: frozenset[str] = frozenset(
    {"level", "diff", "log", "log_diff", "pch", "pca"}
)
VALID_SEASONAL: frozenset[str] = frozenset({"sa", "nsa", "saar", "unknown"})


@dataclass(frozen=True)
class SeriesSpec:
    """One macroeconomic series the nowcaster knows how to download.

    Transforms are recorded now and applied on Day 2. Publication lag is the
    typical number of days after the observation period ends until the first
    print is released; later pipeline stages use it to reason about the
    ragged edge of the data.
    """

    id: str
    name: str
    frequency: Frequency
    units: str
    transform: Transform
    publication_lag_days: int
    category: str
    seasonal_adjustment: SeasonalAdjustment
    source: str
    used_for: tuple[str, ...]
    notes: str = ""

    def __post_init__(self) -> None:
        if not self.id or not self.id.replace("_", "").isalnum():
            raise ValueError(f"Invalid series id: {self.id!r}")
        if self.frequency not in VALID_FREQUENCIES:
            raise ValueError(f"{self.id}: unknown frequency {self.frequency!r}")
        if self.transform not in VALID_TRANSFORMS:
            raise ValueError(f"{self.id}: unknown transform {self.transform!r}")
        if self.seasonal_adjustment not in VALID_SEASONAL:
            raise ValueError(
                f"{self.id}: unknown seasonal_adjustment {self.seasonal_adjustment!r}"
            )
        if self.publication_lag_days < 0:
            raise ValueError(f"{self.id}: publication_lag_days must be >= 0")
        if not self.used_for:
            raise ValueError(f"{self.id}: used_for must list at least one target")


@dataclass(frozen=True)
class FetchResult:
    """Outcome of downloading (or loading from cache) one series."""

    series_id: str
    source: str
    n_obs: int
    observation_start: date | None
    observation_end: date | None
    vintage_date: date | None
    from_cache: bool
    fetched_at: datetime
    cache_path: str
    missing_values: int = 0
    extra: dict[str, str] = field(default_factory=dict)
