"""Application-path Monte Carlo: size, power and availability through the same entry point the app uses.

    python validation/statistical/mc_application_path.py --reps 300 --power-reps 150

Calls augur.analytics.leadlag.peak_significance with month-start-dated pandas Series (not raw arrays),
under three calendar conditions:
  complete     no missing months
  one_gap      one interior month's row removed at random (the longest consecutive run is used)
  alternate    every other month removed (no two consecutive months: must be 'unavailable')
"""

from __future__ import annotations

import argparse
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import inspect  # noqa: E402

from mc_lag_screen import dgp, wilson  # noqa: E402
from provenance import record  # noqa: E402

from augur.analytics.leadlag import peak_significance  # noqa: E402

RUNTIME_DRAWS = inspect.signature(peak_significance).parameters["n_perm"].default
RUNTIME_METHOD = inspect.signature(peak_significance).parameters["method"].default

N, LAG = 300, 12


def _series(v, start="1980-01-01"):
    return pd.Series(v, index=pd.date_range(start, periods=len(v), freq="MS"))


def cell(args):
    name, calendar, kind, reps, seed = args
    rng = np.random.default_rng(seed)
    rej = avail = 0
    ns = []
    for r in range(reps):
        x = dgp(name, N + LAG, rng)
        u = dgp(name, N + LAG, rng)
        if kind == "power":
            xs, us = (x - x.mean()) / x.std(), (u - u.mean()) / u.std()
            xv, yv = x[LAG:], 0.44 * xs[:-LAG] + us[LAG:]
        else:
            xv, yv = x[LAG:], u[LAG:]
        xs_, ys_ = _series(xv), _series(yv)
        if calendar == "one_gap":
            gap = xs_.index[rng.integers(60, N - 60)]
            xs_, ys_ = xs_.drop(gap), ys_.drop(gap)
        elif calendar == "alternate":
            xs_, ys_ = xs_.iloc[::2], ys_.iloc[::2]
        out = peak_significance(xs_, ys_, 30, +1, seed=r)  # runtime defaults: method and null draws
        ns.append(out["n"])
        if np.isfinite(out["p_familywise"]):
            avail += 1
            rej += out["p_familywise"] < 0.05 and (kind == "size" or abs(out["lag"] - LAG) <= 1)
    return {
        "dgp": name,
        "calendar": calendar,
        "kind": kind,
        "reps": reps,
        "available": avail,
        "rejections": int(rej),
        "median_n": float(np.median(ns)),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reps", type=int, default=300)
    ap.add_argument("--power-reps", type=int, default=150)
    ap.add_argument("--out", default="validation/results")
    ap.add_argument("--workers", type=int, default=2)
    a = ap.parse_args()
    seed = 20261213
    jobs = []
    for d in ("iid", "ar0.9", "yoy"):
        for cal in ("complete", "one_gap", "alternate"):
            seed += 1
            jobs.append((d, cal, "size", a.reps if cal != "alternate" else 50, seed))
            if cal != "alternate":
                seed += 1
                jobs.append((d, cal, "power", a.power_reps, seed))
    with ProcessPoolExecutor(a.workers) as ex:
        rows = list(ex.map(cell, jobs))
    df = pd.DataFrame(rows)
    df["rate"] = np.where(df["available"] > 0, df["rejections"] / df["available"].clip(lower=1), np.nan)
    ci = [wilson(k, n) if n else (np.nan, np.nan) for k, n in zip(df["rejections"], df["available"], strict=True)]
    df["ci_low"], df["ci_high"] = [c[0] for c in ci], [c[1] for c in ci]
    df["availability"] = df["available"] / df["reps"]
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    df.to_csv(out / "mc_application_path.csv", index=False)
    meta = record(
        "mc_application_path",
        {
            "base_seed": 20261213,
            "n": N,
            "lag": LAG,
            "entry_point": "leadlag.peak_significance (runtime defaults)",
            "null_draws": RUNTIME_DRAWS,
            "method": RUNTIME_METHOD,
            "reps_size": a.reps,
            "reps_power": a.power_reps,
        },
    )
    (out / "mc_application_path_meta.json").write_text(json.dumps(meta, indent=2))
    print(
        df[["dgp", "calendar", "kind", "reps", "availability", "median_n", "rate", "ci_low", "ci_high"]]
        .round(3)
        .to_string(index=False)
    )


if __name__ == "__main__":
    main()
