"""Tests for catalog ingest with a mocked FRED client."""

from __future__ import annotations

from pathlib import Path

import httpx
import respx

from nowcast.catalog import load_catalog
from nowcast.ingest.cache import SeriesCache
from nowcast.ingest.fred import FRED_CSV_URL, FredClient
from nowcast.ingest.pipeline import ingest_catalog, ingest_series


@respx.mock
def test_ingest_series_writes_cache(
    tmp_path: Path, catalog_path: Path, unrate_csv: str
) -> None:
    respx.get(FRED_CSV_URL).mock(return_value=httpx.Response(200, text=unrate_csv))
    specs = {spec.id: spec for spec in load_catalog(catalog_path)}
    cache = SeriesCache(tmp_path, ttl_hours=12)
    with FredClient(api_key=None, min_interval_seconds=0) as client:
        frame, result = ingest_series(specs["UNRATE"], client, cache)
    assert result.from_cache is False
    assert result.n_obs == 6
    assert result.missing_values == 2
    assert cache.read("UNRATE") is not None
    assert len(frame) == 6


@respx.mock
def test_second_ingest_hits_cache(
    tmp_path: Path, catalog_path: Path, unrate_csv: str
) -> None:
    route = respx.get(FRED_CSV_URL).mock(
        return_value=httpx.Response(200, text=unrate_csv)
    )
    specs = {spec.id: spec for spec in load_catalog(catalog_path)}
    cache = SeriesCache(tmp_path, ttl_hours=12)
    with FredClient(api_key=None, min_interval_seconds=0) as client:
        ingest_series(specs["UNRATE"], client, cache)
        _, result = ingest_series(specs["UNRATE"], client, cache)
    assert route.call_count == 1
    assert result.from_cache is True


@respx.mock
def test_force_refresh_bypasses_cache(
    tmp_path: Path, catalog_path: Path, unrate_csv: str
) -> None:
    route = respx.get(FRED_CSV_URL).mock(
        return_value=httpx.Response(200, text=unrate_csv)
    )
    specs = {spec.id: spec for spec in load_catalog(catalog_path)}
    cache = SeriesCache(tmp_path, ttl_hours=12)
    with FredClient(api_key=None, min_interval_seconds=0) as client:
        ingest_series(specs["UNRATE"], client, cache)
        _, result = ingest_series(specs["UNRATE"], client, cache, force=True)
    assert route.call_count == 2
    assert result.from_cache is False


@respx.mock
def test_ingest_subset(tmp_path: Path, catalog_path: Path, unrate_csv: str) -> None:
    respx.get(FRED_CSV_URL).mock(return_value=httpx.Response(200, text=unrate_csv))
    specs = load_catalog(catalog_path)
    cache = SeriesCache(tmp_path)
    with FredClient(api_key=None, min_interval_seconds=0) as client:
        results = ingest_catalog(specs, client, cache, series_ids=["UNRATE", "PAYEMS"])
    assert [item.series_id for item in results] == ["PAYEMS", "UNRATE"]
