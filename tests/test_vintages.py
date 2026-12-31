"""Real-time vintage tests: no later observations or revisions."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from nowcast.exceptions import PipelineError
from nowcast.features.panel import build_panel
from nowcast.features.transforms import apply_transform
from nowcast.features.vintages import (
    assert_no_lookahead,
    build_vintage_snapshot,
    revision_table,
)
from nowcast.ingest.cache import SeriesCache
from nowcast.models import SeriesSpec


def _payems() -> SeriesSpec:
    return SeriesSpec(
        id="PAYEMS",
        name="Payrolls",
        frequency="monthly",
        units="thousands",
        transform="log_diff",
        publication_lag_days=7,
        category="labor",
        seasonal_adjustment="sa",
        source="BLS",
        used_for=("gdp",),
    )


def _early_vintage() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "date": pd.to_datetime(
                ["2019-12-01", "2020-01-01", "2020-02-01", "2020-03-01"]
            ),
            "value": [151000.0, 151200.0, 151500.0, 151100.0],
        }
    )


def _later_vintage() -> pd.DataFrame:
    # April print arrives, and March payrolls are revised down.
    return pd.DataFrame(
        {
            "date": pd.to_datetime(
                [
                    "2019-12-01",
                    "2020-01-01",
                    "2020-02-01",
                    "2020-03-01",
                    "2020-04-01",
                ]
            ),
            "value": [151000.0, 151200.0, 151500.0, 150840.0, 130400.0],
        }
    )


def test_earlier_vintage_has_no_later_observations() -> None:
    early = _early_vintage()
    as_of = date(2020, 4, 3)
    assert_no_lookahead(early, as_of)
    assert early["date"].max() <= pd.Timestamp(as_of)
    assert pd.Timestamp("2020-04-01") not in set(early["date"])


def test_lookahead_guard_rejects_future_rows() -> None:
    leaked = _later_vintage()
    with pytest.raises(PipelineError, match="Look-ahead"):
        # April payrolls are stamped 2020-04-01, which is after March 31.
        assert_no_lookahead(leaked, date(2020, 3, 31))


def test_earlier_vintage_does_not_include_later_revisions() -> None:
    revisions = revision_table(_early_vintage(), _later_vintage())
    march = revisions.loc[revisions["date"] == "2020-03-01"].iloc[0]
    assert march["earlier"] == pytest.approx(151100.0)
    assert march["later"] == pytest.approx(150840.0)
    assert bool(march["revised"]) is True
    # The later vintage's April observation is not an overlapping revision.
    assert pd.Timestamp("2020-04-01") not in set(revisions["date"])


def test_transform_on_early_vintage_ignores_later_revision() -> None:
    early = apply_transform(_early_vintage(), "log_diff", "monthly")
    later = apply_transform(_later_vintage(), "log_diff", "monthly")
    march_early = early.loc[early["date"] == "2020-03-01", "transformed"].iloc[0]
    march_later = later.loc[later["date"] == "2020-03-01", "transformed"].iloc[0]
    assert march_early != pytest.approx(march_later)
    # January growth is identical because neither vintage revised January.
    jan_early = early.loc[early["date"] == "2020-01-01", "transformed"].iloc[0]
    jan_later = later.loc[later["date"] == "2020-01-01", "transformed"].iloc[0]
    assert jan_early == pytest.approx(jan_later)


def test_vintage_snapshot_and_panel_block_future_data(tmp_path: Path) -> None:
    cache = SeriesCache(tmp_path, ttl_hours=12)
    spec = _payems()
    cache.write(
        "PAYEMS",
        _early_vintage(),
        source="alfred_csv",
        vintage_date="2020-04-03",
    )
    cache.write(
        "PAYEMS",
        _later_vintage(),
        source="alfred_csv",
        vintage_date="2020-05-08",
    )
    snapshot = build_vintage_snapshot(
        [spec],
        cache,
        date(2020, 4, 3),
        target_frequency="monthly",
        today=date(2026, 12, 31),
    )
    monthly = snapshot["PAYEMS"]
    assert monthly["date"].max() <= pd.Timestamp("2020-04-03")
    assert pd.Timestamp("2020-04-01") not in set(monthly["date"])
    march = monthly.loc[monthly["date"] == "2020-03-01", "value"].iloc[0]
    # Native March growth uses the early, unrevised March level.
    expected = apply_transform(_early_vintage(), "log_diff", "monthly")
    expected_march = expected.loc[expected["date"] == "2020-03-01", "transformed"].iloc[
        0
    ]
    assert march == pytest.approx(expected_march)

    panel = build_panel(
        [spec],
        cache,
        date(2020, 4, 3),
        target_frequency="quarterly",
        today=date(2026, 12, 31),
        min_periods=2,
    )
    assert panel.vintage_date == date(2020, 4, 3)
    assert panel.transformed["date"].max() <= pd.Timestamp("2020-04-03")
    assert "PAYEMS" in panel.transformed.columns
