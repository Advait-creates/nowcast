"""Tests for the first DynamicFactorMQ GDP model."""

from __future__ import annotations

import numpy as np
import pandas as pd

from nowcast.estimate.dfm import fit_dfm


def _synthetic(seed: int = 0) -> tuple[pd.DataFrame, pd.Series]:
    rng = np.random.default_rng(seed)
    months = pd.date_range("2000-01-01", periods=120, freq="MS")
    factor = np.zeros(len(months))
    for t in range(1, len(months)):
        factor[t] = 0.6 * factor[t - 1] + rng.normal()
    monthly = pd.DataFrame(
        {
            "date": months,
            "PAYEMS": factor + rng.normal(scale=0.35, size=len(months)),
            "INDPRO": 0.8 * factor + rng.normal(scale=0.35, size=len(months)),
            "RSAFS": 0.7 * factor + rng.normal(scale=0.4, size=len(months)),
            "UNRATE": -0.5 * factor + rng.normal(scale=0.35, size=len(months)),
        }
    )
    quarterly_factor = monthly.set_index("date")["PAYEMS"].resample("QS").mean()
    gdp = (
        2.0
        + 1.4 * quarterly_factor
        + rng.normal(scale=0.25, size=len(quarterly_factor))
    )
    gdp.iloc[-1] = np.nan
    gdp.name = "A191RL1Q225SBEA"
    return monthly, gdp


def test_dfm_nowcasts_unpublished_quarter() -> None:
    monthly, gdp = _synthetic()
    result = fit_dfm(monthly, gdp, maxiter=80)
    assert result.target_quarter == gdp.index[-1]
    assert np.isfinite(result.nowcast)
    assert result.n_monthly == 4
    # The synthetic DGP centers GDP growth near 2 plus the factor.
    assert -5.0 < result.nowcast < 10.0


def test_dfm_ignores_a_future_gdp_print() -> None:
    monthly, gdp = _synthetic()
    leaked = gdp.copy()
    future_quarter = leaked.index[-1] + pd.offsets.QuarterBegin(startingMonth=1)
    leaked.loc[future_quarter] = 50.0
    as_of = monthly["date"].max()
    clean = fit_dfm(monthly, gdp, maxiter=80, as_of=as_of)
    dirty = fit_dfm(monthly, leaked, maxiter=80, as_of=as_of)
    assert clean.target_quarter == dirty.target_quarter
    assert abs(clean.nowcast) < 20
    assert abs(dirty.nowcast - 50.0) > 10
