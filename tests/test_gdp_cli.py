"""CLI smoke test for the GDP nowcast command."""

from __future__ import annotations

from datetime import date

import pandas as pd
import pytest

from nowcast.cli import main
from nowcast.estimate.bridge import BridgeResult
from nowcast.estimate.gdp import GDPNowcast


def test_cli_gdp_prints_nowcast(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = GDPNowcast(
        as_of=date(2020, 4, 3),
        target_quarter=pd.Timestamp("2020-01-01"),
        bridge=BridgeResult(
            target_quarter=pd.Timestamp("2020-01-01"),
            nowcast=1.25,
            predictors=["PAYEMS", "INDPRO"],
            coefficients={"const": 1.0, "PAYEMS": 2.0, "INDPRO": 1.0},
            r_squared=0.7,
            n_train=40,
            fitted=pd.Series(dtype=float),
        ),
        dfm=None,
        last_released_gdp=2.1,
        last_released_quarter=pd.Timestamp("2019-10-01"),
    )

    def _fake_run(*args: object, **kwargs: object) -> GDPNowcast:
        del args, kwargs
        return fake

    monkeypatch.setattr("nowcast.cli.run_gdp_nowcast", _fake_run)
    assert main(["gdp", "--as-of", "2020-04-03", "--model", "bridge"]) == 0
    out = capsys.readouterr().out
    assert "GDP nowcast" in out
    assert "bridge: 1.25%" in out
    assert "2019-10-01" in out
