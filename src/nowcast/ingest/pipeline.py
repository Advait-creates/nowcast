"""High-level ingest: catalog → download → cache."""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime

import pandas as pd

from nowcast.exceptions import FredError
from nowcast.ingest.cache import SeriesCache
from nowcast.ingest.fred import FredClient
from nowcast.models import FetchResult, SeriesSpec

logger = logging.getLogger(__name__)


def _date_or_none(value: object) -> date | None:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    ts = pd.to_datetime(value, errors="coerce")
    if pd.isna(ts):
        return None
    return ts.date()


def ingest_series(
    spec: SeriesSpec,
    client: FredClient,
    cache: SeriesCache,
    *,
    force: bool = False,
    vintage_date: date | str | None = None,
    observation_start: date | str | None = None,
    observation_end: date | str | None = None,
) -> tuple[pd.DataFrame, FetchResult]:
    """Fetch one series, using a fresh cache hit when available."""
    vintage = vintage_date
    if not force and cache.is_fresh(spec.id, vintage):
        frame = cache.read(spec.id, vintage)
        if frame is not None:
            row = cache.last_success(spec.id, vintage)
            fetched_at = (
                datetime.fromisoformat(row["fetched_at"])
                if row is not None
                else datetime.now(UTC)
            )
            result = FetchResult(
                series_id=spec.id,
                source=str(row["source"]) if row is not None else "cache",
                n_obs=int(len(frame)),
                observation_start=(
                    _date_or_none(frame["date"].min()) if not frame.empty else None
                ),
                observation_end=(
                    _date_or_none(frame["date"].max()) if not frame.empty else None
                ),
                vintage_date=_date_or_none(vintage) if vintage else None,
                from_cache=True,
                fetched_at=fetched_at,
                cache_path=str(cache.parquet_path(spec.id, vintage)),
                missing_values=(
                    int(frame["value"].isna().sum()) if not frame.empty else 0
                ),
            )
            return frame, result

    source_guess = (
        "fred_api" if client.uses_api else ("alfred_csv" if vintage else "fred_csv")
    )
    try:
        frame = client.fetch_observations(
            spec.id,
            observation_start=observation_start,
            observation_end=observation_end,
            vintage_date=vintage,
        )
    except FredError as exc:
        cache.log_error(spec.id, source_guess, str(exc), vintage)
        raise

    source = str(frame.attrs.get("source", source_guess))
    fetched_at = datetime.now(UTC)
    path = cache.write(
        spec.id, frame, source=source, vintage_date=vintage, fetched_at=fetched_at
    )
    result = FetchResult(
        series_id=spec.id,
        source=source,
        n_obs=int(len(frame)),
        observation_start=(
            _date_or_none(frame["date"].min()) if not frame.empty else None
        ),
        observation_end=_date_or_none(frame["date"].max()) if not frame.empty else None,
        vintage_date=_date_or_none(vintage) if vintage else None,
        from_cache=False,
        fetched_at=fetched_at,
        cache_path=str(path),
        missing_values=int(frame["value"].isna().sum()) if not frame.empty else 0,
    )
    logger.info(
        "Fetched %s (%s obs, source=%s, cache=%s)",
        spec.id,
        result.n_obs,
        result.source,
        result.from_cache,
    )
    return frame, result


def ingest_catalog(
    specs: list[SeriesSpec],
    client: FredClient,
    cache: SeriesCache,
    *,
    force: bool = False,
    vintage_date: date | str | None = None,
    series_ids: list[str] | None = None,
) -> list[FetchResult]:
    """Ingest every catalog series, or a requested subset."""
    wanted = {item.upper() for item in series_ids} if series_ids else None
    results: list[FetchResult] = []
    for spec in specs:
        if wanted is not None and spec.id not in wanted:
            continue
        _, result = ingest_series(
            spec,
            client,
            cache,
            force=force,
            vintage_date=vintage_date,
        )
        results.append(result)
    if wanted is not None:
        found = {item.series_id for item in results}
        missing = sorted(wanted - found)
        if missing:
            raise FredError(f"Unknown series id(s): {', '.join(missing)}")
    return results
