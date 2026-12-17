"""Money, velocity and the equation of exchange.

MV = PY is an identity once V is *defined* as nominal GDP / M. Augur uses it
as a decomposition: in log growth rates, exactly

    g(M) + g(V) = g(NGDP) = g(P) + g(Y)

The interesting questions are behavioral: is V stable or predictable? Does
g(M) lead g(P)? Those live in `velocity_demand` and the Lead–Lag Lab.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import statsmodels.api as sm

from .. import align
from ..temporal import log_change_months, pct_change_months
from ..transforms import log_trend_gap


def quarterly_average(s: pd.Series) -> pd.Series:
    """Quarter mean of a monthly series; NaN unless all three months are observed."""
    r = s.resample("QS")
    avg = r.mean()
    return avg.where(r.count() == 3)


def implied_velocity(gdp: pd.Series, m2: pd.Series) -> pd.Series:
    """Nominal GDP (SAAR) / quarterly-average M2, the same construction FRED uses for M2V."""
    v = gdp / quarterly_average(m2).reindex(gdp.index)
    return v.dropna().rename("Velocity (GDP / M2)")


def exchange_decomposition(m2: pd.Series, gdp: pd.Series, rgdp: pd.Series, horizon_q: int = 4) -> pd.DataFrame:
    """Log growth (%, over `horizon_q` quarters) of every term in MV = PY.

    Returns columns M, V, NGDP, P, Y and the two identity residuals, which
    should be ~0 to floating-point precision.
    """
    m = quarterly_average(m2).reindex(gdp.index)
    v = gdp / m
    p = gdp / rgdp  # implicit GDP deflator (×1, base-free)
    lg = lambda s: log_change_months(s, 3 * horizon_q) * 100 * (4 / horizon_q)
    df = align.outer({"M": lg(m), "V": lg(v), "NGDP": lg(gdp), "P": lg(p), "Y": lg(rgdp)}).dropna()
    df["resid MV"] = df["M"] + df["V"] - df["NGDP"]
    df["resid PY"] = df["P"] + df["Y"] - df["NGDP"]
    return df


def velocity_demand(velocity: pd.Series, tbill: pd.Series, start: str | None = None) -> dict:
    """Regress log(V) on the T-bill rate (opportunity cost of holding money).

    Uses Newey–West (HAC) errors because both series are highly persistent.
    A stable positive slope means velocity is partly a money-*demand*
    response, not a free-floating residual. Caveat: in levels, two trending
    series can produce a spurious fit, so also inspect the first-difference fit.
    """
    tb_q = tbill.resample("QS").mean()
    df = align.outer({"logv": np.log(velocity), "tbill": tb_q}).dropna()
    if start:
        df = df[start:]
    X = sm.add_constant(df["tbill"])
    lev = sm.OLS(df["logv"], X).fit(cov_type="HAC", cov_kwds={"maxlags": 8})
    # Differences on a complete quarterly grid (v0.2.6): after dropna, a missing quarter would otherwise
    # turn a two-quarter change into a one-quarter change.
    d = df.reindex(pd.date_range(df.index.min(), df.index.max(), freq="QS")).diff().dropna()
    dif = sm.OLS(d["logv"], sm.add_constant(d["tbill"])).fit(cov_type="HAC", cov_kwds={"maxlags": 4})
    fitted = np.exp(lev.fittedvalues)
    return {
        "slope_levels": lev.params["tbill"],
        "t_levels": lev.tvalues["tbill"],
        "r2_levels": lev.rsquared,
        "slope_diffs": dif.params["tbill"],
        "t_diffs": dif.tvalues["tbill"],
        "r2_diffs": dif.rsquared,
        "n": int(lev.nobs),
        "fitted": fitted.rename("Velocity explained by T-bill rate"),
        "data": df,
    }


def money_gap(m2: pd.Series, fit_start: str = "2010-01-01", fit_end: str = "2019-12-01"):
    """M2 relative to its extrapolated pre-pandemic log trend ('money overhang')."""
    return log_trend_gap(m2, fit_start, fit_end)


def excess_money_growth(m2: pd.Series, rgdp: pd.Series) -> pd.Series:
    """M2 yoy growth minus real GDP yoy growth: money growth beyond real output growth."""
    m = pct_change_months(quarterly_average(m2), 12).reindex(rgdp.index)
    y = pct_change_months(rgdp, 12)
    return (m - y).dropna().rename("Excess money growth (M2 − real GDP, yoy %)")


def growth_benchmark(
    money: pd.Series, rgdp: pd.Series, velocity: pd.Series | None = None, target: float = 2.0, window_q: int = 40
) -> pd.DataFrame:
    """The quantity-theory rule of thumb, made explicit and testable.

    Non-inflationary money growth ≈ trend real GDP growth + the inflation target.
    Trend real growth = trailing `window_q`-quarter average of yoy real GDP growth
    (trailing only, so there is no look-ahead). The rule implicitly assumes stable velocity, so a
    velocity-adjusted benchmark subtracts trailing velocity growth as well:
    from g_M + g_V = g_P + g_Y, the money growth consistent with g_P = target
    is target + g_Y − g_V.
    Returns monthly columns (all % or pp).
    """
    gy = pct_change_months(rgdp, 12).rolling(window_q, min_periods=window_q // 2).mean()
    gy_m = gy.resample("MS").ffill()
    gm = pct_change_months(money, 12)
    df = pd.DataFrame({"Money growth": gm, "Trend real growth": gy_m.reindex(gm.index, method="ffill")})
    df["Benchmark (trend real + target)"] = df["Trend real growth"] + target
    df["Excess vs benchmark"] = df["Money growth"] - df["Benchmark (trend real + target)"]
    if velocity is not None:
        gv = pct_change_months(velocity, 12).rolling(window_q, min_periods=window_q // 2).mean()
        df["Velocity-adjusted benchmark"] = df["Benchmark (trend real + target)"] - gv.resample("MS").ffill().reindex(
            gm.index, method="ffill"
        )
        df["Excess vs velocity-adjusted"] = df["Money growth"] - df["Velocity-adjusted benchmark"]
    return df.dropna(subset=["Money growth", "Benchmark (trend real + target)"])
