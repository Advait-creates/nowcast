"""Tests for mixed-frequency alignment."""

from __future__ import annotations

import pandas as pd
import pytest

from nowcast.features.align import aggregate_series, align_prepared, prepare_native
from nowcast.models import SeriesSpec


def _spec(**overrides: object) -> SeriesSpec:
    payload = {
        "id": "PAYEMS",
        "name": "Payrolls",
        "frequency": "monthly",
        "units": "thousands",
        "transform": "level",
        "publication_lag_days": 7,
        "category": "labor",
        "seasonal_adjustment": "sa",
        "source": "BLS",
        "used_for": ("gdp",),
    }
    payload.update(overrides)
    return SeriesSpec(**payload)  # type: ignore[arg-type]


def test_monthly_to_quarterly_mean() -> None:
    frame = pd.DataFrame(
        {
            "date": pd.to_datetime(
                ["2020-01-01", "2020-02-01", "2020-03-01", "2020-04-01"]
            ),
            "transformed": [1.0, 2.0, 3.0, 4.0],
        }
    )
    aligned = aggregate_series(frame, "monthly", "quarterly")
    q1 = aligned.loc[aligned["date"] == "2020-01-01"].iloc[0]
    q2 = aligned.loc[aligned["date"] == "2020-04-01"].iloc[0]
    assert q1["value"] == pytest.approx(2.0)
    assert bool(q1["complete"]) is True
    assert q1["n_obs"] == 3
    assert q2["value"] == pytest.approx(4.0)
    assert bool(q2["complete"]) is False
    assert q2["n_obs"] == 1


def test_weekly_to_monthly_mean() -> None:
    frame = pd.DataFrame(
        {
            "date": pd.to_datetime(
                ["2020-01-04", "2020-01-11", "2020-01-18", "2020-01-25", "2020-02-01"]
            ),
            "transformed": [10.0, 20.0, 30.0, 40.0, 50.0],
        }
    )
    aligned = aggregate_series(frame, "weekly", "monthly")
    january = aligned.loc[aligned["date"] == "2020-01-01"].iloc[0]
    assert january["value"] == pytest.approx(25.0)
    assert january["n_obs"] == 4


def test_quarterly_to_monthly_stamps_quarter_start() -> None:
    frame = pd.DataFrame(
        {
            "date": pd.to_datetime(["2020-01-01", "2020-04-01"]),
            "transformed": [2.1, -5.0],
        }
    )
    aligned = aggregate_series(frame, "quarterly", "monthly")
    january = aligned.loc[aligned["date"] == "2020-01-01", "value"].iloc[0]
    february = aligned.loc[aligned["date"] == "2020-02-01", "value"].iloc[0]
    april = aligned.loc[aligned["date"] == "2020-04-01", "value"].iloc[0]
    assert january == pytest.approx(2.1)
    assert pd.isna(february)
    assert april == pytest.approx(-5.0)


def test_prepare_and_align_payrolls() -> None:
    raw = pd.DataFrame(
        {
            "date": pd.to_datetime(["2020-01-01", "2020-02-01", "2020-03-01"]),
            "value": [100.0, 110.0, 121.0],
        }
    )
    spec = _spec(transform="log_diff")
    native = prepare_native(raw, spec)
    aligned = align_prepared(native, spec, "quarterly")
    assert aligned.loc[0, "date"] == pd.Timestamp("2020-01-01")
    # January growth is missing, so Q1 mean uses February and March only.
    assert aligned.loc[0, "n_obs"] == 2
    assert bool(aligned.loc[0, "complete"]) is False
