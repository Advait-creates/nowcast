"""First dynamic factor model for GDP, using statsmodels DynamicFactorMQ.

Day 3 fits a one-factor mixed-frequency model and reads the smoothed GDP
nowcast. Day 4 will add fuller ragged-edge handling and uncertainty bands.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from statsmodels.tsa.statespace.dynamic_factor_mq import DynamicFactorMQ

from nowcast.estimate.bridge import GDP_LEVEL, GDP_TARGET, unpublished_quarter
from nowcast.exceptions import ModelError


@dataclass
class DFMResult:
    """Fitted dynamic factor model and the current-quarter GDP nowcast."""

    target_quarter: pd.Timestamp
    nowcast: float
    n_monthly: int
    factors: int
    factor_orders: int
    converged: bool
    loglike: float
    gdp_path: pd.Series


def _monthly_indicators(panel: pd.DataFrame, target: str) -> pd.DataFrame:
    frame = panel.copy()
    if "date" in frame.columns:
        frame["date"] = pd.to_datetime(frame["date"])
        frame = frame.set_index("date")
    frame.index = pd.to_datetime(frame.index)
    drop = [column for column in (target, GDP_LEVEL) if column in frame.columns]
    monthly = frame.drop(columns=drop).sort_index()
    monthly = monthly.dropna(axis=1, how="all")
    if monthly.shape[1] < 2:
        raise ModelError("DFM needs at least two monthly indicators")
    monthly.index = monthly.index.to_period("M")
    return monthly.astype(float)


def _quarterly_target(gdp: pd.Series) -> pd.Series:
    series = gdp.copy()
    series.index = pd.to_datetime(series.index).to_period("Q")
    return series.astype(float)


def fit_dfm(
    monthly_panel: pd.DataFrame,
    gdp: pd.Series,
    *,
    target: str = GDP_TARGET,
    factors: int = 1,
    factor_orders: int = 1,
    maxiter: int = 200,
    as_of: pd.Timestamp | None = None,
) -> DFMResult:
    """Fit DynamicFactorMQ and nowcast the unpublished GDP quarter.

    Monthly indicators stay at monthly frequency. Quarterly GDP enters through
    `endog_quarterly`, which applies the Mariano-Murasawa mixed-frequency
    approximation used by the New York Fed nowcast literature.
    """
    monthly = _monthly_indicators(monthly_panel, target)
    if as_of is not None:
        monthly = monthly.loc[monthly.index.to_timestamp() <= pd.Timestamp(as_of)]
    quarterly = _quarterly_target(gdp)
    target_quarter = unpublished_quarter(gdp, as_of=as_of)
    target_period = pd.Period(target_quarter, freq="Q")

    # Hide the nowcast quarter even if a later revised print leaked into the panel.
    quarterly.loc[quarterly.index >= target_period] = np.nan

    model = DynamicFactorMQ(
        monthly,
        factors=factors,
        factor_orders=factor_orders,
        idiosyncratic_ar1=True,
        standardize=True,
        endog_quarterly=quarterly.to_frame(target),
    )
    try:
        results = model.fit_em(maxiter=maxiter, disp=False)
    except Exception as exc:  # statsmodels raises several optimizer errors
        raise ModelError(f"DynamicFactorMQ failed to fit: {exc}") from exc

    predicted = results.predict(information_set="smoothed")
    if target not in predicted.columns:
        raise ModelError("DFM predictions do not include the GDP target")

    gdp_path = predicted[target].copy()
    gdp_path.index = (
        gdp_path.index.to_timestamp(how="end").to_period("Q").to_timestamp()
    )
    gdp_path = gdp_path.groupby(level=0).last()
    if target_quarter not in gdp_path.index:
        # Fall back to the last available smoothed quarter.
        available = gdp_path.dropna()
        if available.empty:
            raise ModelError("DFM produced no GDP predictions")
        nowcast = float(available.iloc[-1])
    else:
        nowcast = float(gdp_path.loc[target_quarter])
    if not np.isfinite(nowcast):
        raise ModelError("DFM produced a non-finite GDP nowcast")

    converged = bool(getattr(results, "mle_retvals", {}).get("converged", True))
    loglike = float(results.llf) if np.isfinite(results.llf) else float("nan")
    return DFMResult(
        target_quarter=target_quarter,
        nowcast=nowcast,
        n_monthly=int(monthly.shape[1]),
        factors=factors,
        factor_orders=factor_orders,
        converged=converged,
        loglike=loglike,
        gdp_path=gdp_path.rename("dfm_gdp"),
    )
