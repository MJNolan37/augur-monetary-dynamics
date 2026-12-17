"""Pure, tested transformations. No I/O, no plotting."""

from __future__ import annotations

import numpy as np
import pandas as pd

from . import align as _align
from . import catalog
from .temporal import calendar_lag, diff_months, log_change_months, pct_change_months, regularize

PERIODS_PER_YEAR = {"M": 12, "Q": 4, "W": 52, "D": 252}


def infer_ppy(s: pd.Series) -> int:
    """Periods per year from the index spacing (robust to gaps)."""
    if len(s) < 3:
        raise ValueError("Need at least 3 observations to infer frequency")
    days = np.median(np.diff(s.index.values).astype("timedelta64[D]").astype(float))
    if days >= 80:
        return 4
    if days >= 25:
        return 12
    if days >= 6:
        return 52
    return 252


def to_monthly(s: pd.Series, how: str | None = None) -> pd.Series:
    """Resample to a *complete* month-start grid. Aggregation comes from the catalog unless given.

    Stocks (balance-sheet levels) use the period's last value; rates and flows use the mean.
    Months with no observation stay NaN. Quarterly series are not interpolated: they are
    returned on their complete quarter-start grid.
    """
    if how is None:
        how = catalog.get(s.name).agg if s.name in catalog.CATALOG else "mean"
    if infer_ppy(s) <= 4:
        return regularize(s, "Q")
    if infer_ppy(s) == 12:
        return regularize(s, "M")
    r = s.resample("MS")
    return {"mean": r.mean, "last": r.last, "sum": r.sum}[how]()


def yoy(s: pd.Series) -> pd.Series:
    """Year-over-year % change. Daily/weekly series are made monthly first,
    because calendar gaps make a fixed 52/252-period shift inexact."""
    p = infer_ppy(s)
    if p > 12:
        s = to_monthly(s)
    return pct_change_months(s, 12)


def annualized(s: pd.Series, months: int) -> pd.Series:
    """Compound-annualized % change over `months` months (monthly input)."""
    return ((s / calendar_lag(s, months)) ** (12 / months) - 1) * 100


def log_diff_ann(s: pd.Series) -> pd.Series:
    """Annualized log growth per period, in % (additive across products)."""
    p = infer_ppy(s)
    return log_change_months(s, 12 // p) * p * 100


def zscore(s: pd.Series, window: int | None = None) -> pd.Series:
    if window is None:
        return (s - s.mean()) / s.std()
    m = s.rolling(window, min_periods=window // 2).mean()
    sd = s.rolling(window, min_periods=window // 2).std()
    return (s - m) / sd


def deflate(nominal: pd.Series, price_index: pd.Series) -> pd.Series:
    """Real value in base-period dollars of the price index's latest observation."""
    p = price_index.reindex(nominal.index).ffill()
    return nominal * (p.iloc[-1] / p)


def log_trend_gap(s: pd.Series, fit_start: str, fit_end: str) -> tuple[pd.Series, pd.Series]:
    """Fit a log-linear trend on [fit_start, fit_end]; extrapolate; return (trend, gap %)."""
    win = s[fit_start:fit_end].dropna()
    t = (win.index - win.index[0]).days.values / 365.25
    b, a = np.polyfit(t, np.log(win.values), 1)
    tt = (s.index - win.index[0]).days.values / 365.25
    trend = pd.Series(np.exp(a + b * tt), index=s.index, name=f"{s.name} trend")
    gap = (s / trend - 1) * 100
    return trend, gap.rename(f"{s.name} gap vs trend (%)")


TRANSFORMS = {
    "level": lambda s: s,
    "yoy": yoy,
    "3m ann.": lambda s: annualized(to_monthly(s), 3),
    "6m ann.": lambda s: annualized(to_monthly(s), 6),
    "z-score (10y)": lambda s: zscore(to_monthly(s), 120),
    "change (12m)": lambda s: diff_months(to_monthly(s), 12),
}


def apply(s: pd.Series, name: str) -> pd.Series:
    out = TRANSFORMS[name](s)
    out.name = s.name
    return trim(out)


def trim(s: pd.Series) -> pd.Series:
    """Drop leading/trailing NaN only; interior gaps stay visible as NaN."""
    if s.notna().sum() == 0:
        return s.iloc[0:0]
    return s.loc[s.first_valid_index() : s.last_valid_index()]


def align(*series: pd.Series, how: str = "inner") -> pd.DataFrame:
    """Monthly-align series; quarterly ones are forward-filled within the quarter."""
    cols = {}
    for s in series:
        m = to_monthly(s)
        if infer_ppy(s) <= 4:
            m = m.resample("MS").ffill(limit=2)
        cols[s.name] = m
    df = _align.outer(cols)  # v0.2.8: not pandas' index union (review finding R6-01)
    return df.dropna() if how == "inner" else df
