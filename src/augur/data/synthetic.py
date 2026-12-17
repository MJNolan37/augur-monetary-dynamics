"""Synthetic demo data with a *known* causal structure.

Purpose: (1) let the app run offline, clearly labeled DEMO; (2) give the tests
ground truth. Never mistake this for real data: every value is invented.

Planted structure (tests check that the analytics recover it):
  * Inflation follows M2 growth with an 18-month lag.
  * log(velocity) rises with the 3-month T-bill rate (opportunity cost).
  * Nominal GDP = M2 x velocity exactly, so MV = PY holds by construction.
  * Recessions are drawn from a probit on the 10y-3m spread 12 months earlier.
  * Units match FRED (WALCL/WTREGEN in millions, RRPONTSYD in billions).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

PLANTED_INFLATION_LAG = 18
PLANTED_INFLATION_BETA = 0.5
PLANTED_VELOCITY_SEMI_ELASTICITY = 0.04  # d log V / d (T-bill, pct pts)
PLANTED_PROBIT = (-0.6, -0.65)
MISSING_OBSERVATIONS = {"CPIAUCSL": ["2025-10-01"], "UNRATE": ["2025-10-01"]}  # P(rec) = Phi(a + b * spread_{t-12})


def _ar1(n, mu, phi, sigma, rng, start=None):
    x = np.empty(n)
    x[0] = mu if start is None else start
    for t in range(1, n):
        x[t] = mu + phi * (x[t - 1] - mu) + rng.normal(0, sigma)
    return x


def generate(seed: int = 7, start: str = "1960-01-01", end: str = "2026-10-01") -> dict[str, pd.Series]:
    from scipy.stats import norm

    rng = np.random.default_rng(seed)
    idx = pd.date_range(start, end, freq="MS")
    n = len(idx)
    L = PLANTED_INFLATION_LAG

    # Money growth (annualized %), with stylized episodes
    gm = _ar1(n, 6.5, 0.93, 1.1, rng)
    for d, bump in [
        ("1971-01", 3.0),
        ("1976-01", 2.5),
        ("2001-06", 2.0),
        ("2008-10", 3.0),
        ("2020-04", 20.0),
        ("2022-06", -11.0),
    ]:
        k = idx.get_loc(pd.Timestamp(d))
        gm[k : k + 12] += bump * np.exp(-np.arange(min(12, n - k)) / 6)
    m2 = 300 * np.exp(np.cumsum(gm / 1200))

    # Inflation lags money growth by L months
    pi = 1.5 + PLANTED_INFLATION_BETA * np.r_[np.full(L, 6.5), gm[:-L]] + _ar1(n, 0, 0.6, 0.9, rng)
    cpi = 30 * np.exp(np.cumsum(pi / 1200))

    # Rates
    pi12 = pd.Series(pi).rolling(12, min_periods=1).mean().values  # markets price trend inflation
    tbill = np.clip(0.8 * pi12 + _ar1(n, 0.5, 0.97, 0.35, rng), 0.03, None)
    spread = _ar1(n, 1.4, 0.95, 0.35, rng)
    gs10 = tbill + spread
    gs2 = tbill + 0.35 * spread + rng.normal(0, 0.1, n)
    ff = np.clip(tbill + 0.15 + rng.normal(0, 0.08, n), 0.05, None)

    # Velocity: opportunity-cost money demand
    logv = 0.35 + PLANTED_VELOCITY_SEMI_ELASTICITY * tbill + _ar1(n, 0, 0.9, 0.01, rng)
    vel = np.exp(logv)
    ngdp_m = m2 * vel  # monthly SAAR-equivalent nominal GDP

    # Recessions: probit on spread 12 months earlier, persisted for realism
    a, b = PLANTED_PROBIT
    p = norm.cdf(a + b * np.r_[np.full(12, 1.4), spread[:-12]])
    rec = np.zeros(n)
    t = 0
    while t < n:
        if rng.random() < p[t] / 9:  # onset hazard
            dur = rng.integers(6, 16)
            rec[t : t + dur] = 1
            t += dur + 24
        else:
            t += 1

    # Credit: loans follow money growth and the lagged curve
    gl = 0.8 * gm + 0.9 * np.r_[np.full(6, 1.4), spread[:-6]] + rng.normal(0, 1.0, n)
    loans = 200 * np.exp(np.cumsum(gl / 1200))
    sloos = -12 * np.r_[np.full(3, 1.4), spread[:-3]] + 18 + rng.normal(0, 6, n)

    S = lambda v, name: pd.Series(v, index=idx, name=name)
    out: dict[str, pd.Series] = {}
    out["M2SL"] = S(m2, "M2SL")
    m1 = m2 * 0.3
    brk = idx >= "2020-05-01"
    m1[brk] = m2[brk] * 0.88  # planted reclassification break
    out["M1SL"] = S(m1, "M1SL")
    out["BOGMBASE"] = S(m2 * 0.15 * 1000 * (1 + 1.8 * (idx >= "2008-10-01")), "BOGMBASE")
    out["CPIAUCSL"] = S(cpi, "CPIAUCSL")
    out["PCEPILFE"] = S(cpi * 0.95 * np.exp(rng.normal(0, 0.002, n).cumsum() * 0.1), "PCEPILFE")
    out["TB3MS"] = S(tbill, "TB3MS")
    out["FEDFUNDS"] = S(ff, "FEDFUNDS")
    out["GS10"] = S(gs10, "GS10")
    out["GS2"] = S(gs2, "GS2")
    out["USREC"] = S(rec, "USREC")
    out["UNRATE"] = S(
        np.clip(
            5 + 3 * pd.Series(rec).rolling(18, min_periods=1).mean().values + _ar1(n, 0, 0.98, 0.12, rng), 2.5, None
        ),
        "UNRATE",
    )
    out["INDPRO"] = S(20 * np.exp(np.cumsum((2.5 - 9 * rec + rng.normal(0, 3, n)) / 1200)), "INDPRO")
    out["BUSLOANS"] = S(loans * 0.25, "BUSLOANS")
    out["CONSUMER"] = S(loans * 0.2 * np.exp(np.cumsum(rng.normal(0, 0.002, n))), "CONSUMER")
    # Asset-directed credit: no planted link to inflation (a placebo for the credit-split test)
    out["REALLN"] = S(90 * np.exp(np.cumsum(_ar1(n, 6.5, 0.95, 1.2, rng) / 1200)), "REALLN")
    q = idx.month.isin([1, 4, 7, 10])
    out["DRTSCILM"] = S(sloos, "DRTSCILM")[q & (idx >= "1990-01-01")]

    # Quarterly national accounts: quarter averages, so GDP/M2 is exact on that basis
    qi = lambda v: pd.Series(v, index=idx).resample("QS").mean()
    gdp_q = qi(ngdp_m)
    out["GDP"] = gdp_q.rename("GDP")
    out["GDPDEF"] = (qi(cpi) / qi(cpi).iloc[-1] * 125).rename("GDPDEF")
    out["PCEPI"] = S(cpi * 0.9, "PCEPI")
    out["GDPC1"] = (gdp_q / qi(cpi) * 100).rename("GDPC1")
    out["M2V"] = (gdp_q / qi(m2)).rename("M2V")
    out["GFDEGDQ188S"] = pd.Series(
        np.clip(35 + np.cumsum(rng.normal(0.25, 1.2, len(gdp_q))), 25, None), index=gdp_q.index, name="GFDEGDQ188S"
    )

    # Higher-frequency series (forward-filled monthly + noise)
    def to_freq(monthly: np.ndarray, freq: str, name: str, start_at: str, noise: float = 0.0):
        s = pd.Series(monthly, index=idx)[start_at:]
        f = s.resample(freq).ffill()
        f = f * (1 + rng.normal(0, noise, len(f))) if noise else f
        return f.rename(name)

    out["T10Y3M"] = to_freq(spread, "B", "T10Y3M", "1982-01-01")
    out["BAA10Y"] = to_freq(
        1.8 + 0.6 * pd.Series(rec).rolling(6, min_periods=1).mean().values - 0.15 * spread, "B", "BAA10Y", "1986-01-01"
    )
    out["NFCI"] = to_freq(
        -0.4 + 1.2 * pd.Series(rec).rolling(6, min_periods=1).mean().values - 0.1 * spread,
        "W-FRI",
        "NFCI",
        "1971-01-01",
    )
    out["TOTLL"] = to_freq(loans, "W-WED", "TOTLL", "1973-01-01", 0.001)

    # Plumbing (FRED units: millions for WALCL/WTREGEN/WRESBAL, billions for RRP)
    bs = np.where(idx < "2008-09-01", 900, 900 + 3200 * np.clip((idx.year - 2008) / 6, 0, 1))
    bs = np.where(idx >= "2020-03-01", bs + 4800 * np.clip((idx - pd.Timestamp("2020-03-01")).days / 600, 0, 1), bs)
    bs = np.where(idx >= "2022-06-01", bs - 2100 * np.clip((idx - pd.Timestamp("2022-06-01")).days / 1000, 0, 1), bs)
    tga = np.where(idx < "2015-01-01", 100, 450) + rng.normal(0, 60, n).clip(-90)
    rrp = np.where(
        (idx >= "2021-03-01") & (idx < "2024-12-01"),
        2200 * np.sin(np.pi * np.clip((idx - pd.Timestamp("2021-03-01")).days / 1370, 0, 1)),
        5,
    )
    rrp = np.clip(rrp + rng.normal(0, 20, n), 0, None)
    out["WALCL"] = to_freq(bs * 1000, "W-WED", "WALCL", "2002-12-18")
    out["WTREGEN"] = to_freq(tga * 1000, "W-WED", "WTREGEN", "2002-12-18")
    out["RRPONTSYD"] = to_freq(rrp, "B", "RRPONTSYD", "2013-09-23")
    out["WRESBAL"] = to_freq((bs - tga - rrp - 800).clip(10) * 1000, "W-WED", "WRESBAL", "2002-12-18")
    spx = np.exp(np.cumsum((7 - 25 * rec + rng.normal(0, 15, n)) / 1200))
    spx = spx / spx[idx.get_loc(pd.Timestamp("2016-12-01"))] * 2250
    out["SP500"] = to_freq(spx, "B", "SP500", "2016-12-01")

    # Real-world data gaps, mirrored so that demo mode and the tests exercise them:
    # BLS published no October 2025 CPI and no October 2025 household-survey unemployment rate
    # (2025 lapse in appropriations). FRED omits these observations; so does the synthetic world.
    for sid in MISSING_OBSERVATIONS:
        for d in MISSING_OBSERVATIONS[sid]:
            out[sid] = out[sid].drop(pd.Timestamp(d), errors="ignore")
    for k, s in out.items():
        s.index.name = "date"
        out[k] = s.rename(k).astype(float)
    return out
