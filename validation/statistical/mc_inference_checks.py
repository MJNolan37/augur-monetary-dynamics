"""Adversarial Monte Carlo beyond the lag screen: does each *other* inferential output control false positives?

    python validation/statistical/mc_inference_checks.py --reps 500 --out validation/results

1. Granger tests (Lead–Lag Lab) on first differences of independent, overlapping y/y series.
2. Diebold–Mariano test (Arena) for two forecasts with *equal* expected loss and overlapping
   12-step errors, at Arena-like sample sizes.
3. Local-projection bands (Response Lab): coverage of the true zero response when the shock is
   independent of the outcome.
All use the package implementations. Uncertainty: Wilson 95% intervals.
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
from mc_lag_screen import dgp, wilson  # noqa: E402
from provenance import record  # noqa: E402

from augur.analytics.leadlag import granger_display  # noqa: E402
from augur.arena.scoring import diebold_mariano  # noqa: E402
from augur.causal.localproj import local_projection  # noqa: E402


def _idx(n):
    return pd.date_range("1970-01-01", periods=n, freq="MS")


def granger_cell(args):
    name, n, reps, seed = args
    rng = np.random.default_rng(seed)
    rej12 = rej_min_raw = rej_min_holm = 0
    for _ in range(reps):
        x = pd.Series(dgp(name, n, rng), index=_idx(n))
        y = pd.Series(dgp(name, n, rng), index=_idx(n))
        g = granger_display(x, y)  # exactly the table the app displays, Holm across its five lags
        rej12 += g.loc[12, "p"] < 0.05
        rej_min_raw += g["p"].min() < 0.05
        rej_min_holm += g["p (Holm, across lags)"].min() < 0.05
    return [
        {"check": "granger", "dgp": name, "n": n, "statistic": s, "reps": reps, "rejections": int(k)}
        for s, k in [
            ("lag-12 F test", rej12),
            ("min p over displayed lags (raw)", rej_min_raw),
            ("min p over displayed lags (Holm)", rej_min_holm),
        ]
    ]


def dm_cell(args):
    T, h, reps, seed = args
    rng = np.random.default_rng(seed)
    rej = 0
    for _ in range(reps):
        # overlapping h-step errors: MA(h-1) sums of iid shocks; two models, equal loss in expectation
        ea = np.convolve(rng.normal(size=T + h - 1), np.ones(h), "valid") / np.sqrt(h)
        eb = np.convolve(rng.normal(size=T + h - 1), np.ones(h), "valid") / np.sqrt(h)
        rej += diebold_mariano(ea**2, eb**2, h)["p"] < 0.05
    return [
        {
            "check": "diebold-mariano",
            "dgp": f"h={h}",
            "n": T,
            "statistic": "two-sided p<0.05",
            "reps": reps,
            "rejections": int(rej),
        }
    ]


def lp_cell(args):
    n, reps, seed = args
    rng = np.random.default_rng(seed)
    cover = {0: 0, 6: 0, 12: 0, 24: 0}
    for _ in range(reps):
        y = pd.Series(dgp("ar0.9", n, rng), index=_idx(n))
        shock = pd.Series(rng.normal(size=n), index=_idx(n))  # independent: the true response is 0
        irf = local_projection(y, shock, 24, identification="external").irf
        for h in cover:
            cover[h] += irf.loc[h, "shock_lo"] <= 0 <= irf.loc[h, "shock_hi"]
    return [
        {
            "check": "local-projection 90% band",
            "dgp": "y AR(0.9), independent shock",
            "n": n,
            "statistic": f"covers 0 at h={h}",
            "reps": reps,
            "rejections": int(reps - c),
        }
        for h, c in cover.items()
    ]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reps", type=int, default=500)
    ap.add_argument("--out", default="validation/results")
    ap.add_argument("--workers", type=int, default=2)
    a = ap.parse_args()
    seed = 20261212
    jobs = []
    with ProcessPoolExecutor(a.workers) as ex:
        futs = [ex.submit(granger_cell, (d, 400, a.reps, seed + i)) for i, d in enumerate(["iid", "ar0.5", "yoy"])]
        futs += [ex.submit(dm_cell, (T, 12, a.reps * 2, seed + 10 + T)) for T in (120, 240, 400)]
        futs += [ex.submit(lp_cell, (400, a.reps, seed + 99))]
        for f in futs:
            jobs += f.result()
    df = pd.DataFrame(jobs)
    df["rate"] = df["rejections"] / df["reps"]
    lo, hi = zip(*[wilson(k, n) for k, n in zip(df["rejections"], df["reps"], strict=True)], strict=True)
    df["ci_low"], df["ci_high"] = lo, hi
    df["nominal"] = np.where(df["check"].str.startswith("local"), 0.10, 0.05)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    df.to_csv(out / "mc_inference_checks.csv", index=False)
    (out / "mc_inference_checks_meta.json").write_text(
        json.dumps(
            record("mc_inference_checks", {"base_seed": seed, "reps": a.reps}),
            indent=2,
        )
    )
    print(
        df[["check", "dgp", "n", "statistic", "rate", "ci_low", "ci_high", "nominal"]].round(3).to_string(index=False)
    )


if __name__ == "__main__":
    main()
