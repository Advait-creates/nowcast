"""Tests for the YAML series catalog."""

from __future__ import annotations

from pathlib import Path

import pytest

from nowcast.catalog import catalog_by_id, load_catalog
from nowcast.exceptions import CatalogError


def test_load_real_catalog(catalog_path: Path) -> None:
    specs = load_catalog(catalog_path)
    ids = {spec.id for spec in specs}
    assert "PAYEMS" in ids
    assert "GDPC1" in ids
    assert "CPIAUCSL" in ids
    assert "ICSA" in ids
    assert len(specs) >= 25
    payems = catalog_by_id(specs)["PAYEMS"]
    assert payems.frequency == "monthly"
    assert payems.transform == "log_diff"
    assert payems.publication_lag_days > 0
    assert "gdp" in payems.used_for


def test_catalog_ids_are_unique(catalog_path: Path) -> None:
    specs = load_catalog(catalog_path)
    ids = [spec.id for spec in specs]
    assert len(ids) == len(set(ids))


def test_missing_catalog(tmp_path: Path) -> None:
    with pytest.raises(CatalogError, match="not found"):
        load_catalog(tmp_path / "missing.yaml")


def test_duplicate_ids(tmp_path: Path) -> None:
    path = tmp_path / "series.yaml"
    path.write_text(
        """
series:
  - id: UNRATE
    name: Unemployment
    frequency: monthly
    units: percent
    transform: diff
    publication_lag_days: 7
    category: labor
    seasonal_adjustment: sa
    source: BLS
    used_for: [gdp]
  - id: UNRATE
    name: Duplicate
    frequency: monthly
    units: percent
    transform: diff
    publication_lag_days: 7
    category: labor
    seasonal_adjustment: sa
    source: BLS
    used_for: [gdp]
""",
        encoding="utf-8",
    )
    with pytest.raises(CatalogError, match="Duplicate"):
        load_catalog(path)


def test_invalid_transform(tmp_path: Path) -> None:
    path = tmp_path / "series.yaml"
    path.write_text(
        """
series:
  - id: UNRATE
    name: Unemployment
    frequency: monthly
    units: percent
    transform: wavelet
    publication_lag_days: 7
    category: labor
    seasonal_adjustment: sa
    source: BLS
    used_for: [gdp]
""",
        encoding="utf-8",
    )
    with pytest.raises(CatalogError, match="unknown transform"):
        load_catalog(path)
