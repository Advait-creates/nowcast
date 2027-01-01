"""End-to-end GDP nowcast from the real-time panel."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import pandas as pd

from nowcast.estimate.bridge import GDP_TARGET, BridgeResult, fit_bridge
from nowcast.estimate.dfm import DFMResult, fit_dfm
from nowcast.exceptions import ModelError
from nowcast.features.panel import build_panel
from nowcast.features.vintages import assert_no_lookahead
from nowcast.ingest.cache import SeriesCache
from nowcast.ingest.fred import FredClient
from nowcast.models import SeriesSpec


@dataclass
class GDPNowcast:
    """Bridge and/or DFM nowcasts for one as-of date."""

    as_of: date
    target_quarter: pd.Timestamp
    bridge: BridgeResult | None
    dfm: DFMResult | None
    last_released_gdp: float | None
    last_released_quarter: pd.Timestamp | None


def run_gdp_nowcast(
    specs: list[SeriesSpec],
    cache: SeriesCache,
    as_of: date,
    *,
    client: FredClient | None = None,
    model: str = "both",
    today: date | None = None,
    dfm_maxiter: int = 200,
    series_ids: list[str] | None = None,
) -> GDPNowcast:
    """Build real-time panels and estimate the requested GDP models."""
    quarterly = build_panel(
        specs,
        cache,
        as_of,
        client=client,
        target_frequency="quarterly",
        used_for="gdp",
        today=today,
        series_ids=series_ids,
    )
    monthly = build_panel(
        specs,
        cache,
        as_of,
        client=client,
        target_frequency="monthly",
        used_for="gdp",
        today=today,
        series_ids=series_ids,
    )
    assert_no_lookahead(quarterly.transformed, as_of)
    assert_no_lookahead(monthly.transformed, as_of)

    if GDP_TARGET not in quarterly.transformed.columns:
        raise ModelError(f"Quarterly panel is missing {GDP_TARGET}")

    gdp = quarterly.transformed.set_index("date")[GDP_TARGET]
    released = gdp.dropna()
    last_quarter = pd.Timestamp(released.index.max()) if not released.empty else None
    last_value = float(released.iloc[-1]) if not released.empty else None

    bridge_result = None
    dfm_result = None
    wanted = model.lower()
    if wanted in {"bridge", "both"}:
        bridge_result = fit_bridge(quarterly.transformed, as_of=pd.Timestamp(as_of))
    if wanted in {"dfm", "both"}:
        dfm_result = fit_dfm(
            monthly.transformed,
            gdp,
            as_of=pd.Timestamp(as_of),
            maxiter=dfm_maxiter,
        )

    target_quarter = (
        bridge_result.target_quarter
        if bridge_result is not None
        else dfm_result.target_quarter if dfm_result is not None else None
    )
    if target_quarter is None:
        raise ModelError("No GDP model was requested")

    return GDPNowcast(
        as_of=as_of,
        target_quarter=target_quarter,
        bridge=bridge_result,
        dfm=dfm_result,
        last_released_gdp=last_value,
        last_released_quarter=last_quarter,
    )
