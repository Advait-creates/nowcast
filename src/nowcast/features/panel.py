"""Assemble mixed-frequency, ragged-edge panels for later models."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

import pandas as pd

from nowcast.catalog import catalog_by_id
from nowcast.features.ragged import ragged_edge_table
from nowcast.features.standardize import expanding_zscore_frame
from nowcast.features.vintages import (
    assert_no_lookahead,
    build_vintage_snapshot,
    resolve_vintage_date,
)
from nowcast.ingest.cache import SeriesCache
from nowcast.ingest.fred import FredClient
from nowcast.models import SeriesSpec


@dataclass
class PanelResult:
    """Model-ready panel plus the ragged-edge summary that produced it."""

    as_of: date
    target_frequency: str
    vintage_date: date | None
    transformed: pd.DataFrame
    standardized: pd.DataFrame
    coverage: pd.DataFrame


def _wide(snapshot: dict[str, pd.DataFrame]) -> pd.DataFrame:
    columns: list[pd.Series] = []
    for series_id, frame in snapshot.items():
        series = frame.set_index("date")["value"].rename(series_id)
        columns.append(series)
    if not columns:
        return pd.DataFrame(columns=["date"])
    wide = pd.concat(columns, axis=1).sort_index()
    wide.index.name = "date"
    return wide.reset_index()


def build_panel(
    specs: list[SeriesSpec],
    cache: SeriesCache,
    as_of: date,
    *,
    client: FredClient | None = None,
    target_frequency: str = "quarterly",
    used_for: str | None = None,
    series_ids: list[str] | None = None,
    min_periods: int = 24,
    today: date | None = None,
) -> PanelResult:
    """Build a transformed and standardized panel as of one date."""
    selected = specs
    if used_for:
        needle = used_for.lower()
        gdp_targets = {"GDPC1", "A191RL1Q225SBEA"}
        inflation_targets = {"CPIAUCSL", "PCEPI"}
        selected = [
            spec
            for spec in selected
            if needle in spec.used_for
            or "both" in spec.used_for
            or (needle == "gdp" and spec.id in gdp_targets)
            or (needle == "inflation" and spec.id in inflation_targets)
        ]
    snapshot = build_vintage_snapshot(
        selected,
        cache,
        as_of,
        client=client,
        target_frequency=target_frequency,
        today=today,
        series_ids=series_ids,
    )
    transformed = _wide(snapshot)
    if not transformed.empty:
        assert_no_lookahead(transformed, as_of)
    standardized = expanding_zscore_frame(
        transformed, min_periods=min_periods, skip=("date",)
    )
    coverage = ragged_edge_table(snapshot, catalog_by_id(selected), as_of)
    return PanelResult(
        as_of=as_of,
        target_frequency=target_frequency,
        vintage_date=resolve_vintage_date(as_of, today=today),
        transformed=transformed,
        standardized=standardized,
        coverage=coverage,
    )


def write_panel(result: PanelResult, cache_dir: Path) -> Path:
    """Persist a panel under `data/cache/panels/` for later modeling days."""
    folder = Path(cache_dir) / "panels"
    folder.mkdir(parents=True, exist_ok=True)
    stamp = result.as_of.isoformat()
    vintage = result.vintage_date.isoformat() if result.vintage_date else "current"
    path = folder / f"{result.target_frequency}_{stamp}_{vintage}.parquet"
    result.transformed.to_parquet(path, index=False)
    return path
