"""Proper scoring rules and forecast-comparison tests."""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats

from .. import align


def crps_normal(mu, sigma, y):
    """Closed-form CRPS of N(mu, sigma²) at outcome y (lower is better; same units as y)."""
    mu, sigma, y = np.asarray(mu, float), np.asarray(sigma, float), np.asarray(y, float)
    z = (y - mu) / sigma
    return sigma * (z * (2 * stats.norm.cdf(z) - 1) + 2 * stats.norm.pdf(z) - 1 / np.sqrt(np.pi))


def logscore_normal(mu, sigma, y):
    """Log predictive density (higher is better)."""
    return stats.norm.logpdf(np.asarray(y, float), np.asarray(mu, float), np.asarray(sigma, float))


def coverage(mu, sigma, y, level: float = 0.8) -> float:
    z = stats.norm.ppf(0.5 + level / 2)
    y, mu, sigma = map(lambda a: np.asarray(a, float), (y, mu, sigma))
    return float(np.mean(np.abs(y - mu) <= z * sigma))


def pit(mu, sigma, y):
    """Probability integral transform: uniform on [0, 1] if the forecast density is calibrated."""
    return stats.norm.cdf(np.asarray(y, float), np.asarray(mu, float), np.asarray(sigma, float))


def diebold_mariano(loss_a: np.ndarray, loss_b: np.ndarray, h: int) -> dict:
    """DM test of equal predictive accuracy with the Harvey–Leybourne–Newbold correction.

    d = loss_a − loss_b. Negative mean d means model A is more accurate. h-step forecasts made
    monthly have errors that overlap by h−1 months, so the long-run variance uses h−1
    autocovariances (rectangular kernel, falling back to Bartlett if it goes non-positive).
    """
    d = np.asarray(loss_a, float) - np.asarray(loss_b, float)
    d = d[np.isfinite(d)]
    T = len(d)

    def unavailable(why: str) -> dict:
        return {"dm": np.nan, "p": np.nan, "mean_diff": np.nan, "n": T, "reason": why}

    if T < 24:
        return unavailable(f"only {T} common forecast origins; the test needs 24")
    dbar = d.mean()
    dc = d - dbar
    gam = [dc @ dc / T] + [dc[k:] @ dc[:-k] / T for k in range(1, h)]
    lrv = gam[0] + 2 * sum(gam[1:])
    if lrv <= 0:
        lrv = gam[0] + 2 * sum((1 - k / h) * g for k, g in enumerate(gam[1:], start=1))
    # Degenerate loss differentials (v0.2.9, R7-01 review): identical errors give 0/0, and a constant non-zero
    # differential gives a zero long-run variance and an infinite statistic, i.e. p = 0. Neither is evidence
    # the DM distribution describes, so both are unavailable rather than NaN or a "perfect" rejection. The
    # variance is compared with the scale of d itself, so the rule does not depend on the units of the losses.
    if not np.isfinite(lrv) or lrv <= 1e-12 * max(float(np.mean(d * d)), np.finfo(float).tiny):
        return unavailable("loss differential has no variation (identical or constant forecast errors)")
    radicand = (T + 1 - 2 * h + h * (h - 1) / T) / T
    if radicand <= 0:
        return unavailable(f"Harvey–Leybourne–Newbold correction undefined for {T} origins at h = {h}")
    stat = dbar / np.sqrt(lrv / T) * np.sqrt(radicand)
    if not np.isfinite(stat):
        return unavailable("statistic is not finite")
    p = 2 * stats.t.sf(abs(stat), df=T - 1)
    return {"dm": float(stat), "p": float(p), "mean_diff": float(dbar), "n": T, "reason": ""}


def format_p(v):
    """How a p-value is shown (v0.2.9): an unavailable test reads "n/a", a p-value below 0.0005 reads "<0.001"
    (rounding it would print 0.0, i.e. a claim of p = 0), anything else is rounded to three decimals."""
    if v is None or v != v:
        return "n/a"
    return "<0.001" if v < 0.0005 else round(float(v), 3)


def brier(p, y) -> float:
    p, y = np.asarray(p, float), np.asarray(y, float)
    return float(np.mean((p - y) ** 2))


def reliability(p: pd.Series, y: pd.Series, bins=(0, 0.05, 0.1, 0.2, 0.35, 0.5, 1.0)) -> pd.DataFrame:
    """Reliability table: within each forecast-probability bin, how often did the event happen?"""
    df = align.outer({"p": p, "y": y}).dropna()
    df["bin"] = pd.cut(df["p"], bins, include_lowest=True)
    g = df.groupby("bin", observed=True)
    return pd.DataFrame({"mean forecast": g["p"].mean(), "observed freq": g["y"].mean(), "n": g.size()})
