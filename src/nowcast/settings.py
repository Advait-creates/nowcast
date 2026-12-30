"""Runtime settings loaded from the environment and optional `.env` file."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

DEFAULT_CACHE_TTL_HOURS = 12.0
DEFAULT_TIMEOUT_SECONDS = 30.0
USER_AGENT = "nowcast/0.1 (https://github.com/Advait-creates/nowcast; research)"


def find_project_root(start: Path | None = None) -> Path:
    """Locate the repository root by walking up to `pyproject.toml` + catalog."""
    here = (start or Path.cwd()).resolve()
    for candidate in [here, *here.parents]:
        if (candidate / "pyproject.toml").is_file() and (
            candidate / "configs" / "series.yaml"
        ).is_file():
            return candidate
    # Editable installs live in <root>/src/nowcast; fall back to that layout.
    package_root = Path(__file__).resolve().parents[2]
    if (package_root / "configs" / "series.yaml").is_file():
        return package_root
    return here


def _env_path(name: str, default: Path) -> Path:
    raw = os.getenv(name)
    if not raw:
        return default
    path = Path(raw).expanduser()
    return path if path.is_absolute() else (find_project_root() / path)


@dataclass(frozen=True)
class Settings:
    """Resolved configuration for CLI commands and library callers."""

    project_root: Path
    catalog_path: Path
    cache_dir: Path
    fred_api_key: str | None
    cache_ttl_hours: float
    request_timeout: float
    user_agent: str = USER_AGENT

    @property
    def has_api_key(self) -> bool:
        return bool(self.fred_api_key)


def load_settings(dotenv: bool = True) -> Settings:
    """Load settings, optionally reading a local `.env` without overriding env."""
    root = find_project_root()
    if dotenv:
        load_dotenv(root / ".env", override=False)

    api_key = os.getenv("FRED_API_KEY", "").strip() or None
    ttl_raw = os.getenv("NOWCAST_CACHE_TTL_HOURS", str(DEFAULT_CACHE_TTL_HOURS))
    timeout_raw = os.getenv("NOWCAST_TIMEOUT_SECONDS", str(DEFAULT_TIMEOUT_SECONDS))

    return Settings(
        project_root=root,
        catalog_path=_env_path(
            "NOWCAST_CATALOG_PATH", root / "configs" / "series.yaml"
        ),
        cache_dir=_env_path("NOWCAST_CACHE_DIR", root / "data" / "cache"),
        fred_api_key=api_key,
        cache_ttl_hours=float(ttl_raw),
        request_timeout=float(timeout_raw),
    )
