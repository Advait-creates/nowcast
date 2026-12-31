"""Mixed-frequency alignment onto a monthly or quarterly calendar.

FRED stamps monthly observations on the first of the month and quarterly
observations on the first of the quarter. Aggregation therefore uses
month-start (`MS`) and quarter-start (`QS`) bins so the aligned index matches
the official GDP and CPI calendars.
"""

from __future__ import annotations

import pandas as pd

from nowcast.exceptions import PipelineError
from nowcast.features.transforms import apply_transform
from nowcast.models import SeriesSpec

TARGET_RULE = {
    "monthly": "MS",
    "quarterly": "QS",
}

EXPECTED_OBS = {
    ("weekly", "monthly"): 4,
    ("biweekly", "monthly"): 2,
    ("daily", "monthly"): 15,
    ("monthly", "quarterly"): 3,
    ("weekly", "quarterly"): 12,
    ("daily", "quarterly"): 45,
    ("biweekly", "quarterly"): 6,
}


def prepare_native(frame: pd.DataFrame, spec: SeriesSpec) -> pd.DataFrame:
    """Transform a raw FRED frame at its native frequency."""
    transformed = apply_transform(frame, spec.transform, spec.frequency)
    transformed["series_id"] = spec.id
    transformed["frequency"] = spec.frequency
    return transformed


def _rule_for(frequency: str) -> str:
    try:
        return TARGET_RULE[frequency]
    except KeyError as exc:
        raise PipelineError(
            f"Alignment target must be monthly or quarterly, not {frequency!r}"
        ) from exc


def aggregate_series(
    frame: pd.DataFrame,
    source_frequency: str,
    target_frequency: str,
    value_col: str = "transformed",
    method: str = "mean",
) -> pd.DataFrame:
    """Aggregate a native-frequency series onto a coarser calendar.

    Incomplete periods are kept: a quarter with only January and February
    still gets the mean of those two months, plus coverage flags the ragged
    edge code can read.
    """
    if source_frequency == target_frequency:
        out = frame.loc[:, ["date", value_col]].copy()
        out = out.rename(columns={value_col: "value"})
        out["n_obs"] = out["value"].notna().astype(int)
        out["expected_obs"] = 1
        out["complete"] = out["value"].notna()
        return out.reset_index(drop=True)

    if method != "mean":
        raise PipelineError(f"Unsupported aggregation method {method!r}")

    source = source_frequency.lower()
    target = target_frequency.lower()
    working = frame.loc[:, ["date", value_col]].copy()
    working["date"] = pd.to_datetime(working["date"])
    working = working.sort_values("date").set_index("date")

    if source in {"quarterly", "annual"} and target == "monthly":
        # Keep the official print on the period-start month; do not interpolate.
        stamped = working[value_col].copy()
        start = stamped.index.min().to_period("M").to_timestamp()
        end = stamped.index.max().to_period("M").to_timestamp()
        monthly_index = pd.date_range(start, end, freq="MS")
        values = stamped.reindex(monthly_index)
        out = pd.DataFrame(
            {
                "date": monthly_index,
                "value": values.to_numpy(),
                "n_obs": values.notna().astype(int).to_numpy(),
                "expected_obs": 1,
            }
        )
        out["complete"] = out["n_obs"] > 0
        return out.reset_index(drop=True)

    # Daily/weekly series first land on a monthly calendar, then quarters.
    if source in {"daily", "weekly", "biweekly"} and target == "quarterly":
        monthly = aggregate_series(
            working.reset_index().rename(columns={value_col: "transformed"}),
            source,
            "monthly",
            value_col="transformed",
        )
        return aggregate_series(
            monthly.rename(columns={"value": "transformed"}),
            "monthly",
            "quarterly",
            value_col="transformed",
        )

    rule = _rule_for(target)
    grouped = working[value_col].resample(rule)
    values = grouped.mean()
    counts = grouped.count()
    expected = EXPECTED_OBS.get((source, target), 1)

    out = pd.DataFrame(
        {
            "date": values.index,
            "value": values.to_numpy(),
            "n_obs": counts.to_numpy(),
            "expected_obs": expected,
        }
    )
    out["complete"] = out["n_obs"] >= expected
    # Drop bins that exist only because resample filled the calendar with NaNs
    # before the series started or after it ended, but keep interior gaps.
    if out["n_obs"].eq(0).all():
        return out.iloc[0:0]
    first = out.index[out["n_obs"] > 0].min()
    last = out.index[out["n_obs"] > 0].max()
    return out.loc[first:last].reset_index(drop=True)


def align_prepared(
    native: pd.DataFrame,
    spec: SeriesSpec,
    target_frequency: str,
) -> pd.DataFrame:
    """Align an already transformed native series to the target frequency."""
    aligned = aggregate_series(native, spec.frequency, target_frequency)
    aligned["series_id"] = spec.id
    aligned["frequency"] = target_frequency
    return aligned
