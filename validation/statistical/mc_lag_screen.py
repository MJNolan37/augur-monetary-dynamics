"""Monte Carlo: size and power of the lag-searched peak test.

Reproducible (fixed seeds). Runs the *package* implementation (augur.analytics.nulls.peak_test) and,
for comparison, a faithful copy of the v0.2.0 algorithm.

    python validation/statistical/mc_lag_screen.py --reps 1000 --power-reps 300 --out validation/results

Outputs: mc_lag_screen.csv (one row per DGP × n × method × size/power) and mc_lag_screen.md.
Uncertainty: Wilson 95% intervals for every rejection rate (Monte Carlo error, not sampling error
of any real-data estimate).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from provenance import record  # noqa: E402

from augur.analytics.nulls import lag_corrs, peak_test  # noqa: E402

MAX_LAG = 30
ALPHA = 0.05
TRUE_LAG = 12


# ------------------------------------------------------------------------------- data-generating processes
def _ar(n, phi, rng, innov="normal", burn=300):
    e = rng.standard_t(3, n + burn) / np.sqrt(3) if innov == "t3" else rng.normal(size=n + burn)
    x = np.empty_like(e)
    x[0] = e[0]
    for t in range(1, len(e)):
        x[t] = phi * x[t - 1] + e[t]
    return x[burn:]


def dgp(name: str, n: int, rng) -> np.ndarray:
    if name == "iid":
        return rng.normal(size=n)
    if name.startswith("ar") and name[2:].replace(".", "").isdigit():
        return _ar(n, float(name[2:]), rng)
    if name == "yoy":  # 12-month sums of AR(0.5) monthly growth: the overlap structure of y/y rates
        g = _ar(n + 11, 0.5, rng)
        return np.convolve(g, np.ones(12), mode="valid")
    if name == "t3_ar0.9":
        return _ar(n, 0.9, rng, innov="t3")
    if name == "break":  # iid plus one independent level shift (non-stationary stress test)
        x = rng.normal(size=n)
        k = rng.integers(n // 5, 4 * n // 5)
        x[k:] += 1.5
        return x
    raise ValueError(name)


DGPS = ["iid", "ar0.5", "ar0.9", "ar0.97", "yoy", "t3_ar0.9", "break"]
NS = [120, 300, 600]
METHODS = ["legacy_v020", "circular", "prewhiten", "sieve", "phase", "pw_phase", "pw_iaaft"]


def legacy_v020(x, y, rng, n_perm=199, min_shift=36):
    """Faithful copy of v0.2.0 peak_significance (sign=+1): restricted circular shifts, sampled with replacement."""
    n = len(x)
    K = min(MAX_LAG, n // 3)
    obs = lag_corrs(x, y, K).max()
    hi = max(min_shift + 1, n - min_shift)
    shifts = rng.integers(min_shift, hi, size=n_perm)
    S = np.stack([np.roll(x, s) for s in shifts])
    null = lag_corrs(S, y, K).max(axis=1)
    return (1 + np.sum(null >= obs)) / (n_perm + 1)


def one_cell(args):
    dgp_name, n, method, kind, reps, beta, seed = args
    rng = np.random.default_rng(seed)
    rej = 0
    t0 = time.time()
    for _r in range(reps):
        x = dgp(dgp_name, n + TRUE_LAG, rng)
        u = dgp(dgp_name, n + TRUE_LAG, rng)
        if kind == "power":
            # x_use[t] = x[t+12]; y[t] = beta * x[t] + u[t+12] = beta * x_use[t-12] + noise  → X leads Y by 12
            xs = (x - x.mean()) / x.std()
            us = (u - u.mean()) / u.std()
            x_use, y_use = x[TRUE_LAG:], beta * xs[:-TRUE_LAG] + us[TRUE_LAG:]
        else:
            x_use, y_use = x[TRUE_LAG:], u[TRUE_LAG:]
        if method == "legacy_v020":
            p = legacy_v020(x_use, y_use, rng)
        else:
            p = peak_test(x_use, y_use, MAX_LAG, +1, method=method, n_null=199, seed=int(rng.integers(1 << 31)))[
                "p_familywise"
            ]
        rej += p < ALPHA
    return {
        "dgp": dgp_name,
        "n": n,
        "method": method,
        "kind": kind,
        "beta": beta,
        "reps": reps,
        "rejections": int(rej),
        "rate": rej / reps,
        "seconds": round(time.time() - t0, 1),
    }


def wilson(k, n, z=1.96):
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return c - h, c + h


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reps", type=int, default=1000)
    ap.add_argument("--power-reps", type=int, default=300)
    ap.add_argument("--out", default="validation/results")
    ap.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    ap.add_argument("--quick", action="store_true", help="small grid for CI")
    a = ap.parse_args()
    dgps, ns, methods = DGPS, NS, METHODS
    if a.quick:
        dgps, ns, methods = ["iid", "ar0.9", "yoy", "t3_ar0.9"], [300], ["pw_iaaft"]
    jobs = []
    seed = 20261211
    for d in dgps:
        for n in ns:
            for m in methods:
                seed += 1
                jobs.append((d, n, m, "size", a.reps, 0.0, seed))
                if m != "legacy_v020":
                    for beta in (0.26, 0.44):  # true corr ≈ 0.25 and 0.40
                        seed += 1
                        jobs.append((d, n, m, "power", a.power_reps, beta, seed))
    t0 = time.time()
    with ProcessPoolExecutor(max_workers=a.workers) as ex:
        rows = list(ex.map(one_cell, jobs))
    df = pd.DataFrame(rows)
    lo, hi = zip(*[wilson(k, n) for k, n in zip(df["rejections"], df["reps"], strict=True)], strict=True)
    df["ci_low"], df["ci_high"] = lo, hi
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    df.to_csv(out / "mc_lag_screen.csv", index=False)
    meta = record(
        "mc_lag_screen",
        {
            "purpose": "method selection across null methods (fixed 199 draws for every method)",
            "alpha": ALPHA,
            "max_lag": MAX_LAG,
            "true_lag": TRUE_LAG,
            "null_draws": 199,
            "base_seed": 20261211,
            "elapsed_s": round(time.time() - t0, 1),
            "reps_size": a.reps,
            "reps_power": a.power_reps,
        },
    )
    (out / "mc_lag_screen_meta.json").write_text(json.dumps(meta, indent=2))
    size = df[df.kind == "size"].pivot_table(index=["dgp", "n"], columns="method", values="rate")
    print(size.round(3).to_string())
    print(json.dumps(meta))


if __name__ == "__main__":
    main()
