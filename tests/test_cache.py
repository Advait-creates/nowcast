"""Tests for the parquet + SQLite cache."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pandas as pd

from nowcast.ingest.cache import SeriesCache


def _sample_frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "date": pd.to_datetime(["2024-01-01", "2024-02-01", "2024-03-01"]),
            "value": [3.7, 3.9, None],
        }
    )


def test_write_and_read_roundtrip(tmp_path: Path) -> None:
    cache = SeriesCache(tmp_path, ttl_hours=12)
    path = cache.write("UNRATE", _sample_frame(), source="fred_csv")
    assert path.is_file()
    loaded = cache.read("UNRATE")
    assert loaded is not None
    assert len(loaded) == 3
    assert loaded.loc[0, "value"] == 3.7
    assert pd.isna(loaded.loc[2, "value"])
    assert cache.is_fresh("UNRATE")
    summary = cache.summary()
    assert list(summary["series_id"]) == ["UNRATE"]
    assert int(summary.loc[0, "n_obs"]) == 3
    assert int(summary.loc[0, "missing_values"]) == 1


def test_vintage_files_are_separate(tmp_path: Path) -> None:
    cache = SeriesCache(tmp_path, ttl_hours=12)
    current = _sample_frame()
    vintage = current.iloc[:2].copy()
    cache.write("PAYEMS", current, source="fred_csv")
    cache.write("PAYEMS", vintage, source="alfred_csv", vintage_date="2020-04-03")
    loaded_vintage = cache.read("PAYEMS", vintage_date="2020-04-03")
    loaded_current = cache.read("PAYEMS")
    assert loaded_vintage is not None and loaded_current is not None
    assert len(loaded_vintage) == 2
    assert len(loaded_current) == 3
    assert cache.is_fresh("PAYEMS", vintage_date="2020-04-03")


def test_ttl_expiry(tmp_path: Path) -> None:
    cache = SeriesCache(tmp_path, ttl_hours=1)
    stale = datetime.now(UTC) - timedelta(hours=3)
    cache.write("INDPRO", _sample_frame(), source="fred_csv", fetched_at=stale)
    assert cache.read("INDPRO") is not None
    assert cache.is_fresh("INDPRO") is False


def test_missing_series_is_not_fresh(tmp_path: Path) -> None:
    cache = SeriesCache(tmp_path)
    assert cache.read("NOPE") is None
    assert cache.is_fresh("NOPE") is False


def test_error_log(tmp_path: Path) -> None:
    cache = SeriesCache(tmp_path)
    cache.log_error("BAD", "fred_csv", "HTTP 404")
    assert cache.last_success("BAD") is None
