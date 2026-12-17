"""Calendar-safe time-series primitives.

Augur distinguishes four dates (ADR 0008):

  observation date  the period a value describes (period-start dated: 2025-07-01 = Q3 2025, or July 2025)
  release date      when that value was first published (see release_calendar.py)
  vintage date      which revision of the value is being used (latest revised, or first release)
  forecast origin   the month at whose end a forecaster acts; it may use only values released by then

The v0.2.0 defect this module exists to prevent: FRED marks unpublished months (e.g. October 2025
CPI, never released because of the 2025 shutdown) as missing. Dropping the missing row and then
shifting by 12 *positions* silently turned a 12-month change into a 13-month change. Every
period-to-period operation here is defined by *dates*, so a gap stays a visible gap (NaN) and never
contaminates its neighbours.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

GRID = {"M": "MS", "Q": "QS"}


def regularize(s: pd.Series, freq: str) -> pd.Series:
    """Put a monthly ('M') or quarterly ('Q') series on its complete period-start grid.

    Missing periods become explicit NaN rows. Daily and weekly series are returned unchanged
    (they are made monthly by `transforms.to_monthly`, which also keeps a complete grid).
    """
    if freq not in GRID or s.empty:
        return s
    grid = pd.date_range(s.index.min(), s.index.max(), freq=GRID[freq])
    extra = s.index.difference(grid)
    if len(extra):
        raise ValueError(f"{s.name}: {len(extra)} dates are not {GRID[freq]} period starts (e.g. {extra[0].date()})")
    out = s.reindex(grid)
    out.index.name = s.index.name
    return out


def is_regular(s: pd.Series) -> bool:
    if len(s) < 3:
        return True
    f = pd.infer_freq(s.index)
    return f in ("MS", "QS-JAN", "QS", "QS-OCT")


def calendar_lag(s: pd.Series, months: int) -> pd.Series:
    """Value of `s` exactly `months` calendar months earlier, aligned to `s`'s own dates.

    Unlike `Series.shift`, the result never depends on whether intermediate rows exist.
    Negative `months` looks forward (used only for *targets*, never for features).
    """
    lagged = s.copy()
    lagged.index = lagged.index + pd.DateOffset(months=months)
    return lagged.reindex(s.index)


def pct_change_months(s: pd.Series, months: int) -> pd.Series:
    """Percent change over exactly `months` calendar months (NaN if either end is missing)."""
    return (s / calendar_lag(s, months) - 1) * 100


def diff_months(s: pd.Series, months: int) -> pd.Series:
    return s - calendar_lag(s, months)


def log_change_months(s: pd.Series, months: int) -> pd.Series:
    return np.log(s) - np.log(calendar_lag(s, months))


def month_start(ts) -> pd.Timestamp:
    t = pd.Timestamp(ts)
    return pd.Timestamp(year=t.year, month=t.month, day=1)
