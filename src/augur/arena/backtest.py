"""Rolling-origin, out-of-sample model competition (the Theory Arena).

Information rules (ADR 0003, 0008), enforced in code and tested:
  * Features at origin t hold values *released* by the end of month t (release calendar).
  * A training row (origin s) is usable at origin t only if its target was released by t.
  * Regimes used to slice results use information available at each origin.
  * Combination weights at t use only forecasts that had resolved by t.

Comparability rules (ADR 0009), new in v0.2.1:
  * A *ranking* is computed only on the head-to-head sample: the identical set of forecast
    origins, the identical target definition and the identical horizon for every ranked model.
  * Models that do not cover the evaluation window are excluded from the ranking and reported
    separately, on their own samples, in a table that is explicitly not a ranking.

Not removed: revision look-ahead (first-release mode addresses it) and the analyst's own
look-ahead in choosing models. The roster was fixed before any results were viewed.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .. import align, catalog
from ..analytics.events import realtime_buckets
from ..analytics.leadlag import holm
from ..release_calendar import ReleaseCalendar, recession_label_known, timing_coverage
from . import scoring
from .models import (
    COMPOSITE_FEATURES,
    MODELS,
    TARGETS,
    available_models,
    build_features,
    design,
    target_series,
)

PI_COL = {"CPIAUCSL": "pi_cpi", "PCEPILFE": "pi_core", "PCEPI": "pi_pce"}
NAMES = {m.key: m.name for m in MODELS} | {"ensemble": "Equal-weight ensemble"}
THEORIES = {m.key: m.theory for m in MODELS} | {"ensemble": "Combination"}


@dataclass
class ArenaResult:
    target: str
    h: int
    forecasts: pd.DataFrame  # long: origin, model, mean, sd, actual (all models, all origins)
    h2h_origins: pd.DatetimeIndex  # the common evaluation sample used for every ranking
    summary: pd.DataFrame  # head-to-head ranking (common sample)
    individual: pd.DataFrame  # per-model diagnostics on each model's own sample (NOT a ranking)
    excluded: pd.DataFrame  # models left out of the ranking, and why
    regimes: pd.DataFrame
    rolling: pd.DataFrame
    weights: pd.DataFrame
    regime_flags: pd.DataFrame
    window: tuple[pd.Timestamp, pd.Timestamp]
    notes: list[str] = field(default_factory=list)
    timing: pd.DataFrame = field(default_factory=pd.DataFrame)  # point-in-time verification of inputs


def _m(n: int) -> pd.DateOffset:
    return pd.DateOffset(months=n)


class ArenaUnavailable(ValueError):
    """The requested Arena cannot be computed from the evidence in hand; the message says why."""


def run_arena(
    raw: dict[str, pd.Series],
    target: str = "CPI inflation",
    h: int = 12,
    start_oos: str = "auto",
    min_train: int = 120,
    refit_every: int = 12,
    roll_window: int = 60,
    coverage_required: float = 0.95,
    cal: ReleaseCalendar | None = None,
    vintage_used: dict[str, str] | None = None,
) -> ArenaResult:
    cal = cal or ReleaseCalendar()
    sid = TARGETS[target]
    F = build_features(raw, cal)
    pi_col = PI_COL[sid]
    if pi_col not in F:
        # v0.2.10 (found in the round-8 review, R8-07): a missing target series is an explained "unavailable",
        # not a KeyError; v0.2.9 failed the whole Arena callback (HTTP 500) when CPI was not loaded.
        raise ArenaUnavailable(f"{target} cannot be scored: {sid} is not loaded or has no observations.")
    Y = target_series(raw, sid, h, cal)
    y, resolved = Y["target"], Y["resolved"]
    if y.notna().sum() == 0:
        raise ArenaUnavailable(f"{target} cannot be scored: {cal.vintages.basis(sid)}.")
    specs = available_models(F)
    candidates = F.index[F[pi_col].notna()]
    candidates = candidates[candidates.isin(y.dropna().index)]
    rows = []
    first_origin = {}
    for spec in specs:
        made = []
        if spec.key == "naive":
            err = (y - F[pi_col]).dropna()
            for t in candidates:
                usable = err[(resolved.reindex(err.index) <= t)]
                past = usable.iloc[-min_train:]
                if len(past) >= 36 and np.isfinite(F.loc[t, pi_col]):
                    made.append((t, spec.key, float(F.loc[t, pi_col]), float(np.sqrt(np.mean(past**2)))))
        else:
            X = design(F, spec, pi_col)
            data = align.outer([X, y, resolved])
            beta, sd, fitted_at = None, None, None
            for t in candidates:
                xt = X.loc[t]
                if xt.isna().any():
                    continue
                if fitted_at is None or (t - fitted_at).days >= refit_every * 30.4 - 1:
                    train = data[data["resolved"] <= t].dropna()
                    if len(train) < min_train:
                        continue
                    Xtr, ytr = train[X.columns].to_numpy(float), train["target"].to_numpy(float)
                    Xc = np.column_stack([np.ones(len(Xtr)), Xtr])
                    beta, *_ = np.linalg.lstsq(Xc, ytr, rcond=None)
                    resid = ytr - Xc @ beta
                    sd = float(np.sqrt(resid @ resid / max(len(ytr) - Xc.shape[1], 1)))
                    fitted_at = t
                made.append((t, spec.key, float(np.r_[1.0, xt.to_numpy(float)] @ beta), sd))
        if made:
            first_origin[spec.key] = made[0][0]
            rows += made
    fc = pd.DataFrame(rows, columns=["origin", "model", "mean", "sd"])
    fc["actual"] = fc["origin"].map(y)
    # Three dates per forecast row: when it was made, which month it is about, when its outcome was published.
    fc["obs"] = fc["origin"].map(Y["obs"])
    fc["resolved"] = fc["origin"].map(resolved)
    fc = fc.dropna()

    # ------------------------------------------------------------------ evaluation window
    if not first_origin or fc.empty:
        # v0.2.10 (R8-07): too little target history for any model to train is an explained "unavailable";
        # v0.2.9 reached max() of an empty set and failed the Arena callback (HTTP 500).
        raise ArenaUnavailable(
            f"{target} cannot be scored: no model has {min_train} months of resolved target history to train on."
        )
    wide = fc.pivot(index="origin", columns="model", values="mean")
    if start_oos == "auto":  # latest model start: every model can be ranked
        w0 = max(first_origin.values())
    else:
        w0 = pd.Timestamp(start_oos)
    window_origins = wide.index[wide.index >= w0]
    cover = wide.loc[window_origins].notna().mean()
    eligible = [k for k in wide.columns if cover.get(k, 0) >= coverage_required]
    excluded = pd.DataFrame(
        [
            {
                "model": NAMES.get(k, k),
                "first forecast": first_origin.get(k),
                "coverage of window": round(float(cover.get(k, 0)), 3),
                "reason": f"covers {cover.get(k, 0):.0%} of the evaluation window (needs ≥ {coverage_required:.0%})",
            }
            for k in wide.columns
            if k not in eligible
        ]
    )
    if "naive" not in eligible:
        raise RuntimeError("naive benchmark does not cover the evaluation window")
    # A ranked origin needs a *scoreable* forecast from every ranked model: a finite mean and a finite,
    # positive predictive sd. A zero-variance (degenerate) distribution has an undefined CRPS and log score,
    # so v0.2.4 silently averaged probability scores over fewer dates for that model alone (v0.2.5).
    scoreable = fc[np.isfinite(fc["mean"]) & np.isfinite(fc["sd"]) & (fc["sd"] > 0)]
    valid = scoreable.pivot(index="origin", columns="model", values="mean").reindex(columns=wide.columns)
    point = wide.loc[window_origins, eligible].dropna().index
    h2h = valid.reindex(point)[eligible].dropna().index
    unscoreable = {
        k: int(((fc["model"] == k) & fc["origin"].isin(point) & ~fc.index.isin(scoreable.index)).sum())
        for k in eligible
    }
    unscoreable = {k: v for k, v in unscoreable.items() if v}
    if len(h2h) == 0:
        raise ArenaUnavailable(f"{target}: no origin where every ranked model has a scoreable forecast.")

    # equal-weight ensemble of eligible theory models, on the head-to-head sample only
    theory = [k for k in eligible if k != "naive"]
    if len(theory) >= 2:
        wm = fc.pivot(index="origin", columns="model", values="mean").loc[h2h, theory]
        ws = fc.pivot(index="origin", columns="model", values="sd").loc[h2h, theory]
        ens = pd.DataFrame(
            {
                "origin": h2h,
                "model": "ensemble",
                "mean": wm.mean(axis=1).values,
                "sd": np.sqrt((ws**2).mean(axis=1)).values,
            }
        )
        ens["actual"] = ens["origin"].map(y)
        ens["obs"] = ens["origin"].map(Y["obs"])
        ens["resolved"] = ens["origin"].map(resolved)
        fc = pd.concat([fc, ens], ignore_index=True)
        eligible = eligible + ["ensemble"]
    fc["sqerr"] = (fc["mean"] - fc["actual"]) ** 2
    fc["crps"] = scoring.crps_normal(fc["mean"], fc["sd"], fc["actual"])
    fc["logs"] = scoring.logscore_normal(fc["mean"], fc["sd"], fc["actual"])

    flags = regime_flags(F, pi_col)
    common = fc[fc["origin"].isin(h2h) & fc["model"].isin(eligible)]
    summary = _summary(common, h)
    individual = _individual(fc, h)
    regimes = _regime_table(common, flags)
    rolling = _rolling_ratio(common, roll_window)
    weights = predictive_weights(common[common["model"] != "ensemble"], roll_window, h)
    if not (np.isfinite(common[["sqerr", "crps", "logs"]].to_numpy()).all()):
        raise RuntimeError("internal: a ranked forecast has a non-finite score on the common sample")
    notes = [
        f"Head-to-head sample: {len(h2h)} common forecast origins, {h2h.min():%Y-%m} to {h2h.max():%Y-%m}; "
        f"target: {target}, {h} months beyond the nominally latest observation."
    ]
    if unscoreable:
        notes.append(
            f"{len(point) - len(h2h)} origin(s) left out of the ranking for every model because a forecast "
            "distribution was degenerate (predictive sd = 0, so its CRPS and log score are undefined): "
            + ", ".join(f"{NAMES.get(k, k)} {v}" for k, v in unscoreable.items())
            + ". RMSE, CRPS and log score all use the same remaining origins."
        )
    notes += _availability_notes(summary, regimes)
    if "divisia" not in {s.key for s in specs}:
        notes.append("Divisia M4 not loaded: add data/external/DIVM4.csv to enter it.")
    if not excluded.empty:
        notes.append(f"{len(excluded)} model(s) excluded from the ranking for insufficient coverage (see below).")
    used = {sid} | {s for k in eligible for f in _spec_features(k) for s in FEATURE_SERIES.get(f, ())}
    for s in sorted(used):
        n_na = cal.vintages.unavailable_count(raw[s], s) if s in raw else 0
        if n_na:
            notes.append(
                f"First-release growth unavailable for {n_na} observation(s) of {s}: "
                f"{cal.vintages.basis(s)}. Those months are left out rather than computed across vintages."
            )
    comps = {f: COMPOSITE_FEATURES[f] for k in eligible for f in _spec_features(k) if f in COMPOSITE_FEATURES}
    timing = timing_coverage(
        cal,
        raw,
        sorted(used),
        h2h.min(),
        h2h.max() + pd.DateOffset(months=h),
        vintage_used,
        lookback=FEATURE_LOOKBACK,
        composites=comps,
    )
    if not timing.empty and (timing["real-time inputs"] != "yes").any():
        notes.append(
            "Not a real-time test: some inputs use latest revised values and/or release dates assumed from a "
            "normal schedule (see the release-date coverage table). Fetch ALFRED vintages "
            "(`augur refresh --vintages`) and use first-release mode to tighten it."
        )
    return ArenaResult(
        target,
        h,
        fc,
        h2h,
        summary,
        individual,
        excluded,
        regimes,
        rolling,
        weights,
        flags,
        (h2h.min(), h2h.max()),
        notes,
        timing,
    )


FEATURE_SERIES = {
    "m2_g": ("M2SL",),
    "m2_g_lag6": ("M2SL",),
    "excess": ("M2SL", "GDPC1"),
    "m4_g": ("DIVM4",),
    "credit_gdp_g": ("BUSLOANS", "CONSUMER"),
    "credit_re_g": ("REALLN",),
    "u_gap": ("UNRATE",),
    "real_ff": ("FEDFUNDS", "CPIAUCSL"),
    "curve": ("T10Y3M",),
    "debt_chg": ("GFDEGDQ188S",),
}


# How far back (months) any feature reaches into an input's history, for the evaluation-slice coverage.
FEATURE_LOOKBACK = {"GDPC1": 132, "UNRATE": 120, "M2SL": 18}


def _spec_features(key: str) -> tuple[str, ...]:
    for m in MODELS:
        if m.key == key:
            return m.features
    return ()


def regime_flags(F: pd.DataFrame, pi_col: str) -> pd.DataFrame:
    """Regimes as they could have been identified at each origin (no hindsight): 1.0 = in the regime,
    0.0 = known not to be, NaN = not identifiable at that date.

    v0.2.9 (found in the round-7 review, R7-05): a comparison with a missing input is False, so v0.2.8 put every
    month whose regime could not be known (the real-time money tercile's first 120 months; months before the
    yield-curve series begins) in the "not in regime" group. The Response Lab's state-dependent projections then
    estimated their "off" response partly from months with unknown state. Unknown months are now NaN and are
    left out of both groups, in the Arena's regime table and in the Response Lab.
    """

    def flag(cond: pd.Series, known: pd.Series) -> pd.Series:
        return cond.astype(float).where(known.notna())

    out = pd.DataFrame(index=F.index)
    out["High inflation (>3%)"] = flag(F[pi_col] > 3, F[pi_col])
    # v0.2.10 (R8-03): every regime is always present. A regime whose input series is not loaded is unknown
    # (all NaN), not absent: v0.2.9 left the column out, and the Response Lab then answered a request for
    # "Curve inverted" with the pooled, state-free estimate.
    nan = pd.Series(np.nan, index=F.index)
    if "m2_g" in F:
        b = realtime_buckets(F["m2_g"], 3, 120).reindex(F.index)
        out["Money growth: top tercile (real-time)"] = flag(b == 2, b)
    else:
        out["Money growth: top tercile (real-time)"] = nan
    out["Curve inverted"] = flag(F["curve"] < 0, F["curve"]) if "curve" in F else nan
    return out


REGIME_INPUTS = {  # the series each regime is identified from, for messages
    "High inflation (>3%)": "the inflation measure",
    "Money growth: top tercile (real-time)": "M2SL (money stock)",
    "Curve inverted": "T10Y3M (10-year minus 3-month Treasury spread)",
}


def _summary(common: pd.DataFrame, h: int) -> pd.DataFrame:
    base = common[common["model"] == "naive"].set_index("origin")
    rows = []
    for m, g in common.groupby("model"):
        g = g.set_index("origin").loc[base.index]  # identical origins by construction (asserted in tests)
        dm = scoring.diebold_mariano(g["sqerr"].values, base["sqerr"].values, h) if m != "naive" else {}
        rows.append(
            {
                "key": m,
                "model": NAMES.get(m, m),
                "theory": THEORIES.get(m, ""),
                "n": len(g),
                "first": g.index.min(),
                "last": g.index.max(),
                "RMSE": np.sqrt(g["sqerr"].mean()),
                "RMSE vs naive": np.sqrt(g["sqerr"].mean() / base["sqerr"].mean()),
                "CRPS": g["crps"].mean(),
                "log score": g["logs"].mean(),
                "80% coverage": scoring.coverage(g["mean"], g["sd"], g["actual"]),
                "DM p vs naive": dm.get("p", np.nan),
                "DM status": "" if m == "naive" else (dm.get("reason") or "ok"),
            }
        )
    out = pd.DataFrame(rows)
    mask = out["key"] != "naive"
    out["DM p (Holm)"] = np.nan
    out.loc[mask, "DM p (Holm)"] = holm(out.loc[mask, "DM p vs naive"].to_numpy())
    out = out.sort_values("CRPS").reset_index(drop=True)
    out.insert(0, "rank", range(1, len(out) + 1))
    return out


REGIME_MIN = 24  # common origins a regime needs before its RMSE ratios are reported


def _availability_notes(summary: pd.DataFrame, regimes: pd.DataFrame) -> list[str]:
    """Say which statistics could not be computed, and why (v0.2.9, review findings R7-01 and R7-02).

    A blank cell is not an explanation: the CLI, the dashboard and the HTML report all print these notes.
    """
    notes = []
    comp = summary[summary["key"] != "naive"]
    gone = comp[comp["DM p vs naive"].isna()]
    if len(gone):
        reasons = gone["DM status"].unique()
        if len(gone) == len(comp):
            notes.append(
                f"Diebold–Mariano tests unavailable for all {len(comp)} models ({'; '.join(reasons)}): raw and "
                "Holm p-values are n/a, so this sample cannot say whether any model is more or less accurate "
                "than naive. The ranking itself is descriptive."
            )
        else:
            who = "; ".join(f"{r['model']} ({r['DM status']})" for _, r in gone.iterrows())
            notes.append(
                f"Diebold–Mariano test unavailable for {len(gone)} of {len(comp)} models: {who}. Their p-values "
                "are n/a. Holm still counts them in the family (as if p = 1), so the other adjusted values are "
                "conservative."
            )
    if not regimes.empty and "n months" in regimes:
        n = regimes["n months"].astype(int)
        if (n < REGIME_MIN).all():
            notes.append(
                f"Regime breakdown unavailable: no regime has {REGIME_MIN} or more common origins "
                f"(largest {int(n.max())})."
            )
        elif (n < REGIME_MIN).any():
            notes.append(
                f"{int((n < REGIME_MIN).sum())} of {len(n)} regime rows have fewer than {REGIME_MIN} common "
                "origins and are left blank."
            )
    return notes


def _individual(fc: pd.DataFrame, h: int) -> pd.DataFrame:
    """Each model on its own maximum history (paired with naive on the same origins). Not comparable across rows."""
    base = fc[fc["model"] == "naive"].set_index("origin")["sqerr"]
    rows = []
    for m, g in fc.groupby("model"):
        s = g.set_index("origin")
        both = s.index.intersection(base.index)
        rows.append(
            {
                "model": NAMES.get(m, m),
                "first": s.index.min(),
                "last": s.index.max(),
                "n": len(s),
                "RMSE vs naive (own sample)": np.sqrt(s.loc[both, "sqerr"].mean() / base.loc[both].mean()),
                "CRPS (own sample)": s["crps"].mean(),
            }
        )
    return pd.DataFrame(rows).sort_values("first").reset_index(drop=True)


def _regime_table(common: pd.DataFrame, flags: pd.DataFrame) -> pd.DataFrame:
    base = common[common["model"] == "naive"].set_index("origin")["sqerr"]
    out = {}
    for col in flags:
        for state in (True, False):
            idx = base.index.intersection(flags.index[flags[col] == float(state)])  # unknown (NaN) in neither
            label = f"{col}: {'yes' if state else 'no'}"
            row = {}
            if len(idx) >= REGIME_MIN:
                for m, g in common.groupby("model"):
                    s = g.set_index("origin")["sqerr"]
                    row[NAMES.get(m, m)] = np.sqrt(s.loc[idx].mean() / base.loc[idx].mean())
            row["n months"] = len(idx)
            out[label] = row
    return pd.DataFrame(out).T


def _by_resolution(common: pd.DataFrame, col: str, window: int, how: str) -> pd.DataFrame:
    """Trailing statistic over the last `window` *resolved* forecasts, as known at each month.

    Forecasts enter only in the month their outcome was published (`resolved`), never at origin + h.
    Outcomes that resolve in the same month enter together. Between resolutions the statistic is
    carried forward unchanged, because nothing new was learned.
    """
    if common.empty:
        return pd.DataFrame()
    wide = common.pivot(index="origin", columns="model", values=col)
    res = common.drop_duplicates("origin").set_index("origin")["resolved"].reindex(wide.index)
    order = pd.DataFrame({"resolved": res.to_numpy(), "org": wide.index.to_numpy()}).sort_values(["resolved", "org"])
    w = wide.loc[pd.DatetimeIndex(order["org"])]
    roll = w.rolling(window, min_periods=window // 2)
    stat = roll.sum() if how == "sum" else roll.mean()
    stat["resolved"] = order["resolved"].to_numpy()
    at_month = stat.groupby("resolved").last()  # state after every outcome published that month
    grid = pd.date_range(at_month.index.min(), at_month.index.max(), freq="MS")
    return at_month.reindex(grid).ffill()


def _rolling_ratio(common: pd.DataFrame, window: int) -> pd.DataFrame:
    """Rolling RMSE ratio vs naive on the common sample, updated only when outcomes resolve."""
    m = _by_resolution(common, "sqerr", window, "mean")
    if m.empty or "naive" not in m:
        return pd.DataFrame()
    return np.sqrt(m.div(m["naive"], axis=0)).drop(columns="naive").dropna(how="all")


def predictive_weights(fc: pd.DataFrame, window: int = 60, h: int = 12) -> pd.DataFrame:
    """Rolling predictive-likelihood weights from resolved forecasts, tempered by 1/h for overlap.

    Weights change only in months when outcomes are published. A weight measures recent
    forecast-density performance, not the probability that a theory is true.
    """
    cum = _by_resolution(fc, "logs", window, "sum")
    if cum.empty:
        return pd.DataFrame()
    cum = cum.dropna() / max(h, 1)
    z = cum.sub(cum.max(axis=1), axis=0)
    w = np.exp(z)
    return w.div(w.sum(axis=1), axis=0).dropna()


# ----------------------------------------------------------------- recession probabilities, OOS
def recession_backtest(
    spread: pd.Series,
    usrec: pd.Series,
    h: int = 12,
    start_oos: str = "1990-01-01",
    min_train: int = 180,
    cal: ReleaseCalendar | None = None,
    sid: str = "T10Y3M",
) -> dict:
    """Expanding-window probit, honest about when NBER dates were known.

    A training row (spread at s, recession status at s+h) is usable at origin t only if the
    status of month s+h was knowable at t: at least 12 months elapsed *and* the governing NBER
    turning point had been announced (release_calendar.NBER_ANNOUNCEMENTS). The model is refit
    every January.
    """
    import statsmodels.api as sm
    from scipy.stats import norm

    # At origin t: mean of the month-t days published by month end (v0.2.4; the last business day is
    # published the next month). A non-daily spread is used as its monthly mean.
    cal = cal or ReleaseCalendar()
    daily = sid in catalog.CATALOG and catalog.get(sid).freq == "D"
    s = cal.monthly_mean_known(spread, sid) if daily else spread.resample("MS").mean()
    s = s.resample("MS").last() if len(s) else s
    r = usrec.resample("MS").last()
    df = pd.DataFrame({"spread": s, "y": r.shift(-h)})  # complete monthly grid: shift = calendar months
    df["label_month"] = df.index + _m(h)
    rows, beta, base_rate = [], None, np.nan
    for t in df.index[df.index >= pd.Timestamp(start_oos)]:
        if pd.isna(df.loc[t, "spread"]) or pd.isna(df.loc[t, "y"]):
            continue
        if beta is None or t.month == 1:
            cand = df[(df.index <= t) & df["y"].notna() & df["spread"].notna()]
            known = cand[[recession_label_known(m, t) for m in cand["label_month"]]]
            if len(known) >= min_train and known["y"].nunique() == 2:
                try:
                    beta = sm.Probit(known["y"], sm.add_constant(known["spread"])).fit(disp=False).params.values
                    base_rate = known["y"].mean()
                except Exception:
                    pass
        if beta is None:
            continue
        rows.append((t, float(norm.cdf(beta[0] + beta[1] * df.loc[t, "spread"])), base_rate, df.loc[t, "y"]))
    out = pd.DataFrame(rows, columns=["origin", "p", "climatology", "y"]).set_index("origin")
    if out.empty:
        return {"forecasts": out}
    bs, bc = scoring.brier(out["p"], out["y"]), scoring.brier(out["climatology"], out["y"])
    return {
        "forecasts": out,
        "brier": bs,
        "brier_climatology": bc,
        "brier_skill": 1 - bs / bc if bc > 0 else np.nan,
        "reliability": scoring.reliability(out["p"], out["y"]),
        "n": len(out),
        "events": int(out["y"].sum()),
    }
