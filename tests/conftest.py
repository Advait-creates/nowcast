"""Shared pytest fixtures."""

from __future__ import annotations

from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"
ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def fixtures_dir() -> Path:
    return FIXTURES


@pytest.fixture
def project_root() -> Path:
    return ROOT


@pytest.fixture
def catalog_path(project_root: Path) -> Path:
    return project_root / "configs" / "series.yaml"


@pytest.fixture
def unrate_csv(fixtures_dir: Path) -> str:
    return (fixtures_dir / "unrate.csv").read_text(encoding="utf-8")


@pytest.fixture
def unrate_alfred_csv(fixtures_dir: Path) -> str:
    return (fixtures_dir / "unrate_alfred.csv").read_text(encoding="utf-8")


@pytest.fixture
def unrate_api_json(fixtures_dir: Path) -> str:
    return (fixtures_dir / "unrate_api.json").read_text(encoding="utf-8")
