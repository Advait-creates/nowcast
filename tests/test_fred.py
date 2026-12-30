"""Tests for FRED/ALFRED parsing and the HTTP client (mocked)."""

from __future__ import annotations

import json

import httpx
import pandas as pd
import pytest
import respx

from nowcast.exceptions import FredError, FredParseError
from nowcast.ingest.fred import (
    ALFRED_CSV_URL,
    FRED_API_BASE,
    FRED_CSV_URL,
    FredClient,
    parse_fred_csv,
    parse_fred_json,
)


def test_parse_csv_missing_values(unrate_csv: str) -> None:
    frame = parse_fred_csv(unrate_csv, "UNRATE")
    assert list(frame.columns) == ["date", "value"]
    assert len(frame) == 6
    assert frame.loc[0, "value"] == pytest.approx(3.7)
    assert pd.isna(frame.loc[3, "value"])
    assert pd.isna(frame.loc[5, "value"])
    assert frame["date"].is_monotonic_increasing


def test_parse_alfred_csv_vintage_header(unrate_alfred_csv: str) -> None:
    frame = parse_fred_csv(unrate_alfred_csv, "UNRATE")
    assert frame.attrs["value_column"] == "UNRATE_20200403"
    assert frame.loc[frame["date"] == "2020-03-01", "value"].iloc[0] == pytest.approx(
        4.4
    )


def test_parse_csv_rejects_html() -> None:
    with pytest.raises(FredParseError, match="HTML"):
        parse_fred_csv("<html>not found</html>", "UNRATE")


def test_parse_json_observations(unrate_api_json: str) -> None:
    payload = json.loads(unrate_api_json)
    frame = parse_fred_json(payload, "UNRATE")
    assert len(frame) == 6
    assert pd.isna(frame.loc[3, "value"])
    assert "realtime_start" in frame.columns


def test_parse_json_api_error() -> None:
    with pytest.raises(FredError, match="api_key"):
        parse_fred_json(
            {
                "error_code": 400,
                "error_message": "Bad Request. Variable api_key is not set.",
            },
            "UNRATE",
        )


@respx.mock
def test_csv_fallback_without_api_key(unrate_csv: str) -> None:
    route = respx.get(FRED_CSV_URL).mock(
        return_value=httpx.Response(200, text=unrate_csv)
    )
    with FredClient(api_key=None, min_interval_seconds=0) as client:
        frame = client.fetch_observations("UNRATE")
    assert route.called
    assert frame.attrs["source"] == "fred_csv"
    assert len(frame) == 6
    request = route.calls.last.request
    assert request.url.params["id"] == "UNRATE"


@respx.mock
def test_api_used_when_key_present(unrate_api_json: str) -> None:
    route = respx.get(f"{FRED_API_BASE}/series/observations").mock(
        return_value=httpx.Response(200, json=json.loads(unrate_api_json))
    )
    with FredClient(api_key="a" * 32, min_interval_seconds=0) as client:
        frame = client.fetch_observations("unrate", vintage_date="2024-07-05")
    assert route.called
    assert frame.attrs["source"] == "fred_api"
    params = route.calls.last.request.url.params
    assert params["series_id"] == "UNRATE"
    assert params["realtime_start"] == "2024-07-05"
    assert params["realtime_end"] == "2024-07-05"
    assert params["api_key"] == "a" * 32


@respx.mock
def test_api_failure_falls_back_to_csv(unrate_csv: str) -> None:
    respx.get(f"{FRED_API_BASE}/series/observations").mock(
        return_value=httpx.Response(
            400,
            json={
                "error_code": 400,
                "error_message": "Bad Request. The value for variable api_key is not registered.",
            },
        )
    )
    csv_route = respx.get(FRED_CSV_URL).mock(
        return_value=httpx.Response(200, text=unrate_csv)
    )
    with FredClient(api_key="b" * 32, min_interval_seconds=0) as client:
        frame = client.fetch_observations("UNRATE")
    assert csv_route.called
    assert frame.attrs["source"] == "fred_csv"


@respx.mock
def test_alfred_csv_vintage_without_key(unrate_alfred_csv: str) -> None:
    route = respx.get(ALFRED_CSV_URL).mock(
        return_value=httpx.Response(200, text=unrate_alfred_csv)
    )
    with FredClient(api_key=None, min_interval_seconds=0) as client:
        frame = client.fetch_observations("UNRATE", vintage_date="2020-04-03")
    assert route.called
    assert frame.attrs["source"] == "alfred_csv"
    assert route.calls.last.request.url.params["vintage_date"] == "2020-04-03"
    assert frame["date"].max() == pd.Timestamp("2020-03-01")


@respx.mock
def test_unknown_series_404() -> None:
    respx.get(FRED_CSV_URL).mock(return_value=httpx.Response(404, text="not found"))
    with (
        FredClient(api_key=None, min_interval_seconds=0) as client,
        pytest.raises(FredError, match="not found"),
    ):
        client.fetch_observations("NOTAREALSERIES")


@respx.mock
def test_vintage_dates_require_key() -> None:
    with (
        FredClient(api_key=None, min_interval_seconds=0) as client,
        pytest.raises(FredError, match="FRED_API_KEY"),
    ):
        client.fetch_vintage_dates("PAYEMS")


@respx.mock
def test_fetch_vintage_dates_with_key() -> None:
    respx.get(f"{FRED_API_BASE}/series/vintagedates").mock(
        return_value=httpx.Response(
            200,
            json={"vintage_dates": ["2020-04-03", "2020-05-08"]},
        )
    )
    with FredClient(api_key="c" * 32, min_interval_seconds=0) as client:
        dates = client.fetch_vintage_dates("PAYEMS")
    assert [item.isoformat() for item in dates] == ["2020-04-03", "2020-05-08"]


@respx.mock
def test_retries_on_503_then_succeeds(unrate_csv: str) -> None:
    route = respx.get(FRED_CSV_URL).mock(
        side_effect=[
            httpx.Response(503, text="busy"),
            httpx.Response(200, text=unrate_csv),
        ]
    )
    with FredClient(
        api_key=None, min_interval_seconds=0, backoff_seconds=0, max_retries=3
    ) as client:
        frame = client.fetch_observations("UNRATE")
    assert route.call_count == 2
    assert len(frame) == 6
