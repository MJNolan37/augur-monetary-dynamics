"""Competing theories as forecasting models.

Every model is a *direct* h-step regression  y(t+h) = a + b·X(t) + e,  estimated only on data
that was public at the forecast origin. Every model except the naive benchmark includes current
inflation, so each theory is judged on what it adds beyond inflation persistence.

The point is not to crown a theory. Predictive superiority is not causal truth, and a theory
can be right about mechanisms while losing a forecasting race (or win it for the wrong reasons).
The Arena asks a narrower, answerable question: which signals carried out-of-sample information,
and *under what conditions* did the ranking change?
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .. import catalog
from ..release_calendar import ReleaseCalendar
from ..temporal import calendar_lag, diff_months


@dataclass(frozen=True)
class ModelSpec:
    key: str
    name: str
    theory: str
    features: tuple[str, ...]
    blurb: str


MODELS: list[ModelSpec] = [
    ModelSpec(
        "naive",
        "Naive (inflation persists)",
        "Benchmark",
        (),
        "Forecast = latest published 12-month inflation. Hard to beat; every rival must.",
    ),
    ModelSpec(
        "ar",
        "Inflation momentum",
        "Time series",
        ("pi", "pi_lag12"),
        "Current and year-ago inflation: mean reversion and momentum.",
    ),
    ModelSpec(
        "m2",
        "Simple-sum money (M2)",
        "Monetarism",
        ("pi", "m2_g", "m2_g_lag6"),
        "Money growth leads inflation (quantity theory, simple-sum aggregate).",
    ),
    ModelSpec(
        "excess",
        "Excess money vs benchmark",
        "Monetarism",
        ("pi", "excess"),
        "Money growth beyond trend real growth + 2%: the quantity-theory rule of thumb.",
    ),
    ModelSpec(
        "divisia",
        "Divisia M4",
        "Divisia monetarism",
        ("pi", "m4_g"),
        "User-cost-weighted broad money. Needs data/external/DIVM4.csv.",
    ),
    ModelSpec(
        "credit",
        "Credit split (QTC)",
        "Quantity theory of credit",
        ("pi", "credit_gdp_g", "credit_re_g"),
        "Credit for GDP transactions (C&I + consumer) vs real-estate credit.",
    ),
    ModelSpec(
        "phillips",
        "Phillips curve",
        "New Keynesian",
        ("pi", "u_gap"),
        "Labor-market slack (unemployment vs its trailing 10-year mean).",
    ),
    ModelSpec(
        "rates",
        "Policy stance & curve",
        "Rates / Taylor",
        ("pi", "real_ff", "curve"),
        "Real policy rate and the yield-curve slope.",
    ),
    ModelSpec(
        "fiscal",
        "Fiscal pressure",
        "Fiscal theory (reduced form)",
        ("pi", "debt_chg"),
        "Change in federal debt/GDP. A crude proxy: FTPL is about expectations, not this ratio.",
    ),
]

TARGETS = {
    "CPI inflation": "CPIAUCSL",
    "Core PCE inflation": "PCEPILFE",
    "PCE inflation": "PCEPI",
}


# Features computed at the *observation* level from more than one series: (component ids, month lags
# used by the transformation). Their availability is the latest release among all those inputs.
# Features that combine already-known values at the forecast origin (e.g. excess, real_ff) need no entry:
# each component there is independently the newest value published by that origin.
COMPOSITE_FEATURES: dict[str, tuple[tuple[str, ...], tuple[int, ...]]] = {
    "credit_gdp_g": (("BUSLOANS", "CONSUMER"), (0, 12)),
}


def build_features(raw: dict[str, pd.Series], cal: ReleaseCalendar | None = None) -> pd.DataFrame:
    """Feature matrix indexed by forecast origin.

    Each signal is computed on *observation dates* (calendar-exact, gaps stay NaN) and then made
    origin-indexed by the release calendar: at origin m a feature holds the value of the newest
    observation released by the end of month m. Composite features combine components that were
    each known at m.
    """
    cal = cal or ReleaseCalendar()
    end = max(s.index.max() for s in raw.values()) + pd.DateOffset(months=12)
    start = min(s.index.min() for s in raw.values())
    grid = pd.date_range(start, end, freq="MS")
    K = lambda values, sid: cal.known(values.rename(sid), sid, grid)
    G = cal.vintages.growth12  # 12-month growth; first-release series use same-vintage bases
    f = {}
    for sid, col in [("CPIAUCSL", "pi_cpi"), ("PCEPILFE", "pi_core"), ("PCEPI", "pi_pce")]:
        if sid in raw:
            f[col] = K(G(raw[sid], sid), sid)
    if "M2SL" in raw:
        g = G(raw["M2SL"], "M2SL")
        f["m2_g"] = K(g, "M2SL")
        f["m2_g_lag6"] = K(calendar_lag(g, 6), "M2SL")
        if "GDPC1" in raw:
            trend = G(raw["GDPC1"], "GDPC1").rolling(40, min_periods=20).mean()  # trailing 10y, by quarter
            f["excess"] = f["m2_g"] - (K(trend, "GDPC1") + 2.0)
    if "DIVM4" in raw:
        f["m4_g"] = K(G(raw["DIVM4"], "DIVM4"), "DIVM4")
    if "BUSLOANS" in raw and "CONSUMER" in raw:
        # Same-month sum, then y/y: computable only once both components for t and t−12 are out.
        sids, lags = COMPOSITE_FEATURES["credit_gdp_g"]
        g = cal.vintages.growth12_sum({s: raw[s] for s in sids}, "credit_gdp")
        f["credit_gdp_g"] = cal.known_multi(g, sids, grid, lags)
    if "REALLN" in raw:
        f["credit_re_g"] = K(G(raw["REALLN"], "REALLN"), "REALLN")
    if "UNRATE" in raw:
        u = raw["UNRATE"]
        f["u_gap"] = K(u - u.rolling(120, min_periods=60).mean(), "UNRATE")  # trailing only
    if "FEDFUNDS" in raw and "pi_cpi" in f:
        f["real_ff"] = K(raw["FEDFUNDS"], "FEDFUNDS") - f["pi_cpi"]  # monthly average: public the next month
    if "T10Y3M" in raw:
        # Mean of the days published by the month-end cutoff (the last business day appears next month).
        f["curve"] = cal.monthly_mean_known(raw["T10Y3M"], "T10Y3M", grid)
    if "GFDEGDQ188S" in raw:
        f["debt_chg"] = K(diff_months(raw["GFDEGDQ188S"], 12), "GFDEGDQ188S")
    df = pd.DataFrame(f).reindex(grid)
    return df


def target_series(
    raw: dict[str, pd.Series], target_sid: str, h: int, cal: ReleaseCalendar | None = None
) -> pd.DataFrame:
    """Target and its resolution date, indexed by forecast origin.

    Definition (identical for every model): at origin t the target is 12-month inflation for the
    observation month τ(t) = t − L + h, where L is the target's nominal publication lag. 'h' is
    therefore exactly how many months beyond the nominally newest observation the forecast looks.
    `resolved` is the origin at which τ(t) was actually published; a training row is usable at
    origin t only if resolved ≤ t. Missing observations (e.g. October 2025 CPI) give NaN targets,
    which are excluded from training and from every model's evaluation alike.
    """
    cal = cal or ReleaseCalendar()
    L = catalog.get(target_sid).publication_lag
    infl = cal.vintages.growth12(raw[target_sid], target_sid)  # never divides levels from different vintages
    rel = cal.release_origin_of(target_sid, infl.index)
    shift = pd.DateOffset(months=L - h)
    out = pd.DataFrame({"target": infl.values, "resolved": rel.values, "obs": infl.index}, index=infl.index + shift)
    out.index.name = "origin"
    return out


def design(features: pd.DataFrame, spec: ModelSpec, pi_col: str) -> pd.DataFrame | None:
    cols = {}
    for c in spec.features:
        if c == "pi":
            cols["pi"] = features[pi_col]
        elif c == "pi_lag12":
            cols["pi_lag12"] = calendar_lag(features[pi_col], 12)  # what was known a year earlier
        elif c in features:
            cols[c] = features[c]
        else:
            return None
    return pd.DataFrame(cols) if cols else pd.DataFrame(index=features.index)


def available_models(features: pd.DataFrame) -> list[ModelSpec]:
    out = []
    for m in MODELS:
        need = [c for c in m.features if c not in ("pi", "pi_lag12")]
        if all(c in features and features[c].notna().sum() > 120 for c in need):
            out.append(m)
    return out


def ols_fit_predict(X: np.ndarray, y: np.ndarray, x_new: np.ndarray) -> tuple[float, float]:
    """OLS with intercept → (prediction, residual sd with dof correction)."""
    Xc = np.column_stack([np.ones(len(X)), X])
    beta, *_ = np.linalg.lstsq(Xc, y, rcond=None)
    resid = y - Xc @ beta
    dof = max(len(y) - Xc.shape[1], 1)
    sd = float(np.sqrt(resid @ resid / dof))
    return float(np.r_[1.0, x_new] @ beta), sd
