"""Ragged-edge handling for mixed-frequency macro data.

At any as-of date some series have printed the latest month and others have
not. When a true ALFRED vintage is available, that snapshot is the source of
truth. Publication lags are the fallback approximation when only the current
FRED print is on hand.
"""

from __future__ import annotations

from datetime import date

import pandas as pd

from nowcast.models import SeriesSpec


def period_end(observation_date: pd.Timestamp | date, frequency: str) -> pd.Timestamp:
    """Return the last calendar day of the observation's reference period."""
    stamp = pd.Timestamp(observation_date)
    freq = frequency.lower()
    if freq == "monthly":
        return stamp + pd.offsets.MonthEnd(0)
    if freq == "quarterly":
        return stamp + pd.offsets.QuarterEnd(0)
    if freq == "annual":
        return stamp + pd.offsets.YearEnd(0)
    # Daily and weekly FRED stamps are already the reference date / week-end.
    return stamp.normalize()


def release_date(
    observation_date: pd.Timestamp | date,
    spec: SeriesSpec,
) -> pd.Timestamp:
    """Approximate first-print date: period end plus the catalog lag."""
    return period_end(observation_date, spec.frequency) + pd.Timedelta(
        days=spec.publication_lag_days
    )


def apply_as_of_mask(
    frame: pd.DataFrame,
    spec: SeriesSpec,
    as_of: date,
    *,
    use_publication_lag: bool,
    value_columns: tuple[str, ...] = ("value", "transformed"),
) -> pd.DataFrame:
    """Hide observations that would not have been known on `as_of`.

    Vintage snapshots should pass `use_publication_lag=False` and only drop
    observation dates after `as_of`. Current FRED prints should pass True so
    a historical as-of date cannot see later releases.
    """
    out = frame.copy()
    out["date"] = pd.to_datetime(out["date"])
    as_of_ts = pd.Timestamp(as_of)
    # FRED monthly/quarterly stamps are period starts, so a row dated April 1
    # is already "before" an April 3 as-of date even though April is unfinished.
    # The hard guard is therefore: the reference period cannot start after as_of.
    unknown = out["date"] > as_of_ts
    if use_publication_lag:
        released = out["date"].map(lambda stamp: release_date(stamp, spec))
        unknown = unknown | (released > as_of_ts)
    for column in value_columns:
        if column in out.columns:
            out.loc[unknown, column] = pd.NA
    out["available"] = ~unknown
    return out


def ragged_edge_table(
    series_frames: dict[str, pd.DataFrame],
    specs: dict[str, SeriesSpec],
    as_of: date,
) -> pd.DataFrame:
    """Summarize the last available observation of each series as of `as_of`."""
    rows: list[dict[str, object]] = []
    for series_id, frame in series_frames.items():
        spec = specs[series_id]
        if "available" in frame.columns:
            available = frame.loc[frame["available"] & frame["value"].notna()]
        else:
            available = frame.loc[frame["value"].notna()]
        last = available["date"].max() if not available.empty else pd.NaT
        rows.append(
            {
                "series_id": series_id,
                "frequency": spec.frequency,
                "publication_lag_days": spec.publication_lag_days,
                "last_observation": (
                    None if pd.isna(last) else pd.Timestamp(last).date()
                ),
                "n_available": int(len(available)),
                "as_of": as_of,
            }
        )
    return pd.DataFrame(rows).sort_values("series_id").reset_index(drop=True)
