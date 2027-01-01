"""Bridge-equation baseline for quarterly GDP growth.

A bridge equation is an OLS regression of quarterly GDP growth on quarterly
aggregates of monthly indicators. It is the transparent baseline the dynamic
factor model has to beat.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd
import statsmodels.api as sm

from nowcast.exceptions import ModelError

GDP_TARGET = "A191RL1Q225SBEA"
GDP_LEVEL = "GDPC1"
# A small, standard indicator set keeps the OLS baseline from overfitting.
CORE_PREDICTORS = (
    "PAYEMS",
    "UNRATE",
    "INDPRO",
    "RSAFS",
    "HOUST",
    "ICSA",
    "CFNAI",
)


@dataclass
class BridgeResult:
    """Fitted bridge equation and the current-quarter nowcast."""

    target_quarter: pd.Timestamp
    nowcast: float
    predictors: list[str]
    coefficients: dict[str, float]
    r_squared: float
    n_train: int
    fitted: pd.Series
    extras: dict[str, float] = field(default_factory=dict)


def unpublished_quarter(
    gdp: pd.Series, as_of: pd.Timestamp | None = None
) -> pd.Timestamp:
    """Return the first quarter whose GDP print is still missing."""
    series = gdp.copy()
    series.index = pd.to_datetime(series.index)
    if as_of is not None:
        series.loc[series.index > pd.Timestamp(as_of)] = pd.NA
        series = series.loc[series.index <= pd.Timestamp(as_of)]
    observed = series.dropna()
    if observed.empty:
        raise ModelError("No released GDP growth observations are available")
    last_obs = pd.Timestamp(observed.index.max())
    last_row = pd.Timestamp(series.index.max())
    if last_row > last_obs:
        return last_row
    return last_obs + pd.offsets.QuarterBegin(startingMonth=1)


def _predictor_columns(panel: pd.DataFrame, target: str) -> list[str]:
    skip = {target, GDP_LEVEL, "date"}
    available = [column for column in panel.columns if column not in skip]
    core = [column for column in CORE_PREDICTORS if column in available]
    return core or available


def fit_bridge(
    panel: pd.DataFrame,
    *,
    target: str = GDP_TARGET,
    as_of: pd.Timestamp | None = None,
    min_train: int = 24,
) -> BridgeResult:
    """Estimate GDP growth from quarterly indicator aggregates.

    Training uses only quarters with a released GDP print. The nowcast quarter
    is the first unpublished quarter. Predictors missing in that quarter are
    dropped so the equation only uses information that actually exists.
    """
    if target not in panel.columns:
        raise ModelError(f"Panel is missing GDP target {target}")
    frame = panel.copy()
    if "date" in frame.columns:
        frame["date"] = pd.to_datetime(frame["date"])
        frame = frame.set_index("date")
    frame.index = pd.to_datetime(frame.index)
    frame = frame.sort_index()

    target_quarter = unpublished_quarter(frame[target], as_of=as_of)
    predictors = _predictor_columns(frame, target)
    if not predictors:
        raise ModelError("Bridge equation needs at least one indicator")

    train = frame.loc[frame.index < target_quarter, [target, *predictors]].dropna()
    if len(train) < min_train:
        raise ModelError(
            f"Bridge equation needs {min_train} complete training quarters, got {len(train)}"
        )

    current = (
        frame.loc[target_quarter, predictors] if target_quarter in frame.index else None
    )
    if current is None:
        raise ModelError(
            f"Panel has no row for nowcast quarter {target_quarter.date()}"
        )
    usable = [name for name in predictors if pd.notna(current[name])]
    if not usable:
        raise ModelError("No indicators are available for the nowcast quarter")

    train = frame.loc[frame.index < target_quarter, [target, *usable]].dropna()
    if len(train) < min_train:
        raise ModelError(
            f"Bridge equation needs {min_train} complete training quarters, got {len(train)}"
        )

    y = train[target].astype(float)
    x = sm.add_constant(train[usable].astype(float), has_constant="add")
    fitted_model = sm.OLS(y, x).fit()
    x_now = sm.add_constant(
        pd.DataFrame([current[usable].astype(float)]), has_constant="add"
    )
    nowcast = float(fitted_model.predict(x_now).iloc[0])
    if not np.isfinite(nowcast):
        raise ModelError("Bridge equation produced a non-finite nowcast")

    coefficients = {
        name: float(fitted_model.params[name]) for name in fitted_model.params.index
    }
    fitted = pd.Series(
        fitted_model.fittedvalues, index=train.index, name="bridge_fitted"
    )
    return BridgeResult(
        target_quarter=target_quarter,
        nowcast=nowcast,
        predictors=usable,
        coefficients=coefficients,
        r_squared=float(fitted_model.rsquared),
        n_train=int(len(train)),
        fitted=fitted,
        extras={"const": coefficients.get("const", 0.0)},
    )
