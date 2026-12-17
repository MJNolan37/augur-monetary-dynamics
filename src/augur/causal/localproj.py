"""Response Lab: local projections (Jordà, 2005) with explicit identification labels.

    y(t+h) − y(t−1) = α_h + β_h · shock(t) + Σ_j γ_hj · controls(t−j) + e(t+h),   h = 0..H

β_h traces the average response of y, h months after a one-unit shock. Whether that response is
*causal* depends entirely on how the shock is defined, so every result carries an
identification level:

  ASSOCIATIONAL     shock = raw change in X. Includes X's predictable part and anything
                    that moves X and y together. A conditional forecast, not an effect.
  RECURSIVE         shock = the part of X(t) not predicted by lags of X, y and controls.
                    Causal only under a timing assumption: y can't affect X within the month.
                    That is a strong assumption for policy rates, which react to news.
  EXTERNAL          shock = a user-supplied series identified outside Augur (e.g., high-frequency
                    monetary-policy surprises). The identification is as good as that series.

Simulation is not evidence: these are estimates from historical data, with HAC (Newey–West)
bands that account for the overlap of the h-step-ahead errors.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd
import statsmodels.api as sm

from .. import align

LEVELS = {
    "raw": "ASSOCIATIONAL",
    "recursive": "RECURSIVE (timing assumption)",
    "external": "EXTERNAL (as good as the supplied shock)",
}


STATE_MIN = 24  # complete months a state needs at a horizon before its response is reported (v0.2.10, R8-02)


@dataclass
class LPResult:
    irf: pd.DataFrame  # index h: beta, lo, hi, n  (and per-state columns if state-dependent)
    identification: str
    shock_sd: float
    description: str
    unavailable: dict = field(default_factory=dict)  # state column -> why it is not estimable (state-dependent only)


def _identified(X: np.ndarray, j: int) -> bool:
    """Is column j of X identified, i.e. not in the span of the other columns? Columns are scaled to unit norm
    first, so the rank decision does not depend on units."""
    norms = np.linalg.norm(X, axis=0)
    if norms[j] == 0:
        return False
    Z = X[:, norms > 0] / norms[norms > 0]
    k = int(np.flatnonzero(norms > 0).tolist().index(j))
    return np.linalg.matrix_rank(Z) > np.linalg.matrix_rank(np.delete(Z, k, axis=1))


def _monthly_grid(*series) -> pd.DatetimeIndex:
    idx = align.union(*(s.dropna().index for s in series if s is not None))
    return pd.date_range(idx.min(), idx.max(), freq="MS")


def make_shock(
    x: pd.Series,
    y: pd.Series,
    kind: str = "recursive",
    lags: int = 12,
    controls: pd.DataFrame | None = None,
    external: pd.Series | None = None,
) -> pd.Series:
    grid = _monthly_grid(x, y)
    x, y = x.reindex(grid), y.reindex(grid)  # complete grid: every shift below is a calendar shift
    if controls is not None:
        controls = controls.reindex(grid)
    if kind == "external":
        if external is None:
            raise ValueError("external shock series required")
        return external.reindex(_monthly_grid(external)).rename("shock")
    if kind == "raw":
        return x.diff().rename("shock")
    df = align.outer({"x": x, "y": y})
    if controls is not None:
        df = df.join(controls, how="left")
    X = align.outer({f"{c}_l{j}": df[c].shift(j) for c in df.columns for j in range(1, lags + 1)})
    d = align.outer([df["x"], X]).dropna()
    res = sm.OLS(d["x"], sm.add_constant(d.drop(columns="x"))).fit()
    return res.resid.rename("shock")


def local_projection(
    y: pd.Series,
    shock: pd.Series,
    horizons: int = 36,
    control_lags: int = 12,
    controls: pd.DataFrame | None = None,
    state: pd.Series | None = None,
    identification: str = "recursive",
    level: float = 0.90,
    inference: str = "lag_augmented",
) -> LPResult:
    """Estimate β_h for h = 0..horizons. With `state` (boolean, known at t), estimates the
    state-dependent version: separate β_h for state on/off (shock interacted with the state)."""
    from scipy.stats import norm

    z = norm.ppf(0.5 + level / 2)
    grid = _monthly_grid(y, shock)
    y, shock = y.reindex(grid), shock.reindex(grid)  # complete grid: shifts are calendar months
    if controls is not None:
        controls = controls.reindex(grid)
    if state is not None:
        state = state.reindex(grid)
    lagcols = {f"dy_l{j}": y.diff().shift(j) for j in range(1, control_lags + 1)}
    if inference == "lag_augmented":
        # Montiel Olea & Plagborg-Møller (2021): control for the *level* of y at t-1 (one lag beyond the
        # dynamics); then heteroskedasticity-robust (EHW) errors are valid without a HAC bandwidth choice.
        lagcols["y_level_l1"] = y.shift(1)
    lagcols |= {f"sh_l{j}": shock.shift(j) for j in range(1, control_lags + 1)}
    if controls is not None:
        for c in controls:
            for j in range(1, control_lags + 1):
                lagcols[f"{c}_l{j}"] = controls[c].shift(j)
    L = pd.DataFrame(lagcols)
    rows = []
    for h in range(horizons + 1):
        dep = (y.shift(-h) - y.shift(1)).rename("dep")
        parts = [dep, L]
        if state is None:
            parts.append(shock.rename("shock"))
        else:
            s = state.reindex(y.index).astype(float)
            parts += [(shock * s).rename("shock_on"), (shock * (1 - s)).rename("shock_off"), s.rename("state")]
        d = align.outer(parts).dropna()
        if len(d) < 60:
            continue
        X = sm.add_constant(d.drop(columns="dep"))
        row = {"h": h, "n": len(d)}
        names = ["shock"]
        if state is not None:
            # v0.2.10 (review finding R8-02). A state with no complete months at this horizon leaves its interaction
            # column all zero; v0.2.9 let the pseudo-inverse return 0 with a zero-width band, i.e. a confident
            # "no effect" that no data supports. A state's response is now reported only if (a) it has at least
            # STATE_MIN complete months here and (b) its interaction column is identified (not in the span of the
            # other regressors; this also catches a shock that does not vary within the state). Otherwise it is
            # NaN and named in `unavailable`. Its columns are dropped before fitting, so the other state's
            # estimate never relies on a pseudo-inverse.
            n_on, n_off = int((d["state"] == 1).sum()), int((d["state"] == 0).sum())
            row["n_on"], row["n_off"] = n_on, n_off
            names = []
            drop = []
            for name, k in (("shock_on", n_on), ("shock_off", n_off)):
                ok = k >= STATE_MIN and _identified(X.to_numpy(float), X.columns.get_loc(name))
                if ok:
                    names.append(name)
                else:
                    drop.append(name)
                    row[name] = row[f"{name}_lo"] = row[f"{name}_hi"] = np.nan
                    row[f"{name}_why"] = (
                        f"{k} complete months in this state; {STATE_MIN} needed"
                        if k < STATE_MIN
                        else "the shock does not vary independently within this state"
                    )
            if len(names) < 2:  # one state (or none) left: its dummy is collinear with the constant
                drop.append("state")
            X = X.drop(columns=drop)
        if not names:
            rows.append(row)
            continue
        if inference == "lag_augmented":
            m = sm.OLS(d["dep"], X).fit(cov_type="HC1")
        else:
            m = sm.OLS(d["dep"], X).fit(cov_type="HAC", cov_kwds={"maxlags": h + 1})
        row["n"] = int(m.nobs)
        for name in names:
            b, se = m.params[name], m.bse[name]
            row[f"{name}"] = b
            row[f"{name}_lo"], row[f"{name}_hi"] = b - z * se, b + z * se
        rows.append(row)
    if not rows:  # v0.2.6: a short or sparse pair explains itself instead of failing downstream
        raise ValueError("unavailable: no horizon has the 60 complete months a local projection needs")
    irf = pd.DataFrame(rows).set_index("h")
    unavailable = {}
    if state is not None:
        for name in ("shock_on", "shock_off"):
            why = irf.get(f"{name}_why")
            if why is not None and why.notna().any():
                bad = why.dropna()
                unavailable[name] = (
                    f"not estimable at any horizon ({bad.iloc[0]})"
                    if len(bad) == len(irf)
                    else f"not estimable at h = {_ranges(bad.index)} ({bad.iloc[0]})"
                )
        if len(unavailable) == 2 and all(irf[c].isna().all() for c in ("shock_on", "shock_off")):
            raise ValueError(
                f"unavailable: neither state has {STATE_MIN} complete months with an identifiable response "
                f"(at h=0: {irf['n_on'].iloc[0]} in the state, {irf['n_off'].iloc[0]} outside it)"
            )
    desc = (
        f"Response of y over 0–{horizons} months to a one-unit shock; {int(level * 100)}% bands ({inference}). "
        f"Identification: {LEVELS.get(identification, identification)}."
    )
    return LPResult(irf, LEVELS.get(identification, identification), float(shock.std()), desc, unavailable)


def _ranges(hs) -> str:
    """[0,1,2,5,6] -> '0–2, 5–6'."""
    hs, out, start = sorted(int(h) for h in hs), [], None
    for i, h in enumerate(hs):
        if start is None:
            start = h
        if i == len(hs) - 1 or hs[i + 1] != h + 1:
            out.append(f"{start}–{h}" if h != start else f"{h}")
            start = None
    return ", ".join(out)
