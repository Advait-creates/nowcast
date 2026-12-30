"""Local parquet + SQLite cache for downloaded FRED series."""

from __future__ import annotations

import sqlite3
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pandas as pd

from nowcast.exceptions import CacheError

SCHEMA = """
CREATE TABLE IF NOT EXISTS fetch_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    series_id TEXT NOT NULL,
    source TEXT NOT NULL,
    vintage_date TEXT,
    fetched_at TEXT NOT NULL,
    observation_start TEXT,
    observation_end TEXT,
    n_obs INTEGER NOT NULL,
    missing_values INTEGER NOT NULL DEFAULT 0,
    cache_path TEXT NOT NULL,
    status TEXT NOT NULL,
    error TEXT
);

CREATE INDEX IF NOT EXISTS idx_fetch_log_series
    ON fetch_log (series_id, vintage_date, fetched_at);

CREATE TABLE IF NOT EXISTS series_meta (
    series_id TEXT PRIMARY KEY,
    title TEXT,
    frequency TEXT,
    units TEXT,
    last_source TEXT,
    last_fetched_at TEXT,
    last_observation TEXT
);
"""


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _vintage_key(vintage_date: date | str | None) -> str | None:
    if vintage_date is None:
        return None
    if isinstance(vintage_date, date):
        return vintage_date.isoformat()
    return str(vintage_date)[:10]


