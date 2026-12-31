"""Tests for ragged-edge masks and look-ahead-safe standardization."""

from __future__ import annotations

from datetime import date

import pandas as pd
import pytest

from nowcast.features.ragged import apply_as_of_mask, period_end, ragged_edge_table
from nowcast.features.standardize import expanding_zscore
from nowcast.models import SeriesSpec


def _unrate_spec() -> SeriesSpec:
    return SeriesSpec(
        id="UNRATE",
        name="Unemployment",
        frequency="monthly",
        units="percent",
        transform="diff",
        publication_lag_days=7,
        category="labor",
        seasonal_adjustment="sa",
        source="BLS",
        used_for=("gdp",),
    )


def test_period_end_monthly() -> None:
    assert period_end(pd.Timestamp("2020-03-01"), "monthly") == pd.Timestamp(
        "2020-03-31"
    )


def test_publication_lag_hides_unreleased_month() -> None:
    spec = _unrate_spec()
    frame = pd.DataFrame(
        {
            "date": pd.to_datetime(["2020-02-01", "2020-03-01"]),
            "value": [3.5, 4.4],
            "transformed": [0.0, 0.9],
        }
    )
    # March ends on the 31st; a 7-day lag means the print is not assumed
    # available until April 7. On April 3 the lag mask must hide March.
    masked = apply_as_of_mask(frame, spec, date(2020, 4, 3), use_publication_lag=True)
    assert masked.loc[0, "value"] == pytest.approx(3.5)
    assert pd.isna(masked.loc[1, "value"])
    assert bool(masked.loc[1, "available"]) is False


def test_vintage_mode_trusts_snapshot_dates() -> None:
    spec = _unrate_spec()
    frame = pd.DataFrame(
        {
            "date": pd.to_datetime(["2020-03-01", "2020-04-01"]),
            "value": [4.4, 14.7],
            "transformed": [0.9, 10.3],
        }
    )
    # March was released on April 3, so a true vintage may include it.
    released = apply_as_of_mask(
        frame, spec, date(2020, 4, 3), use_publication_lag=False
    )
    assert released.loc[0, "value"] == pytest.approx(4.4)
    # April 1 is not after April 3, so vintage mode trusts ALFRED for April.
    # A period that has not started yet is still blocked.
    unstarted = apply_as_of_mask(
        frame, spec, date(2020, 3, 20), use_publication_lag=False
    )
    assert pd.isna(unstarted.loc[1, "value"])


def test_expanding_zscore_ignores_the_future() -> None:
    history = pd.Series([1.0, 2.0, 3.0, 4.0, 5.0, 6.0])
    shocked = history.copy()
    shocked.iloc[-1] = 100.0
    z_hist = expanding_zscore(history, min_periods=3)
    z_shock = expanding_zscore(shocked, min_periods=3)
    pd.testing.assert_series_equal(z_hist.iloc[:-1], z_shock.iloc[:-1])
    assert z_hist.iloc[-1] != pytest.approx(z_shock.iloc[-1])


def test_ragged_edge_table_reports_last_available() -> None:
    spec = _unrate_spec()
    frame = pd.DataFrame(
        {
            "date": pd.to_datetime(["2020-02-01", "2020-03-01"]),
            "value": [3.5, pd.NA],
            "available": [True, False],
        }
    )
    table = ragged_edge_table({"UNRATE": frame}, {"UNRATE": spec}, date(2020, 4, 3))
    assert table.loc[0, "last_observation"] == date(2020, 2, 1)
    assert table.loc[0, "n_available"] == 1
