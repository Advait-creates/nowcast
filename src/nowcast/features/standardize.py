"""Look-ahead-safe standardization."""

from __future__ import annotations

import pandas as pd

from nowcast.exceptions import PipelineError


def expanding_zscore(series: pd.Series, min_periods: int = 24) -> pd.Series:
    """Z-score each point using only observations up to that point.

    Full-sample standardization would leak the future mean and variance into
    earlier nowcasts. An expanding window uses the history that existed at
    each date. The first `min_periods - 1` values stay missing.
    """
    if min_periods < 2:
        raise PipelineError("min_periods must be at least 2")
    values = pd.to_numeric(series, errors="coerce")
    mean = values.expanding(min_periods=min_periods).mean()
    std = values.expanding(min_periods=min_periods).std(ddof=1)
    zscore = (values - mean) / std
    return zscore.where(std > 0)


def expanding_zscore_frame(
    frame: pd.DataFrame,
    min_periods: int = 24,
    skip: tuple[str, ...] = ("date",),
) -> pd.DataFrame:
    """Apply expanding z-scores to every numeric column except `skip`."""
    out = frame.copy()
    for column in out.columns:
        if column in skip:
            continue
        out[column] = expanding_zscore(out[column], min_periods=min_periods)
    return out
