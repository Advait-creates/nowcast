"""Tests for the GDP bridge-equation baseline."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from nowcast.estimate.bridge import fit_bridge, unpublished_quarter
from nowcast.exceptions import ModelError


def _panel(n: int = 40, seed: int = 1) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    dates = pd.date_range("2000-01-01", periods=n, freq="QS")
    payems = rng.normal(0.2, 0.3, size=n)
    indpro = rng.normal(0.1, 0.4, size=n)
    gdp = 1.0 + 2.0 * payems + 1.0 * indpro + rng.normal(0, 0.15, size=n)
    gdp[-1] = np.nan
    return pd.DataFrame(
        {
            "date": dates,
            "A191RL1Q225SBEA": gdp,
            "PAYEMS": payems,
            "INDPRO": indpro,
        }
    )


def test_unpublished_quarter_is_after_last_print() -> None:
    panel = _panel()
    gdp = panel.set_index("date")["A191RL1Q225SBEA"]
    target = unpublished_quarter(gdp)
    assert target == panel["date"].iloc[-1]


def test_bridge_recovers_linear_relationship() -> None:
    result = fit_bridge(_panel(), min_train=20)
    assert result.n_train >= 20
    assert result.r_squared > 0.8
    assert "PAYEMS" in result.predictors
    assert "INDPRO" in result.predictors
    assert np.isfinite(result.nowcast)
    # Last quarter predictors are known, so the nowcast should be near the DGP.
    last = _panel().iloc[-1]
    expected = 1.0 + 2.0 * last["PAYEMS"] + 1.0 * last["INDPRO"]
    assert result.nowcast == pytest.approx(expected, abs=0.6)


def test_bridge_training_stops_before_nowcast_quarter() -> None:
    panel = _panel()
    result = fit_bridge(panel, min_train=20)
    assert result.target_quarter == panel["date"].iloc[-1]
    assert result.fitted.index.max() < result.target_quarter


def test_bridge_ignores_a_future_gdp_print() -> None:
    panel = _panel()
    future = panel.iloc[[-1]].copy()
    future["date"] = future["date"] + pd.offsets.QuarterBegin(startingMonth=1)
    future["A191RL1Q225SBEA"] = 99.0
    leaked = pd.concat([panel, future], ignore_index=True)
    as_of = panel["date"].iloc[-1]
    clean = fit_bridge(panel, min_train=20, as_of=as_of)
    dirty = fit_bridge(leaked, min_train=20, as_of=as_of)
    assert clean.target_quarter == dirty.target_quarter
    assert clean.nowcast == pytest.approx(dirty.nowcast)
    assert dirty.fitted.index.max() < dirty.target_quarter


def test_bridge_requires_target() -> None:
    panel = _panel().drop(columns=["A191RL1Q225SBEA"])
    with pytest.raises(ModelError, match="missing GDP target"):
        fit_bridge(panel)
