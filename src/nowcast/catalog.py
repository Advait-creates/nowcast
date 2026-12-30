"""Load and validate the YAML catalog of FRED series."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from nowcast.exceptions import CatalogError
from nowcast.models import SeriesSpec

REQUIRED_FIELDS = (
    "id",
    "name",
    "frequency",
    "units",
    "transform",
    "publication_lag_days",
    "category",
    "seasonal_adjustment",
    "source",
    "used_for",
)


def _as_used_for(value: Any, series_id: str) -> tuple[str, ...]:
    if isinstance(value, str):
        items = (value,)
    elif isinstance(value, list) and all(isinstance(item, str) for item in value):
        items = tuple(value)
    else:
        raise CatalogError(f"{series_id}: used_for must be a string or list of strings")
    if not items:
        raise CatalogError(f"{series_id}: used_for must not be empty")
    return items


def _parse_spec(raw: dict[str, Any]) -> SeriesSpec:
    missing = [field for field in REQUIRED_FIELDS if field not in raw]
    series_id = str(raw.get("id", "<unknown>"))
    if missing:
        raise CatalogError(f"{series_id}: missing fields {missing}")
    try:
        lag = int(raw["publication_lag_days"])
    except (TypeError, ValueError) as exc:
        raise CatalogError(
            f"{series_id}: publication_lag_days must be an integer"
        ) from exc
    try:
        return SeriesSpec(
            id=str(raw["id"]).strip().upper(),
            name=str(raw["name"]).strip(),
            frequency=str(raw["frequency"]).strip().lower(),  # type: ignore[arg-type]
            units=str(raw["units"]).strip(),
            transform=str(raw["transform"]).strip().lower(),  # type: ignore[arg-type]
            publication_lag_days=lag,
            category=str(raw["category"]).strip().lower(),
            seasonal_adjustment=str(raw["seasonal_adjustment"]).strip().lower(),  # type: ignore[arg-type]
            source=str(raw["source"]).strip(),
            used_for=_as_used_for(raw["used_for"], series_id),
            notes=str(raw.get("notes", "")).strip(),
        )
    except ValueError as exc:
        raise CatalogError(str(exc)) from exc


def load_catalog(path: Path) -> list[SeriesSpec]:
    """Read `configs/series.yaml` and return validated series specs."""
    if not path.is_file():
        raise CatalogError(f"Series catalog not found: {path}")
    try:
        payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise CatalogError(f"Could not parse catalog YAML: {exc}") from exc

    if not isinstance(payload, dict) or "series" not in payload:
        raise CatalogError("Catalog must be a mapping with a top-level 'series' list")
    rows = payload["series"]
    if not isinstance(rows, list) or not rows:
        raise CatalogError("Catalog 'series' must be a non-empty list")

    specs: list[SeriesSpec] = []
    seen: set[str] = set()
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise CatalogError(f"series[{index}] must be a mapping")
        spec = _parse_spec(row)
        if spec.id in seen:
            raise CatalogError(f"Duplicate series id: {spec.id}")
        seen.add(spec.id)
        specs.append(spec)
    return specs


def catalog_by_id(specs: list[SeriesSpec]) -> dict[str, SeriesSpec]:
    """Index a catalog by FRED series id."""
    return {spec.id: spec for spec in specs}
