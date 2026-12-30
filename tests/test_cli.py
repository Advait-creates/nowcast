"""CLI smoke tests that do not hit the network."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
import respx

from nowcast.cli import main
from nowcast.ingest.fred import FRED_CSV_URL


def test_cli_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    captured = capsys.readouterr()
    assert "nowcast" in captured.out


def test_cli_catalog(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["catalog", "--category", "labor"]) == 0
    captured = capsys.readouterr()
    assert "PAYEMS" in captured.out
    assert "UNRATE" in captured.out
    assert "CPIAUCSL" not in captured.out


def test_cli_status_empty_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("NOWCAST_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.delenv("FRED_API_KEY", raising=False)
    assert main(["status"]) == 0
    captured = capsys.readouterr()
    assert "public CSV fallback" in captured.out
    assert "Cache is empty" in captured.out


@respx.mock
def test_cli_fetch_and_show(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    unrate_csv: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("NOWCAST_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.delenv("FRED_API_KEY", raising=False)
    respx.get(FRED_CSV_URL).mock(return_value=httpx.Response(200, text=unrate_csv))
    assert main(["fetch", "UNRATE"]) == 0
    fetch_out = capsys.readouterr().out
    assert "UNRATE" in fetch_out
    assert "fred_csv" in fetch_out
    assert main(["show", "UNRATE", "-n", "3"]) == 0
    show_out = capsys.readouterr().out
    assert "Unemployment" in show_out
    assert "4.0" in show_out
