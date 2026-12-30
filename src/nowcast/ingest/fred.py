"""Download macroeconomic series from FRED and ALFRED.

When `FRED_API_KEY` is set, requests go to the official JSON API, which also
exposes ALFRED real-time vintages. Without a key the client falls back to
FRED's public CSV download endpoints so the project still runs out of the box.
"""

from __future__ import annotations

import io
import logging
import time
from datetime import date, datetime
from typing import Any

import httpx
import pandas as pd

from nowcast.exceptions import FredError, FredParseError
from nowcast.settings import USER_AGENT

logger = logging.getLogger(__name__)

FRED_API_BASE = "https://api.stlouisfed.org/fred"
FRED_CSV_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv"
ALFRED_CSV_URL = "https://alfred.stlouisfed.org/graph/alfredgraph.csv"

RETRYABLE_STATUS = {429, 500, 502, 503, 504}
MISSING_TOKENS = {".", "", "NA", "NaN", "nan"}


def parse_fred_csv(text: str, series_id: str) -> pd.DataFrame:
    """Parse a FRED/ALFRED graph CSV into a two-column frame.

    Current FRED files use the header `observation_date,<SERIES_ID>`. ALFRED
    vintage files append the vintage stamp, e.g. `UNRATE_20200403`. Missing
    values appear as `.` or as an empty cell.
    """
    stripped = text.lstrip()
    if not stripped:
        raise FredParseError(f"{series_id}: empty CSV response")
    if stripped.startswith("<"):
        raise FredParseError(f"{series_id}: expected CSV, got HTML/XML")

    try:
        raw = pd.read_csv(io.StringIO(text))
    except Exception as exc:  # pandas raises ParserError and others
        raise FredParseError(f"{series_id}: could not parse CSV") from exc

    if raw.shape[1] < 2:
        raise FredParseError(
            f"{series_id}: CSV must have a date column and a value column"
        )

    date_col = raw.columns[0]
    value_col = raw.columns[1]
    values = raw[value_col].replace(list(MISSING_TOKENS), pd.NA)
    frame = pd.DataFrame(
        {
            "date": pd.to_datetime(raw[date_col], errors="coerce"),
            "value": pd.to_numeric(values, errors="coerce"),
        }
    )
    if frame["date"].isna().all():
        raise FredParseError(f"{series_id}: no parseable observation dates")
    frame = frame.dropna(subset=["date"]).sort_values("date").reset_index(drop=True)
    frame.attrs["series_id"] = series_id
    frame.attrs["value_column"] = str(value_col)
    return frame


def parse_fred_json(payload: dict[str, Any], series_id: str) -> pd.DataFrame:
    """Parse a FRED `series/observations` JSON payload."""
    if "error_code" in payload or "error_message" in payload:
        message = payload.get("error_message", "unknown FRED API error")
        raise FredError(f"{series_id}: {message}")
    observations = payload.get("observations")
    if not isinstance(observations, list):
        raise FredParseError(f"{series_id}: JSON payload missing 'observations'")

    rows: list[dict[str, Any]] = []
    for item in observations:
        raw_value = str(item.get("value", "")).strip()
        value = pd.NA if raw_value in MISSING_TOKENS else raw_value
        rows.append(
            {
                "date": item.get("date"),
                "value": value,
                "realtime_start": item.get("realtime_start"),
                "realtime_end": item.get("realtime_end"),
            }
        )
    frame = pd.DataFrame(rows)
    if frame.empty:
        return pd.DataFrame(columns=["date", "value", "realtime_start", "realtime_end"])
    frame["date"] = pd.to_datetime(frame["date"], errors="coerce")
    frame["value"] = pd.to_numeric(frame["value"], errors="coerce")
    frame = frame.dropna(subset=["date"]).sort_values("date").reset_index(drop=True)
    frame.attrs["series_id"] = series_id
    return frame


