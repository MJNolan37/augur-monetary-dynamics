"""Gate 3 — statistical validity (fast checks; the full Monte Carlo lives in validation/statistical/).

v0.2.0's suite only checked that planted effects were *found* (positive controls). These tests
also require that absent effects are *not* found (negative controls), at a controlled rate.
"""

import sys
from pathlib import Path

import numpy as np
import pytest

from augur.analytics import nulls
from augur.analytics.leadlag import holm

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "validation" / "statistical"))
from mc_lag_screen import dgp, legacy_v020  # noqa: E402


def _rate(method, name, n, reps, seed):
    rng = np.random.default_rng(seed)
    rej = 0
    for r in range(reps):
        x, y = dgp(name, n, rng), dgp(name, n, rng)
        if method == "legacy":
            p = legacy_v020(x, y, rng)
        else:
            p = nulls.peak_test(x, y, 30, +1, method=method, n_null=199, seed=r)["p_familywise"]
        rej += p < 0.05
    return rej / reps


def test_regression_v020_null_was_oversized():
    """Reproduces the reviewer's finding: the v0.2.0 null rejects far more than 5% of independent pairs."""
    assert _rate("legacy", "iid", 120, 200, 1) > 0.15


@pytest.mark.parametrize("name", ["iid", "ar0.9", "yoy", "t3_ar0.9"])
def test_default_null_controls_false_positives(name):
    # 200 reps at true size 5%: P(rate > 0.10) < 0.2%. A failure here is a real calibration problem.
    assert _rate(nulls.peak_test.__defaults__[2], name, 300, 200, 7) <= 0.10


def test_default_method_is_the_validated_one():
    assert nulls.peak_test.__defaults__[2] == "pw_iaaft"


def test_default_null_has_power():
    rng = np.random.default_rng(3)
    hits = 0
    for r in range(60):
        x, u = dgp("ar0.9", 312, rng), dgp("ar0.9", 312, rng)
        xs, us = (x - x.mean()) / x.std(), (u - u.mean()) / u.std()
        y = 0.44 * xs[:-12] + us[12:]
        res = nulls.peak_test(x[12:], y, 30, +1, n_null=199, seed=r)
        hits += res["p_familywise"] < 0.05 and abs(res["lag"] - 12) <= 1
    assert hits / 60 >= 0.8


def test_peak_test_refuses_short_or_gappy_samples():
    import pandas as pd

    idx = pd.date_range("2000-01-01", periods=100, freq="MS")
    x = pd.Series(np.random.default_rng(0).normal(size=100), index=idx)
    y = x.copy()
    y.iloc[[20, 45, 70]] = np.nan  # gaps split the sample into runs shorter than 48
    out = nulls.peak_test(x, y, 30, +1)
    assert np.isnan(out["p_familywise"]) and out["n"] < 48


def test_holm_adjustment():
    adj = holm(np.array([0.01, 0.04, 0.03, 0.5]))
    assert np.allclose(adj, [0.04, 0.09, 0.09, 0.5])
