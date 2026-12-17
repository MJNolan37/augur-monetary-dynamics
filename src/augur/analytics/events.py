"""Conditional forward outcomes: 'when the signal looked like today, what came next?'

Not a forecast. A historical base rate with its full spread and sample size.
Overlapping forward windows make observations highly dependent, so Augur
also reports the number of *independent episodes* (non-overlapping runs).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .. import align
from ..temporal import calendar_lag


def forward_change(y: pd.Series, h: int, kind: str = "diff") -> pd.Series:
    """y_{t+h} − y_t (kind='diff') or % change (kind='pct')."""
    fut = calendar_lag(y, -h)  # value h calendar months later (an outcome, never a feature)
    return (fut - y) if kind == "diff" else (fut / y - 1) * 100


def realtime_buckets(signal: pd.Series, n_buckets: int = 5, min_history: int = 120) -> pd.Series:
    """n-tile of each reading *relative only to readings before it* (expanding window).

    Full-sample quintiles use thresholds nobody knew at the time: a 1975 reading is ranked
    against 2021. Real-time buckets remove that look-ahead. The first `min_history`
    observations get no bucket.
    """
    s = signal.dropna()
    vals = s.to_numpy(float)
    out = np.full(len(vals), np.nan)
    for i in range(min_history, len(vals)):
        pct = np.mean(vals[: i + 1] <= vals[i])  # includes today: today is known today
        out[i] = min(n_buckets - 1, int(np.floor((pct - 1e-12) * n_buckets)))
    return pd.Series(out, index=s.index, name="bucket")


def conditional_outcomes(
    signal: pd.Series, outcome_fwd: pd.Series, n_buckets: int = 5, realtime: bool = True, min_history: int = 120
) -> pd.DataFrame:
    """Distribution of a forward outcome by n-tile of the signal.

    realtime=True (default) ranks each reading only against its own past (no look-ahead in
    the bucket thresholds). realtime=False reproduces the conventional full-sample quintiles.
    """
    df = align.outer({"sig": signal, "out": outcome_fwd}).dropna()
    if realtime:
        df["bucket"] = realtime_buckets(signal, n_buckets, min_history).reindex(df.index)
        df = df.dropna(subset=["bucket"])
    else:
        df["bucket"] = pd.qcut(df["sig"], n_buckets, labels=False, duplicates="drop")
    g = df.groupby("bucket")
    tab = pd.DataFrame(
        {
            "signal range": g["sig"].agg(lambda s: f"{s.min():.2f} to {s.max():.2f}"),
            "n": g.size(),
            "episodes": g["sig"].apply(lambda s: _episodes(s.index)),
            "p10": g["out"].quantile(0.1),
            "median": g["out"].median(),
            "p90": g["out"].quantile(0.9),
            "share > 0": g["out"].apply(lambda s: (s > 0).mean()),
        }
    )
    tab.index = [f"Q{int(i) + 1}" for i in tab.index]
    return tab


def _episodes(idx: pd.DatetimeIndex, gap_months: int = 2) -> int:
    """Count runs of consecutive months (gaps ≤ gap_months join a run)."""
    if len(idx) == 0:
        return 0
    m = idx.year * 12 + idx.month
    return int(1 + np.sum(np.diff(np.sort(m)) > gap_months))


def current_bucket(signal: pd.Series, n_buckets: int = 5) -> tuple[float, int]:
    """Today's signal value and which n-tile it falls in (1-based)."""
    s = signal.dropna()
    pct = np.mean(s.to_numpy(float) <= s.iloc[-1])  # same rule as realtime_buckets
    return float(s.iloc[-1]), int(min(n_buckets - 1, int(np.floor((pct - 1e-12) * n_buckets))) + 1)
