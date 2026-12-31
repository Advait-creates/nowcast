"""Stationarity transforms used before alignment and modeling.

`log_diff` is stored in percent (100 * Δ log) so it is comparable to published
monthly growth rates. `pca` is the compounded annualized growth rate used for
GDP: 100 * ((x_t / x_{t-1}) ** periods_per_year - 1).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from nowcast.exceptions import PipelineError
from nowcast.models import Frequency, Transform

PERIODS_PER_YEAR: dict[str, float] = {
    "daily": 365.0,
    "weekly": 52.0,
    "biweekly": 26.0,
    "monthly": 12.0,
    "quarterly": 4.0,
    "annual": 1.0,
}


def _require_columns(frame: pd.DataFrame) -> pd.DataFrame:
    if "date" not in frame.columns or "value" not in frame.columns:
        raise PipelineError("Transform input must include date and value columns")
    out = frame.loc[:, ["date", "value"]].copy()
    out["date"] = pd.to_datetime(out["date"])
    out["value"] = pd.to_numeric(out["value"], errors="coerce")
    return out.sort_values("date").drop_duplicates("date").reset_index(drop=True)


def _positive_log(values: pd.Series) -> pd.Series:
    logged = pd.Series(np.nan, index=values.index, dtype="float64")
    positive = values > 0
    logged.loc[positive] = np.log(values.loc[positive].astype("float64"))
    return logged


def apply_transform(
    frame: pd.DataFrame,
    transform: Transform | str,
    frequency: Frequency | str,
) -> pd.DataFrame:
    """Apply a catalog transform at the series' native frequency.

    Missing inputs stay missing. The first observation of a difference or
    growth transform is NaN because there is no prior period.
    """
    data = _require_columns(frame)
    values = data["value"]
    name = str(transform).lower()

    if name == "level":
        transformed = values.astype("float64")
    elif name == "diff":
        transformed = values.diff()
    elif name == "log":
        transformed = _positive_log(values)
    elif name == "log_diff":
        transformed = 100.0 * _positive_log(values).diff()
    elif name == "pch":
        previous = values.shift(1)
        transformed = 100.0 * (values / previous - 1.0)
        transformed = transformed.where(previous != 0)
    elif name == "pca":
        periods = PERIODS_PER_YEAR.get(str(frequency).lower())
        if periods is None:
            raise PipelineError(f"Cannot annualize unknown frequency {frequency!r}")
        previous = values.shift(1)
        ratio = values / previous
        transformed = 100.0 * (ratio.pow(periods) - 1.0)
        transformed = transformed.where((previous > 0) & (values > 0))
    else:
        raise PipelineError(f"Unknown transform {transform!r}")

    data["transformed"] = transformed.astype("float64")
    return data