class SeriesCache:
    """Persist series as parquet files and record fetches in SQLite.

    Current vintages live at `series/<ID>.parquet`. Historical ALFRED vintages
    live at `vintages/<ID>/<YYYY-MM-DD>.parquet` so a later backtest can reload
    the exact information set that was available on a given day.
    """

    def __init__(self, cache_dir: Path, ttl_hours: float = 12.0) -> None:
        self.cache_dir = Path(cache_dir)
        self.ttl = timedelta(hours=ttl_hours)
        self.series_dir = self.cache_dir / "series"
        self.vintage_dir = self.cache_dir / "vintages"
        self.db_path = self.cache_dir / "nowcast.sqlite"
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.series_dir.mkdir(parents=True, exist_ok=True)
        self.vintage_dir.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(SCHEMA)

    def parquet_path(
        self, series_id: str, vintage_date: date | str | None = None
    ) -> Path:
        series_id = series_id.upper()
        vintage = _vintage_key(vintage_date)
        if vintage is None:
            return self.series_dir / f"{series_id}.parquet"
        return self.vintage_dir / series_id / f"{vintage}.parquet"

    def write(
        self,
        series_id: str,
        frame: pd.DataFrame,
        source: str,
        vintage_date: date | str | None = None,
        fetched_at: datetime | None = None,
    ) -> Path:
        """Write observations to parquet and append a successful fetch log row."""
        series_id = series_id.upper()
        path = self.parquet_path(series_id, vintage_date)
        path.parent.mkdir(parents=True, exist_ok=True)
        to_store = frame.copy()
        if "date" not in to_store.columns or "value" not in to_store.columns:
            raise CacheError(
                f"{series_id}: cache frame must include date and value columns"
            )
        to_store["date"] = pd.to_datetime(to_store["date"])
        try:
            to_store.to_parquet(path, index=False)
        except Exception as exc:
            raise CacheError(f"{series_id}: failed to write {path}") from exc

        fetched = fetched_at or _utcnow()
        obs_start = (
            to_store["date"].min().date().isoformat() if not to_store.empty else None
        )
        obs_end = (
            to_store["date"].max().date().isoformat() if not to_store.empty else None
        )
        missing = int(to_store["value"].isna().sum()) if not to_store.empty else 0
        vintage = _vintage_key(vintage_date)

        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO fetch_log (
                    series_id, source, vintage_date, fetched_at, observation_start,
                    observation_end, n_obs, missing_values, cache_path, status, error
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'ok', NULL)
                """,
                (
                    series_id,
                    source,
                    vintage,
                    fetched.isoformat(),
                    obs_start,
                    obs_end,
                    int(len(to_store)),
                    missing,
                    str(path),
                ),
            )
            conn.execute(
                """
                INSERT INTO series_meta (
                    series_id, title, frequency, units, last_source,
                    last_fetched_at, last_observation
                ) VALUES (?, NULL, NULL, NULL, ?, ?, ?)
                ON CONFLICT(series_id) DO UPDATE SET
                    last_source = excluded.last_source,
                    last_fetched_at = excluded.last_fetched_at,
                    last_observation = excluded.last_observation
                """,
                (series_id, source, fetched.isoformat(), obs_end),
            )
        return path

    def log_error(
        self,
        series_id: str,
        source: str,
        error: str,
        vintage_date: date | str | None = None,
    ) -> None:
        """Record a failed download without writing a parquet file."""
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO fetch_log (
                    series_id, source, vintage_date, fetched_at, observation_start,
                    observation_end, n_obs, missing_values, cache_path, status, error
                ) VALUES (?, ?, ?, ?, NULL, NULL, 0, 0, '', 'error', ?)
                """,
                (
                    series_id.upper(),
                    source,
                    _vintage_key(vintage_date),
                    _utcnow().isoformat(),
                    error,
                ),
            )

    def read(
        self, series_id: str, vintage_date: date | str | None = None
    ) -> pd.DataFrame | None:
        """Load a cached series, or None if it has not been stored yet."""
        path = self.parquet_path(series_id, vintage_date)
        if not path.is_file():
            return None
        try:
            frame = pd.read_parquet(path)
        except Exception as exc:
            raise CacheError(f"{series_id}: failed to read {path}") from exc
        frame["date"] = pd.to_datetime(frame["date"])
        return frame

    def last_success(
        self, series_id: str, vintage_date: date | str | None = None
    ) -> sqlite3.Row | None:
        vintage = _vintage_key(vintage_date)
        with self._connect() as conn:
            if vintage is None:
                row = conn.execute(
                    """
                    SELECT * FROM fetch_log
                    WHERE series_id = ? AND vintage_date IS NULL AND status = 'ok'
                    ORDER BY fetched_at DESC LIMIT 1
                    """,
                    (series_id.upper(),),
                ).fetchone()
            else:
                row = conn.execute(
                    """
                    SELECT * FROM fetch_log
                    WHERE series_id = ? AND vintage_date = ? AND status = 'ok'
                    ORDER BY fetched_at DESC LIMIT 1
                    """,
                    (series_id.upper(), vintage),
                ).fetchone()
        return row

    def is_fresh(self, series_id: str, vintage_date: date | str | None = None) -> bool:
        """True when a successful fetch exists, the parquet is present, and TTL holds.

        Historical vintages never expire: the data as of 2020-04-03 does not change.
        """
        path = self.parquet_path(series_id, vintage_date)
        if not path.is_file():
            return False
        row = self.last_success(series_id, vintage_date)
        if row is None:
            return False
        if vintage_date is not None:
            return True
        fetched_at = datetime.fromisoformat(row["fetched_at"])
        if fetched_at.tzinfo is None:
            fetched_at = fetched_at.replace(tzinfo=UTC)
        return _utcnow() - fetched_at <= self.ttl

    def summary(self) -> pd.DataFrame:
        """Return the latest successful fetch for each current-vintage series."""
        with self._connect() as conn:
            rows = conn.execute("""
                SELECT series_id, source, fetched_at, observation_start,
                       observation_end, n_obs, missing_values, cache_path
                FROM fetch_log
                WHERE status = 'ok' AND vintage_date IS NULL
                AND id IN (
                    SELECT MAX(id) FROM fetch_log
                    WHERE status = 'ok' AND vintage_date IS NULL
                    GROUP BY series_id
                )
                ORDER BY series_id
                """).fetchall()
        if not rows:
            return pd.DataFrame(
                columns=[
                    "series_id",
                    "source",
                    "fetched_at",
                    "observation_start",
                    "observation_end",
                    "n_obs",
                    "missing_values",
                    "cache_path",
                ]
            )
        return pd.DataFrame([dict(row) for row in rows])