def _as_date(value: date | datetime | str | None) -> date | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def _iso(value: date | datetime | str | None) -> str | None:
    parsed = _as_date(value)
    return parsed.isoformat() if parsed else None


class FredClient:
    """HTTP client for current FRED prints and optional ALFRED vintages."""

    def __init__(
        self,
        api_key: str | None = None,
        timeout: float = 30.0,
        user_agent: str = USER_AGENT,
        max_retries: int = 3,
        backoff_seconds: float = 0.6,
        client: httpx.Client | None = None,
        min_interval_seconds: float = 0.12,
    ) -> None:
        self.api_key = api_key.strip() if api_key else None
        self.timeout = timeout
        self.user_agent = user_agent
        self.max_retries = max_retries
        self.backoff_seconds = backoff_seconds
        self.min_interval_seconds = min_interval_seconds
        self._owns_client = client is None
        self._client = client or httpx.Client(
            timeout=timeout,
            headers={"User-Agent": user_agent, "Accept": "*/*"},
            follow_redirects=True,
        )
        self._last_request_at = 0.0

    @property
    def uses_api(self) -> bool:
        return bool(self.api_key)

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> FredClient:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def fetch_observations(
        self,
        series_id: str,
        observation_start: date | str | None = None,
        observation_end: date | str | None = None,
        vintage_date: date | str | None = None,
    ) -> pd.DataFrame:
        """Return observations for `series_id`, optionally as of a vintage date.

        A vintage date asks ALFRED for the data as they were published on that
        calendar day. That is the right input for a real-time backtest: it
        avoids leaking later revisions into a historical nowcast.
        """
        series_id = series_id.strip().upper()
        vintage = _as_date(vintage_date)
        if self.uses_api:
            try:
                return self._fetch_api(
                    series_id,
                    observation_start=observation_start,
                    observation_end=observation_end,
                    vintage_date=vintage,
                )
            except FredError as exc:
                logger.warning(
                    "FRED API request for %s failed (%s); falling back to public CSV",
                    series_id,
                    exc,
                )
        return self._fetch_csv(
            series_id,
            observation_start=observation_start,
            observation_end=observation_end,
            vintage_date=vintage,
        )

    def fetch_vintage_dates(self, series_id: str) -> list[date]:
        """List ALFRED vintage dates. Requires a FRED API key."""
        if not self.uses_api:
            raise FredError(
                "Listing vintage dates requires FRED_API_KEY. "
                "You can still download a single vintage without a key via ALFRED CSV."
            )
        series_id = series_id.strip().upper()
        payload = self._get_json(
            f"{FRED_API_BASE}/series/vintagedates",
            {
                "series_id": series_id,
                "api_key": self.api_key,
                "file_type": "json",
            },
        )
        if "error_code" in payload:
            raise FredError(f"{series_id}: {payload.get('error_message')}")
        raw_dates = payload.get("vintage_dates", [])
        return [date.fromisoformat(item) for item in raw_dates]

    def fetch_series_info(self, series_id: str) -> dict[str, Any]:
        """Return FRED series metadata. Requires a FRED API key."""
        if not self.uses_api:
            raise FredError(
                "Series metadata from the official API requires FRED_API_KEY"
            )
        series_id = series_id.strip().upper()
        payload = self._get_json(
            f"{FRED_API_BASE}/series",
            {
                "series_id": series_id,
                "api_key": self.api_key,
                "file_type": "json",
            },
        )
        if "error_code" in payload:
            raise FredError(f"{series_id}: {payload.get('error_message')}")
        seriess = payload.get("seriess") or payload.get("series") or []
        if not seriess:
            raise FredError(f"{series_id}: no series metadata returned")
        return dict(seriess[0])

    def _fetch_api(
        self,
        series_id: str,
        observation_start: date | str | None,
        observation_end: date | str | None,
        vintage_date: date | None,
    ) -> pd.DataFrame:
        params: dict[str, Any] = {
            "series_id": series_id,
            "api_key": self.api_key,
            "file_type": "json",
        }
        start = _iso(observation_start)
        end = _iso(observation_end)
        if start:
            params["observation_start"] = start
        if end:
            params["observation_end"] = end
        if vintage_date is not None:
            # A single real-time day returns the vintage as of that date.
            stamp = vintage_date.isoformat()
            params["realtime_start"] = stamp
            params["realtime_end"] = stamp
        payload = self._get_json(f"{FRED_API_BASE}/series/observations", params)
        frame = parse_fred_json(payload, series_id)
        frame.attrs["source"] = "fred_api"
        frame.attrs["vintage_date"] = vintage_date.isoformat() if vintage_date else None
        return frame

    def _fetch_csv(
        self,
        series_id: str,
        observation_start: date | str | None,
        observation_end: date | str | None,
        vintage_date: date | None,
    ) -> pd.DataFrame:
        if vintage_date is None:
            url = FRED_CSV_URL
            params: dict[str, str] = {"id": series_id}
            start = _iso(observation_start)
            end = _iso(observation_end)
            if start:
                params["cosd"] = start
            if end:
                params["coed"] = end
            source = "fred_csv"
        else:
            url = ALFRED_CSV_URL
            params = {"id": series_id, "vintage_date": vintage_date.isoformat()}
            source = "alfred_csv"

        text = self._get_text(url, params)
        frame = parse_fred_csv(text, series_id)
        start_ts = (
            pd.to_datetime(_iso(observation_start)) if observation_start else None
        )
        end_ts = pd.to_datetime(_iso(observation_end)) if observation_end else None
        if start_ts is not None:
            frame = frame.loc[frame["date"] >= start_ts]
        if end_ts is not None:
            frame = frame.loc[frame["date"] <= end_ts]
        frame = frame.reset_index(drop=True)
        frame.attrs["source"] = source
        frame.attrs["vintage_date"] = vintage_date.isoformat() if vintage_date else None
        return frame

    def _throttle(self) -> None:
        elapsed = time.monotonic() - self._last_request_at
        wait = self.min_interval_seconds - elapsed
        if wait > 0:
            time.sleep(wait)

    def _request(self, url: str, params: dict[str, Any]) -> httpx.Response:
        last_error: Exception | None = None
        for attempt in range(1, self.max_retries + 1):
            self._throttle()
            try:
                response = self._client.get(url, params=params)
                self._last_request_at = time.monotonic()
            except httpx.HTTPError as exc:
                last_error = exc
                logger.warning(
                    "HTTP error on %s (attempt %s/%s): %s",
                    url,
                    attempt,
                    self.max_retries,
                    exc,
                )
                time.sleep(self.backoff_seconds * attempt)
                continue

            if response.status_code in RETRYABLE_STATUS:
                last_error = FredError(f"HTTP {response.status_code} from {url}")
                logger.warning(
                    "Retryable status %s from %s (attempt %s/%s)",
                    response.status_code,
                    url,
                    attempt,
                    self.max_retries,
                )
                time.sleep(self.backoff_seconds * attempt)
                continue

            if response.status_code == 404:
                raise FredError(f"Series or vintage not found ({url})")
            if response.status_code >= 400:
                raise FredError(
                    f"HTTP {response.status_code} from {url}: {response.text[:200]}"
                )
            return response

        raise FredError(
            f"Failed to download {url} after {self.max_retries} attempts"
        ) from last_error

    def _get_text(self, url: str, params: dict[str, Any]) -> str:
        response = self._request(url, params)
        return response.text

    def _get_json(self, url: str, params: dict[str, Any]) -> dict[str, Any]:
        response = self._request(url, params)
        try:
            payload = response.json()
        except ValueError as exc:
            raise FredParseError(f"Expected JSON from {url}") from exc
        if not isinstance(payload, dict):
            raise FredParseError(f"Expected a JSON object from {url}")
        return payload
