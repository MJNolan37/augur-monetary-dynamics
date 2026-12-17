"""Lead–lag analysis: does X move before Y, by how much, and how reliably?

All lag arithmetic happens on a complete monthly grid (`_grid`), so a missing month is a gap,
never a silent misalignment. Correlating trending levels is the classic false-discovery trap:
the lab works on growth rates, and significance for a *searched* lead comes from `nulls.peak_test`,
whose size and power are established by Monte Carlo (docs/validation/statistical-validity.md).
"""

from __future__ import annotations

import contextlib
import io

import numpy as np
import pandas as pd
from statsmodels.tsa.stattools import grangercausalitytests

from .. import align
from . import nulls


def peak_index(s: pd.Series) -> int:
    """Index of the largest value, ignoring NaN; values tied within nulls.TIE_TOL are the same peak and the
    earliest index is reported (v0.2.10: exact ties in integer-valued data were broken by rounding error)."""
    v = s.dropna()
    return int(v.index[(v >= v.max() - nulls.TIE_TOL).to_numpy()][0])


def _grid(x: pd.Series, y: pd.Series) -> pd.DataFrame:
    """Both series on one complete month-start grid spanning their union (gaps = NaN).

    v0.2.8: the union comes from `align.outer`, not pandas' index union, which under pandas 3.0.5 dropped the
    months after X ends when X's dates are a strict subset of Y's (review finding R6-01).
    """
    df = align.outer({"x": x, "y": y})
    if df.empty:  # e.g. a start year after the series ends: an empty, well-formed grid
        return df.reindex(pd.DatetimeIndex([], freq="MS"))
    lo, hi = df.index.min(), df.index.max()
    return df.reindex(pd.date_range(lo, hi, freq="MS"))


def _lagged(g: pd.DataFrame, k: int) -> pd.DataFrame:
    """Pairs (x[t−k], y[t]) on a complete grid from `_grid`, joint observations only (shift = months)."""
    return align.outer({"x": g["x"].shift(int(k)), "y": g["y"]}).dropna()


