"""Yield-curve recession model in the spirit of Estrella & Mishkin (1998).

P(recession at t+h) = Φ(a + b · spread_t), spread = 10y − 3m Treasury.
Fit on monthly data. NBER dates arrive with long lags, so the last ~12
months of USREC are provisional and are excluded from estimation.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import statsmodels.api as sm

from .. import align


def fit_probit(
    spread: pd.Series, usrec: pd.Series, horizon: int = 12, exclude_recent: int = 12, start: str | None = None
) -> dict:
    s = spread.resample("MS").mean()
    r = usrec.resample("MS").last()  # complete monthly grid: positional shift == calendar shift
    target = r.shift(-horizon).rename("rec_ahead")
    df = align.outer({"spread": s, "rec_ahead": target}).dropna()
    if exclude_recent:
        df = df.iloc[:-exclude_recent] if len(df) > exclude_recent else df
    if start:
        df = df[start:]
    X = sm.add_constant(df["spread"])
    m = sm.Probit(df["rec_ahead"], X).fit(disp=False)
    prob = pd.Series(m.predict(sm.add_constant(s.dropna())), index=s.dropna().index)
    # Probability is for t+horizon; shift the index so the chart shows the date it refers to.
    prob_dated = prob.copy()
    prob_dated.index = prob_dated.index + pd.DateOffset(months=horizon)
    return {
        "a": m.params["const"],
        "b": m.params["spread"],
        "pseudo_r2": m.prsquared,
        "n": int(m.nobs),
        "prob": prob_dated.rename(f"P(recession) {horizon}m ahead"),
        "model": m,
    }


def inversion_episodes(spread: pd.Series, min_months: int = 3) -> pd.DataFrame:
    """Contiguous runs of a negative monthly-average spread lasting ≥ min_months.

    v0.2.10 (review finding R8-01): with no qualifying run the result is an empty table *with* its columns.
    v0.2.9 returned a frame with no columns, and the next step's ``episodes["start"]`` raised.
    """
    s = spread.resample("MS").mean().dropna()
    neg = s < 0
    grp = (neg != neg.shift()).cumsum()
    rows = []
    for _, g in s[neg].groupby(grp[neg]):
        if len(g) >= min_months:
            rows.append({"start": g.index[0], "end": g.index[-1], "months": len(g), "min spread": g.min()})
    return pd.DataFrame(rows, columns=["start", "end", "months", "min spread"])


def months_to_next_recession(episodes: pd.DataFrame, usrec: pd.Series) -> pd.DataFrame:
    """For each inversion, months from its start to the next NBER recession onset."""
    r = usrec.resample("MS").last()
    onsets = r[(r == 1) & (r.shift(1) == 0)].index
    out = episodes.copy()
    nxt = []
    for st in out["start"]:
        later = onsets[onsets >= st]
        nxt.append((later[0].year - st.year) * 12 + later[0].month - st.month if len(later) else np.nan)
    out["months to recession"] = nxt
    return out
