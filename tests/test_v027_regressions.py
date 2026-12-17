"""Regression tests for the round-5 review findings on v0.2.6 (v0.2.7 remediation).

1. Undefined correlations must never produce a descriptive peak, a p-value or overlapping regime buckets.
   pandas and numpy return floating-point residue (anything up to ±1, or ±inf in rolling windows) rather
   than NaN for constant *decimal* inputs, so v0.2.6 displayed peaks for constant series and, in one
   adjacent case found in remediation, a finite search-corrected p-value for a constant Y.
2. Insufficient directional overlap must be reported as such, never as "a series is constant".
3. Guards against overcorrection: legitimate, near-constant-but-varying, sparse and planted-lead inputs
   keep their correlations and peaks.

Sections 1–2 use only interfaces that v0.2.6 also has (callbacks, cross_correlation, peak_lag,
peak_significance, nulls.peak_test, threshold_link, rolling_link_strength, split_sample_check,
nonoverlapping_corr, evaluate_links), so this file runs unchanged against both releases: v0.2.6 fails
the tests marked `fails_on_v026` below; v0.2.7 passes all of them. Tests marked `v027_interface` exercise
helpers added in v0.2.7 (no_lead_diagnosis, CONSTANT_RTOL) and cannot run on v0.2.6.
"""

import json
import re

import numpy as np
import pandas as pd
import pytest

from augur.analytics import leadlag, nulls
from augur.app.app import create_app
from augur.model import build, evaluate_links

DIV, CPI, SPX = "Divisia M4 growth (yoy %)", "CPI inflation (yoy %)", "S&P 500 (yoy %)"
M2 = "M2 growth (yoy %)"
IDX = pd.date_range("2000-01-01", periods=300, freq="MS")
DECIMALS = [0.1, 0.2, 0.3, 1.1, 2.3, 12.96, 1 / 3, 5.000000000000004]


def _normal(seed, idx=IDX):
    return pd.Series(np.random.default_rng(seed).standard_normal(len(idx)), index=idx)


def _const(v, idx=IDX):
    return pd.Series(float(v), index=idx)


# ------------------------------------------------------------------------------------------- app helpers
def _serve(tmp_path, csv_values, csv_dates):
    """A demo bundle with a user-supplied Divisia CSV (the reviewer's path), served by the real app."""
    pd.DataFrame({"date": csv_dates, "value": csv_values}).to_csv(tmp_path / "DIVM4.csv", index=False)
    mp = pytest.MonkeyPatch()
    mp.setenv("AUGUR_EXTERNAL", str(tmp_path))
    b = build("demo", cache_dir=tmp_path / "data", n_perm=0)
    mp.undo()
    app = create_app(b)
    client = app.server.test_client()
    assert client.get("/").status_code == 200
    return b, app, client


def _lead_lag(served, x, y, mx=36, start="1960", menu=None):
    """POST the Lead–Lag callback. Returns (status, scan title text, regime text, full response)."""
    b, app, client = served
    if menu:
        b.menu.update(menu)
    key = next(k for k in app.callback_map if "ll-ccf.figure" in k)
    cb = app.callback_map[key]
    outputs = [dict(zip(("id", "property"), s.rsplit(".", 1), strict=True)) for s in key.strip(".").split("...")]
    inputs = [dict(d, value=v) for d, v in zip(cb["inputs"], [x, y, mx, start], strict=True)]
    r = client.post(
        "/_dash-update-component",
        data=json.dumps({"output": key, "outputs": outputs, "inputs": inputs, "state": [], "changedPropIds": []}),
        content_type="application/json",
    )
    resp = (r.get_json(silent=True) or {}).get("response", {})
    title = resp.get("ll-ccf", {}).get("figure", {}).get("layout", {}).get("title", {}).get("text", "")
    return r.status_code, re.sub("<[^>]*>", " ", title), json.dumps(resp.get("ll-thresh", {})), json.dumps(resp)


