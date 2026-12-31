"""Real-time vintage snapshots and look-ahead guards."""

from __future__ import annotations

from datetime import date

import pandas as pd

from nowcast.exceptions import PipelineError
from nowcast.features.align import align_prepared, prepare_native
from nowcast.features.ragged import apply_as_of_mask
from nowcast.ingest.cache import SeriesCache
from nowcast.ingest.fred import FredClient
from nowcast.ingest.pipeline import ingest_series
from nowcast.models import SeriesSpec


def resolve_vintage_date(as_of: date | None, today: date | None = None) -> date | None:
    """Use a historical ALFRED vintage when `as_of` is before today."""
    if as_of is None:
        return None
    current = today or date.today()
    if as_of >= current:
        return None
    return as_of


def assert_no_lookahead(
    frame: pd.DataFrame,
    as_of: date,
    date_col: str = "date",
) -> None:
    """Raise if any observation period starts after the as-of / vintage date."""
    if frame.empty or date_col not in frame.columns:
        return
    dates = pd.to_datetime(frame[date_col])
    leaked = dates > pd.Timestamp(as_of)
    if bool(leaked.any()):
        first = dates.loc[leaked].min().date()
        raise PipelineError(
            f"Look-ahead leakage: observation {first} is after as-of {as_of}"
        )


def revision_table(
    earlier: pd.DataFrame,
    later: pd.DataFrame,
    value_col: str = "value",
) -> pd.DataFrame:
    """Compare two vintages on overlapping observation dates."""
    left = earlier.loc[:, ["date", value_col]].rename(columns={value_col: "earlier"})
    right = later.loc[:, ["date", value_col]].rename(columns={value_col: "later"})
    left["date"] = pd.to_datetime(left["date"])
    right["date"] = pd.to_datetime(right["date"])
    merged = left.merge(right, on="date", how="inner")
    merged["revised"] = merged["earlier"] != merged["later"]
    both_missing = merged["earlier"].isna() & merged["later"].isna()
    merged.loc[both_missing, "revised"] = False
    return merged


def load_series_as_of(
    spec: SeriesSpec,
    cache: SeriesCache,
    client: FredClient | None,
    as_of: date,
    *,
    today: date | None = None,
) -> tuple[pd.DataFrame, bool]:
    """Load one series as it could have been known on `as_of`.

    Returns the raw frame and whether a true ALFRED vintage was used.
    Historical as-of dates request `vintage_date=as_of`, which works without
    an API key via ALFRED CSV. Current dates use the latest FRED print.
    """
    vintage = resolve_vintage_date(as_of, today=today)
    frame = cache.read(spec.id, vintage)
    if frame is None:
        if client is None:
            raise PipelineError(
                f"{spec.id} is not cached for vintage {vintage or 'current'}"
            )
        frame, _ = ingest_series(spec, client, cache, vintage_date=vintage)
    used_vintage = vintage is not None
    return frame, used_vintage


def build_vintage_snapshot(
    specs: list[SeriesSpec],
    cache: SeriesCache,
    as_of: date,
    *,
    client: FredClient | None = None,
    target_frequency: str = "quarterly",
    today: date | None = None,
    series_ids: list[str] | None = None,
) -> dict[str, pd.DataFrame]:
    """Build transformed, aligned series as of one real-time date."""
    wanted = {item.upper() for item in series_ids} if series_ids else None
    snapshot: dict[str, pd.DataFrame] = {}
    for spec in specs:
        if wanted is not None and spec.id not in wanted:
            continue
        raw, used_vintage = load_series_as_of(spec, cache, client, as_of, today=today)
        # Vintage files can still contain a date stamp after as_of if a source
        # mislabels the period; drop those before any transform.
        raw = raw.loc[pd.to_datetime(raw["date"]) <= pd.Timestamp(as_of)].copy()
        assert_no_lookahead(raw, as_of)
        native = prepare_native(raw, spec)
        masked = apply_as_of_mask(
            native,
            spec,
            as_of,
            use_publication_lag=not used_vintage,
        )
        aligned = align_prepared(masked, spec, target_frequency)
        aligned = apply_as_of_mask(
            aligned,
            spec,
            as_of,
            use_publication_lag=not used_vintage,
            value_columns=("value",),
        )
        snapshot[spec.id] = aligned
    return snapshot


def build_native_snapshot(
    specs: list[SeriesSpec],
    cache: SeriesCache,
    as_of: date,
    *,
    client: FredClient | None = None,
    today: date | None = None,
    series_ids: list[str] | None = None,
) -> dict[str, pd.DataFrame]:
    """Transform each series at its native frequency as of `as_of`."""
    wanted = {item.upper() for item in series_ids} if series_ids else None
    snapshot: dict[str, pd.DataFrame] = {}
    for spec in specs:
        if wanted is not None and spec.id not in wanted:
            continue
        raw, used_vintage = load_series_as_of(spec, cache, client, as_of, today=today)
        raw = raw.loc[pd.to_datetime(raw["date"]) <= pd.Timestamp(as_of)].copy()
        assert_no_lookahead(raw, as_of)
        native = prepare_native(raw, spec)
        snapshot[spec.id] = apply_as_of_mask(
            native,
            spec,
            as_of,
            use_publication_lag=not used_vintage,
        )
    return snapshot
