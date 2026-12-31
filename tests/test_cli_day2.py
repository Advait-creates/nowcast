"""CLI tests for Day 2 transform/panel commands using a local cache."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from nowcast.cli import main
from nowcast.ingest.cache import SeriesCache


def test_cli_transform_from_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    cache_dir = tmp_path / "cache"
    monkeypatch.setenv("NOWCAST_CACHE_DIR", str(cache_dir))
    monkeypatch.delenv("FRED_API_KEY", raising=False)
    cache = SeriesCache(cache_dir)
    cache.write(
        "UNRATE",
        pd.DataFrame(
            {
                "date": pd.to_datetime(["2020-01-01", "2020-02-01", "2020-03-01"]),
                "value": [3.6, 3.5, 4.4],
            }
        ),
        source="alfred_csv",
        vintage_date="2020-04-03",
    )
    assert main(["transform", "UNRATE", "--as-of", "2020-04-03", "-n", "3"]) == 0
    out = capsys.readouterr().out
    assert "UNRATE" in out
    assert "diff" in out
    assert "0.9" in out