def effective_n(x: pd.Series, y: pd.Series, max_k: int = 24) -> float:
    """Approximate effective sample size for the correlation of two autocorrelated series.

    n_eff = n / (1 + 2 Σ_k ρx(k) ρy(k)), truncated at the first non-positive term. Used only for
    the *descriptive* per-lag band in the scan chart; inference on a searched peak uses peak_test.
    """
    n = int(align.outer([x, y]).dropna().shape[0])
    s = 0.0
    for k in range(1, min(max_k, max(n // 4, 2))):
        term = x.autocorr(k) * y.autocorr(k)
        if not np.isfinite(term) or term <= 0:
            break
        s += term
    return max(n / (1 + 2 * s), 3.0)


MIN_OVERLAP = 24  # overlapping months a lag needs before its correlation is shown


def corr(a: pd.Series, b: pd.Series) -> float:
    """Pearson correlation of two aligned series over their joint observations.

    NaN when either is constant over those observations (v0.2.7): the shared rule in `nulls.is_constant`,
    so the descriptive scan, the regime check, the split-sample and annual checks and the significance
    test agree on when a correlation exists. pandas' own `corr` returns floating-point residue (anything
    up to ±1) for constant decimal inputs such as 0.1 repeated, rather than NaN.
    """
    pair = align.outer({"a": a, "b": b}).dropna()
    return nulls.pearson(pair["a"].to_numpy(float), pair["b"].to_numpy(float))


def cross_correlation(x: pd.Series, y: pd.Series, max_lag: int = 36) -> pd.DataFrame:
    """corr(x[t−k], y[t]) for k in [−max_lag, max_lag]; k > 0 means X leads Y.

    The per-lag 'band' is a *pointwise* descriptive band. It is not a test of the best lag:
    picking the largest of many correlations needs the family-wise test in `peak_significance`.
    A lag with fewer than MIN_OVERLAP overlapping months has no row; a lag whose X or Y window is
    constant has a row with corr = NaN (v0.2.7, see `corr`).
    """
    g = _grid(x, y)
    rows = []
    for k in range(-max_lag, max_lag + 1):
        pair = _lagged(g, k)
        if len(pair) < MIN_OVERLAP:
            continue
        r = corr(pair["x"], pair["y"])
        # No correlation, no band (v0.2.7): for a constant decimal window pandas' autocorrelations are
        # rounding residue (often exactly 1.0), which would give a meaningless effective sample size.
        ne = effective_n(pair["x"], pair["y"]) if np.isfinite(r) else np.nan
        rows.append({"lag": k, "corr": r, "n": len(pair), "n_eff": ne, "band": 1.96 / np.sqrt(ne)})
    # Always the same columns, even when no lag has the 24 overlapping months a correlation needs.
    return pd.DataFrame(rows, columns=["lag", "corr", "n", "n_eff", "band"]).set_index("lag")


def peak_lag(ccf: pd.DataFrame, leads_only: bool = True) -> tuple[int | None, float]:
    """Lead with the largest |corr|; (None, nan) when no lead has a defined correlation."""
    c = ccf[ccf.index >= 0] if leads_only else ccf
    if c.empty or not c["corr"].notna().any():
        return None, float("nan")
    k = peak_index(c["corr"].abs())
    return k, float(c.loc[k, "corr"])


def no_lead_diagnosis(x: pd.Series, y: pd.Series, ccf: pd.DataFrame, max_lag: int) -> dict:
    """Why `peak_lag` found no lead (v0.2.7). v0.2.6 reported every case as "a series is constant".

    Returns {"case", "short", "text"} where case is one of
      * "no_overlap": no lag in either direction has MIN_OVERLAP overlapping months;
      * "y_first_only": overlap exists only at negative lags (Y first), so X never leads Y in this window;
      * "constant": leads have enough overlap, but X and/or Y is constant over every one of them (named);
      * "undefined": leads have overlap and neither series is constant throughout, yet no lead's
        correlation is defined (each lead's window has a constant X or Y).
    `short` fits a verdict pill; `text` is the full explanation with counts.
    """
    leads, lags = ccf[ccf.index >= 0], ccf[ccf.index < 0]
    nx, ny = int(x.count()), int(y.count())
    if ccf.empty:
        both = int(align.outer([x, y]).dropna().shape[0])
        return {
            "case": "no_overlap",
            "short": f"fewer than {MIN_OVERLAP} overlapping months",
            "text": f"fewer than {MIN_OVERLAP} overlapping months at every lead and lag (−{max_lag} to "
            f"+{max_lag}; {nx} X and {ny} Y observations, {both} overlapping, in this window)",
        }
    if leads.empty:
        span = lambda s: f"{s.first_valid_index():%Y-%m} to {s.last_valid_index():%Y-%m}"  # noqa: E731
        return {
            "case": "y_first_only",
            "short": "X never leads Y in this window",
            "text": f"X never leads Y with {MIN_OVERLAP}+ overlapping months in this window. Only {len(lags)} "
            f"lags (−{-int(lags.index.max())} to −{-int(lags.index.min())}) overlap, all with Y first: X covers "
            f"{span(x)}, Y covers {span(y)}. Swap X and Y to scan Y leading X",
        }
    g = _grid(x, y)
    flat = {"X": True, "Y": True}
    for k in leads.index:
        pair = _lagged(g, k)
        flat["X"] &= bool(nulls.is_constant(pair["x"].to_numpy(float)))
        flat["Y"] &= bool(nulls.is_constant(pair["y"].to_numpy(float)))
    named = [s for s, f in flat.items() if f]
    if named:
        which = "X and Y are" if len(named) == 2 else f"{named[0]} is"
        return {
            "case": "constant",
            "short": f"{which} constant over every lead",
            "text": f"{which} constant over every lead with {MIN_OVERLAP}+ overlapping months "
            f"({len(leads)} leads), so no correlation is defined",
        }
    return {
        "case": "undefined",
        "short": "no lead has a defined correlation",
        "text": f"none of the {len(leads)} leads with {MIN_OVERLAP}+ overlapping months has a defined "
        "correlation (X or Y is constant within each lead's window)",
    }


def rolling_link_strength(x: pd.Series, y: pd.Series, lag: int, window: int = 120) -> pd.Series:
    """Rolling correlation of x[t−lag] with y[t] (descriptive: is the link stable over time?).

    Each window ending at month t uses the months (t−window, t] where both x[·−lag] and y are observed, and
    needs at least two thirds of a window of such pairs. Its correlation is the same two-pass Pearson as the
    rest of the module (`nulls.pearson`: centre within the window, then multiply), so a window in which X or Y
    is constant has none (v0.2.7).

    v0.2.8 (review finding R6-02): pandas' rolling `corr` forms running sums of products, i.e. it subtracts
    E[x]E[y] from E[xy]. For a series with a large level and small variation that subtraction cancels almost
    every significant digit, and it returned values such as -63 or +68 for a series correlated with itself.
    """
    g = _grid(x, y)
    a = g["x"].shift(lag).to_numpy(float)
    b = g["y"].to_numpy(float)
    need = window * 2 // 3
    out = np.full(len(a), np.nan)
    for i in range(len(a)):
        lo = max(0, i - window + 1)
        wa, wb = a[lo : i + 1], b[lo : i + 1]
        ok = np.isfinite(wa) & np.isfinite(wb)
        if ok.sum() >= need:
            out[i] = nulls.pearson(wa[ok], wb[ok])
    return pd.Series(out, index=g.index, name=f"Rolling {window}-month corr at lag {lag}")


def granger(x: pd.Series, y: pd.Series, max_lag: int = 12) -> pd.DataFrame:
    """Granger F-tests on the longest gap-free stretch of (x, y).

    'Granger-causes' means 'helps predict', not 'causes'. Inputs should be stationary. The
    Monte Carlo shows these F-tests are oversized when inputs are differences of overlapping
    y/y rates; the app labels them descriptive and reports Holm-adjusted p-values across lags.
    """
    xa, ya, _ = nulls.contiguous_pair(x, y)  # same complete-calendar rule as the peak test
    need = 3 * max_lag + 12
    if len(xa) < need:
        raise ValueError(f"unavailable: longest run of consecutive observed months is {len(xa)} (< {need})")
    df = pd.DataFrame({"y": ya, "x": xa})
    with contextlib.redirect_stdout(io.StringIO()):  # older statsmodels prints; newer dropped `verbose`
        res = grangercausalitytests(df[["y", "x"]], maxlag=max_lag)
    out = pd.DataFrame(
        {lag: {"F": r[0]["ssr_ftest"][0], "p": r[0]["ssr_ftest"][1]} for lag, r in res.items()}
    ).T.rename_axis("lag")
    out["p (Holm, across lags)"] = holm(out["p"].to_numpy())
    return out


GRANGER_DISPLAY_LAGS = (1, 3, 6, 9, 12)


def granger_display(x: pd.Series, y: pd.Series) -> pd.DataFrame:
    """The Granger table the app shows: F-tests at lags 1, 3, 6, 9 and 12 on monthly changes, Holm-adjusted
    across exactly those five displayed tests.

    One function for the app *and* the Monte Carlo study, so the false-positive rate the study reports is
    the rate of what the app displays (v0.2.5; v0.2.4's study adjusted across all 12 lags, then subset).
    """
    # Calendar first, then differences (v0.2.6): on a complete monthly grid a deleted row and an explicit
    # NaN are the same gap, and a change across a missing month is missing, never a "one-month" change.
    grid = _grid(x, y)
    g = granger(grid["x"].diff(), grid["y"].diff(), max(GRANGER_DISPLAY_LAGS)).loc[
        list(GRANGER_DISPLAY_LAGS), ["F", "p"]
    ]
    g["p (Holm, across lags)"] = holm(g["p"].to_numpy())
    return g


def holm(p: np.ndarray) -> np.ndarray:
    """Holm step-down adjusted p-values (controls family-wise error across the reported tests).

    Unavailable tests (v0.2.9, review finding R7-01). A test that could not be performed is NaN on input and
    stays NaN on output: an adjusted p-value is a claim about evidence, and a test that never ran has none.
    v0.2.8 let NaN enter the step-down, where Python's ``max(running, nan)`` keeps ``running``: a family of
    nine unavailable Diebold–Mariano tests came back as nine adjusted zeros, and in a mixed family each
    unavailable member inherited the adjusted value of the last finite one.

    Family policy. The family is fixed before the data are seen (every model against naive; the five displayed
    Granger lags), so an unavailable member still counts in m and is placed last in the step-down, exactly as
    if its p-value were 1. Since p = 1 is a valid (super-uniform) p-value, the adjustment controls the
    family-wise error rate whatever made a test unavailable, and a test's failure can never make the others
    look stronger. The finite members therefore receive exactly the values v0.2.8 gave them (NaN sorted last
    there too); only the unavailable members change, from spurious numbers to NaN.
    """
    p = np.asarray(p, float).ravel()
    ok = np.isfinite(p)
    if ((p[ok] < 0) | (p[ok] > 1)).any():
        raise ValueError("p-values must lie in [0, 1]")
    m = len(p)
    adj = np.full(m, np.nan)
    if not ok.any():
        return adj
    q = np.where(ok, p, 1.0)
    order = np.argsort(q, kind="stable")
    running = 0.0
    for rank, i in enumerate(order):
        running = max(running, (m - rank) * q[i])
        adj[i] = min(1.0, running)
    adj[~ok] = np.nan
    return adj


def threshold_link(x: pd.Series, y: pd.Series, lag: int, quantiles=(0.2, 0.8)) -> pd.DataFrame:
    """Descriptive regime check: correlation and slope within buckets of x (no inference)."""
    g = _grid(x, y)
    df = _lagged(g, lag)
    cols = ["n", "x range", "corr", "slope", "mean y", "note"]
    if df.empty:
        return pd.DataFrame(columns=cols)
    lo, hi = df["x"].quantile(list(quantiles))
    tied = bool(nulls.is_constant(np.array([lo, hi])))
    if tied:
        # Tied boundaries (v0.2.7): when X's 20th and 80th percentiles coincide, "x <= lo" and "x >= hi" select
        # the same months, so v0.2.6's low and high buckets overlapped (all months, for a constant X). The
        # buckets become a partition: below, at and above the tied value. Every month is in exactly one.
        low, high = df["x"] < lo, df["x"] > hi
        buckets = {"low": df[low], "middle": df[~low & ~high], "high": df[high]}
    else:
        buckets = {"low": df[df["x"] <= lo], "middle": df[(df["x"] > lo) & (df["x"] < hi)], "high": df[df["x"] >= hi]}
    rows = {}
    for name, b in buckets.items():
        if len(b) <= 10:
            continue
        # A slope or correlation needs variation in both X and Y within the bucket. A constant bucket
        # (e.g. a series that is zero for most of the window) is reported, not fitted (v0.2.6). v0.2.7:
        # "constant" is the shared rule in nulls.is_constant, not an exact-equality count of values.
        varies = not (nulls.is_constant(b["x"].to_numpy(float)) or nulls.is_constant(b["y"].to_numpy(float)))
        rows[name] = {
            "n": len(b),
            "x range": f"{b['x'].min():.1f} to {b['x'].max():.1f}",
            "corr": round(corr(b["x"], b["y"]), 2) if varies else np.nan,
            "slope": round(float(np.polyfit(b["x"], b["y"], 1)[0]), 2) if varies else np.nan,
            "mean y": round(float(b["y"].mean()), 2),
            "note": "" if varies else "X or Y constant in this bucket: no slope",
        }
    out = pd.DataFrame.from_dict(rows, orient="index")[cols] if rows else pd.DataFrame(columns=cols)
    out.attrs["tied_at"] = float(lo) if tied else None  # displays must describe the buckets actually formed
    out.attrs["n_total"] = len(df)
    return out


# --------------------------------------------------------------------------------------------
# Inference on a searched lead
# --------------------------------------------------------------------------------------------
def peak_significance(
    x: pd.Series,
    y: pd.Series,
    max_lag: int = 30,
    sign: int = 0,
    n_perm: int = 499,
    seed: int = 0,
    method: str = "pw_iaaft",
    **_ignored,
) -> dict:
    """Family-wise p-value for the best lead over lags 0..max_lag (see `nulls.peak_test`).

    Uses the longest gap-free stretch of the two series. The default method (prewhitening plus
    IAAFT surrogates) was selected by the Monte Carlo for size control across white-noise,
    persistent, overlapping-y/y and heavy-tailed processes.
    """
    if n_perm <= 0:
        return {"lag": None, "stat": np.nan, "p_familywise": np.nan, "null_95": np.nan, "n": 0, "n_lags": 0}
    r = nulls.peak_test(x, y, max_lag, sign, method=method, n_null=n_perm, seed=seed)
    # Which family the p-value covers (v0.2.6): the search is capped at n/4 leads of the gap-free sample,
    # so it can be narrower than the range the user selected. Displays must state both.
    r["max_lag_requested"] = int(max_lag)
    r["max_lag_tested"] = int(r["n_lags"]) - 1 if r.get("n_lags") else None
    return r


def split_sample_check(x: pd.Series, y: pd.Series, max_lag: int = 30, sign: int = 1) -> dict:
    """Choose the lag on the first half of the sample, then measure it on the untouched second half."""
    g = _grid(x, y)
    both = g.dropna()
    if len(both) < 96:
        return {
            "lag_chosen_in_first_half": None,
            "corr_first_half": np.nan,
            "corr_second_half": np.nan,
            "split_date": None,
        }
    mid = both.index[len(both) // 2]
    c = cross_correlation(
        g.loc[: mid - pd.DateOffset(months=1), "x"], g.loc[: mid - pd.DateOffset(months=1), "y"], max_lag
    )
    c = c[c.index >= 0]
    if not c["corr"].notna().any():  # undefined in the first half (e.g. x constant there): no lag to carry
        return {
            "lag_chosen_in_first_half": None,
            "corr_first_half": np.nan,
            "corr_second_half": np.nan,
            "split_date": mid,
        }
    k = peak_index(c["corr"] * (sign or 1))
    pair = _lagged(g, k)
    oos = pair[pair.index >= mid]
    return {
        "lag_chosen_in_first_half": k,
        "corr_first_half": float(c.loc[k, "corr"]),
        "corr_second_half": corr(oos["x"], oos["y"]) if len(oos) > 24 else np.nan,
        "split_date": mid,
    }


def nonoverlapping_corr(x: pd.Series, y: pd.Series, lag: int, month: int | None = None) -> dict:
    """Correlation using one observation per year (a fixed calendar month), removing y/y overlap."""
    g = _grid(x, y)
    pair = _lagged(g, lag)
    if pair.empty:
        return {"corr": np.nan, "n": 0, "band": np.nan}
    month = month or int(pair.index[-1].month)
    pair = pair[pair.index.month == month]
    n = len(pair)
    r = corr(pair["x"], pair["y"]) if n > 5 else np.nan
    return {"corr": r, "n": n, "band": 1.96 / np.sqrt(n) if n > 0 else np.nan}
