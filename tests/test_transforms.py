"""Tests for stationarity transforms."""

from __future__ import annotations

import math

import pandas as pd
import pytest

from nowcast.exceptions import PipelineError
from nowcast.features.transforms import apply_transform


def _frame(values: list[float | None]) -> pd.DataFrame:
    dates = pd.date_range("2020-01-01", periods=len(values), freq="MS")
    return pd.DataFrame({"date": dates, "value": values})


def test_log_diff_is_percent_growth() -> None:
    frame = apply_transform(_frame([100.0, 110.0, 121.0]), "log_diff", "monthly")
    assert pd.isna(frame.loc[0, "transformed"])
    assert frame.loc[1, "transformed"] == pytest.approx(100.0 * math.log(1.1))
    assert frame.loc[2, "transformed"] == pytest.approx(100.0 * math.log(1.1))


def test_pca_quarterly_annualizes() -> None:
    # 1% quarterly growth annualizes to about 4.06%.
    frame = apply_transform(_frame([100.0, 101.0]), "pca", "quarterly")
    expected = 100.0 * ((101.0 / 100.0) ** 4 - 1.0)
    assert frame.loc[1, "transformed"] == pytest.approx(expected)


def test_diff_and_level() -> None:
    level = apply_transform(_frame([3.5, 3.7, 3.6]), "level", "monthly")
    diffed = apply_transform(_frame([3.5, 3.7, 3.6]), "diff", "monthly")
    assert list(level["transformed"]) == [3.5, 3.7, 3.6]
    assert pd.isna(diffed.loc[0, "transformed"])
    assert diffed.loc[1, "transformed"] == pytest.approx(0.2)
    assert diffed.loc[2, "transformed"] == pytest.approx(-0.1)


def test_missing_and_nonpositive_stay_missing() -> None:
    frame = apply_transform(_frame([100.0, None, 0.0, 5.0]), "log_diff", "monthly")
    assert frame["transformed"].isna().all()


def test_unknown_transform() -> None:
    with pytest.raises(PipelineError, match="Unknown transform"):
        apply_transform(_frame([1.0, 2.0]), "wavelet", "monthly")