@pytest.fixture(scope="module")
def flat_growth(tmp_path_factory):
    """Reviewer fixture flat_growth.csv: exactly 5% annual growth, one integer level per year."""
    tmp = tmp_path_factory.mktemp("augur-v027-flat")
    values = [21**j * 20 ** (8 - j) for j in range(9) for _ in range(12)]
    return _serve(tmp, values, pd.date_range("2017-01-01", periods=108, freq="MS"))


@pytest.fixture(scope="module")
def old_history(tmp_path_factory):
    """Reviewer fixture old_history.csv: Divisia ending Nov 2017, before the demo S&P 500 growth begins."""
    tmp = tmp_path_factory.mktemp("augur-v027-old")
    dates = pd.date_range("2008-01-01", "2017-11-01", freq="MS")
    values = np.exp(np.cumsum(np.random.default_rng(926).normal(0.003, 0.01, len(dates)))) * 100
    return _serve(tmp, values, dates)


@pytest.fixture(scope="module")
def synthetic(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("augur-v027-syn")
    rng = np.random.default_rng(31505)
    return _serve(
        tmp, 100 * np.exp(np.cumsum(rng.normal(0.003, 0.005, 54))), pd.date_range("2017-01-01", periods=54, freq="MS")
    )


# ====================================================================== 1. undefined correlations
@pytest.mark.fails_on_v026
@pytest.mark.parametrize("y", [CPI, DIV])
def test_flat_growth_csv_shows_no_descriptive_peak(flat_growth, y):
    """Reviewer case: v0.2.6 showed 'lead k = 24, r = -0.00' (vs CPI) and 'lead k = 0, r = 1.00' (vs itself)."""
    code, title, _, body = _lead_lag(flat_growth, DIV, y)
    assert code == 200
    assert "Descriptive peak" not in title
    assert "constant over every lead" in body and ("X and Y are" in body) == (y == DIV)


@pytest.mark.fails_on_v026
@pytest.mark.parametrize("v", DECIMALS)
@pytest.mark.parametrize("side", ["x", "y"])
def test_constant_decimal_has_no_correlation_at_any_lag(v, side):
    x, y = (_const(v), _normal(5)) if side == "x" else (_normal(5), _const(v))
    ccf = leadlag.cross_correlation(x, y, 48)
    assert len(ccf) == 97 and ccf["corr"].isna().all()
    assert leadlag.peak_lag(ccf)[0] is None


@pytest.mark.fails_on_v026
def test_no_correlation_means_no_band():
    """v0.2.6 drew a band from residue autocorrelations (exactly 1.0 for a constant decimal) at undefined leads."""
    ccf = leadlag.cross_correlation(_const(0.1), _const(0.2), 12)
    assert ccf[["corr", "n_eff", "band"]].isna().all().all()
    x = _normal(8)
    ok = leadlag.cross_correlation(x, x.shift(3) + _normal(9), 12)
    g = leadlag._grid(x, x.shift(3) + _normal(9))
    pair = pd.concat({"x": g["x"].shift(3), "y": g["y"]}, axis=1).dropna()
    assert ok.loc[3, "band"] == pytest.approx(1.96 / np.sqrt(leadlag.effective_n(pair["x"], pair["y"])))


@pytest.mark.parametrize("v", [0, 3, -7, 25600000000])
def test_constant_zero_and_integer_controls_stay_undefined(v):
    """Controls the reviewer found already correct on v0.2.6 (exact zero deviations): must stay so."""
    assert leadlag.cross_correlation(_const(v), _normal(5), 48)["corr"].isna().all()


@pytest.mark.fails_on_v026
def test_both_decimal_constants_via_callback(synthetic):
    """Reviewer case: X = 0.1, Y = 0.2 for 300 months gave 'lead k = 1, r = 1.00' and 299 months in both regimes."""
    code, title, regime, body = _lead_lag(synthetic, M2, CPI, 48, menu={M2: _const(0.1), CPI: _const(0.2)})
    assert code == 200 and "Descriptive peak" not in title
    assert "X and Y are constant over every lead" in body


@pytest.mark.fails_on_v026
def test_constant_y_never_gets_a_search_corrected_p_value():
    """Found in remediation: v0.2.6 returned p = 0.52 at lead 21 for a constant Y of 12.96 (stat 5.6e-17)."""
    r = leadlag.peak_significance(_normal(5), _const(12.96), 30, 0, n_perm=49)
    assert not np.isfinite(r["p_familywise"]) and r["lag"] is None


@pytest.mark.fails_on_v026
def test_significance_test_is_undefined_for_every_constant_decimal():
    z = np.random.default_rng(5).standard_normal(300)
    for v in np.round(np.arange(0.01, 20, 0.37), 2).tolist() + [12.96]:
        for a, b in ((np.full(300, v), z), (z, np.full(300, v))):
            r = nulls.peak_test(a, b, 30, 0, n_null=49)
            assert not np.isfinite(r["p_familywise"]), v
            assert r["note"].startswith("unavailable: 31 of 31 lag correlations are undefined"), (v, r["note"])


@pytest.mark.fails_on_v026
@pytest.mark.parametrize("v", [0.1, 1.1, 12.96, 3.0])
def test_rolling_correlation_is_never_infinite(v):
    """v0.2.6: pandas rolling corr returned ±inf for every 120-month window of a constant decimal."""
    r = leadlag.rolling_link_strength(_const(v), _normal(5), 0, 120)
    assert np.isfinite(r).sum() == 0 and not np.isinf(r).any()


@pytest.mark.fails_on_v026
def test_rolling_correlation_masks_only_constant_windows():
    x = pd.concat([_const(0.1).iloc[:150], _normal(9).iloc[150:]])
    r = leadlag.rolling_link_strength(x, _normal(5), 0, 120)
    assert not np.isinf(r).any()
    assert r.loc[: IDX[149]].isna().all()  # every window inside the constant stretch
    assert r.loc[IDX[269] :].notna().all()  # windows wholly after it are unchanged
    ref = x.rolling(120, min_periods=80).corr(_normal(5))
    assert np.allclose(r.loc[IDX[269] :], ref.loc[IDX[269] :])


@pytest.mark.fails_on_v026
@pytest.mark.parametrize(
    "x",
    [
        _const(0.1),
        pd.Series([0.1] * 298 + [0.2, 0.0], index=IDX),
        _const(0.0),
        pd.Series([0.0] * 298 + [1.0, -1.0], index=IDX),
    ],
    ids=["constant decimal", "two late decimals", "constant zero", "two late integers"],
)
def test_tied_quantile_buckets_partition_the_sample(x):
    """v0.2.6 put every month in both 'low' and 'high' when the 20th and 80th percentiles tied."""
    df = pd.concat({"x": x, "y": _normal(5)}, axis=1).dropna()
    lo, hi = df["x"].quantile([0.2, 0.8])
    assert lo == hi  # the precondition of the finding
    th = leadlag.threshold_link(x, _normal(5), 0)
    assert th["n"].sum() <= len(df)  # no month counted twice
    assert th["slope"].isna().all() and th["note"].str.contains("constant").all()


@pytest.mark.fails_on_v026
def test_empty_rolling_chart_is_explained(synthetic):
    """v0.2.7: X constant except its last month: only lead 0 is defined, and only the final 120-month window
    varies, so the rolling line would have one point (an empty chart). The chart says so instead."""
    x = pd.Series([0.1] * 299 + [0.2], index=IDX)
    _, _, _, body = _lead_lag(synthetic, M2, CPI, 48, menu={M2: x, CPI: _normal(5)})
    roll = json.loads(body).get("ll-roll", {}).get("figure", {}).get("layout", {}).get("title", {})
    assert "Rolling correlation unavailable at lag 0m: 1 of the 120-month windows" in json.dumps(roll)


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_untied_buckets_are_a_partition(seed):
    """Heavily tied but distinct quantiles (X in {0, 1, 2}): low + middle + high = every month, once."""
    x = pd.Series(np.random.default_rng(seed).integers(0, 3, 300).astype(float), IDX)
    th = leadlag.threshold_link(x, _normal(seed + 10), 0)
    assert th["n"].sum() == 300


@pytest.mark.fails_on_v026
def test_tied_buckets_via_callback_are_described(synthetic):
    x = pd.Series([0.1] * 298 + [0.2, 0.0], index=IDX)
    code, title, regime, _ = _lead_lag(synthetic, M2, CPI, 48, menu={M2: x, CPI: _normal(5)})
    assert code == 200 and "lead k = 0" in title  # leads 0 and 1 genuinely vary: a real (weak) correlation
    assert "percentiles are both 0.1" in regime and '"n": 298' in regime and "299" not in regime


@pytest.mark.fails_on_v026
@pytest.mark.parametrize("v", [0.1, 12.96])
def test_split_sample_and_annual_checks_have_no_correlation_for_constants(v):
    x, y = _const(v), _normal(5)
    assert not np.isfinite(leadlag.nonoverlapping_corr(x, y, 0)["corr"])
    # Constant from month 100: every second-half window (t >= 150, lag <= 30) reads X only from month 120 on.
    half = pd.concat([_normal(4).iloc[:100], _const(v).iloc[100:]])
    assert not np.isfinite(leadlag.split_sample_check(half, y, 30, 1)["corr_second_half"])


@pytest.mark.fails_on_v026
def test_link_screen_is_inconclusive_for_a_constant_decimal_series():
    menu = {M2: _const(0.1), CPI: _normal(5)}
    links = [L for L in evaluate_links(menu, 30, n_perm=49) if L.x == M2 and L.y == CPI]
    assert links and links[0].verdict.startswith("inconclusive") and not np.isfinite(links[0].corr)
    assert set(links[0].checks.values()) == {"unavailable"}


# ====================================================================== 2. directional overlap
@pytest.mark.fails_on_v026
def test_y_first_overlap_is_not_called_a_constant_series(old_history):
    """Reviewer case: X = S&P 500 growth from Dec 2017, Y = Divisia growth to Nov 2017. 13 usable negative lags."""
    code, title, _, body = _lead_lag(old_history, SPX, DIV)
    assert code == 200 and not title
    assert "constant" not in body
    assert "X never leads Y" in body and "Only 13 lags" in body and "Swap X and Y" in body


def test_reversed_selection_scans_the_thirteen_leads(old_history):
    code, title, _, _ = _lead_lag(old_history, DIV, SPX)
    b = old_history[0]
    ccf = leadlag.cross_correlation(b.menu[DIV]["1960":], b.menu[SPX]["1960":], 36)
    assert code == 200 and "lead k = 25" in title
    assert int(ccf.loc[0:, "corr"].notna().sum()) == 13 and int((ccf.index < 0).sum()) == 0


@pytest.mark.fails_on_v026
def test_negative_only_overlap_via_callback(synthetic):
    a, z = _normal(11), _normal(12)
    code, title, _, body = _lead_lag(synthetic, M2, CPI, 48, menu={M2: a.iloc[100:140], CPI: z.iloc[68:100]})
    assert code == 200 and not title and "X never leads Y" in body and "constant" not in body


def test_positive_only_overlap_still_scans(synthetic):
    a, z = _normal(11), _normal(12)
    code, title, _, _ = _lead_lag(synthetic, M2, CPI, 48, menu={M2: a.iloc[68:100], CPI: z.iloc[100:140]})
    assert code == 200 and "Descriptive peak" in title


@pytest.mark.parametrize("n", [0, 1, 23])
def test_too_short_is_reported_as_too_short(synthetic, n):
    idx = pd.date_range("2000-01-01", periods=n, freq="MS")
    code, title, _, body = _lead_lag(synthetic, M2, CPI, 48, menu={M2: _normal(1, idx), CPI: _normal(2, idx)})
    assert code == 200 and "fewer than 24 overlapping months at every lead" in body and "constant" not in body


@pytest.mark.fails_on_v026
def test_link_screen_names_y_first_overlap():
    a, z = _normal(11), _normal(12)
    links = [L for L in evaluate_links({M2: a.iloc[100:140], CPI: z.iloc[68:100]}, 30, n_perm=49) if L.x == M2]
    assert links and "never leads" in links[0].verdict


@pytest.mark.v027_interface
@pytest.mark.parametrize(
    "x, y, words",
    [
        (_const(0.1), _normal(5), "X is constant"),
        (_normal(5), _const(0.1), "Y is constant"),
        (_const(0.0), _const(0.2), "X and Y are constant"),
    ],
)
def test_diagnosis_names_the_constant_series(x, y, words):
    ccf = leadlag.cross_correlation(x, y, 36)
    d = leadlag.no_lead_diagnosis(x, y, ccf, 36)
    assert d["case"] == "constant" and words in d["text"]


# ====================================================================== 3. guards against overcorrection
@pytest.mark.parametrize("seed", range(5))
def test_legitimate_correlations_are_unchanged(seed):
    """The shared rule only removes constant windows: ordinary data gives pandas' Pearson r to 1e-12."""
    x, y = _normal(seed), _normal(seed + 100)
    ccf = leadlag.cross_correlation(x, y, 36)
    g = leadlag._grid(x, y)
    for k in (-36, -5, 0, 7, 36):
        pair = pd.concat({"x": g["x"].shift(k), "y": g["y"]}, axis=1).dropna()
        assert ccf.loc[k, "corr"] == pytest.approx(pair["x"].corr(pair["y"]), abs=1e-12)


@pytest.mark.parametrize("scale, level", [(1e-6, 5.0), (1e-3, 1e5), (1e-9, 1.0)])
def test_near_constant_but_varying_series_keep_their_planted_lead(scale, level):
    """Spread 1e-9 relative to level is ~10x the tolerance: still varying, still scanned, lead 12 still found."""
    base = _normal(21)
    x = level + scale * base
    y = base.shift(12) + 0.3 * _normal(22)
    ccf = leadlag.cross_correlation(x, y, 36)
    assert ccf["corr"].notna().all() and leadlag.peak_lag(ccf)[0] == 12
    r = leadlag.peak_significance(x, y, 30, 0, n_perm=99)
    assert r["lag"] == 12 and r["p_familywise"] <= 0.02


def test_identical_series_keep_r_one_at_lag_zero():
    x = _normal(3)
    assert leadlag.peak_lag(leadlag.cross_correlation(x, x, 36)) == (0, pytest.approx(1.0))


def test_sparse_and_gapped_inputs_still_scan(synthetic):
    a, z = _normal(31), _normal(32)
    for menu in ({M2: a.iloc[::2], CPI: z.iloc[::2]}, {M2: a.drop(IDX[149]), CPI: z.mask(IDX == IDX[149])}):
        code, title, _, _ = _lead_lag(synthetic, M2, CPI, 48, menu=menu)
        assert code == 200 and "Descriptive peak" in title


def test_demo_planted_pair_still_renders(synthetic):
    b = synthetic[0]
    code, title, regime, _ = _lead_lag(synthetic, M2, CPI, 36, menu={M2: b.menu[M2], CPI: b.menu[CPI]})
    assert code == 200 and "Descriptive peak" in title and "bottom 20%" in regime


@pytest.mark.v027_interface
def test_constant_tolerance_is_relative_and_tiny():
    assert nulls.CONSTANT_RTOL <= 1e-9
    assert nulls.is_constant(np.full(10, 0.1)) and nulls.is_constant(np.zeros(10))
    assert not nulls.is_constant(np.array([0.1, 0.1 + 1e-8]))
    assert not nulls.is_constant(np.array([1e5, 1e5 + 1e-4]))
