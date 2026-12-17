"""Regression tests for the round-4 review findings on v0.2.5 (v0.2.6 remediation).

A. The Lead–Lag panel must answer every valid selection (HTTP 200) and explain what is unavailable;
   a secondary diagnostic must never stop the scan from rendering.
B. The chart must state exactly which lag family and sample the search-corrected p-value covers, and a
   displayed peak outside that family must be marked as not evaluated by it.
C. A deleted month and an explicit NaN must give identical Granger dates and inference.
Each test enters through the registered Dash callback or a public function; v0.2.5 fails them.
"""

import json
import re
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from augur.analytics import leadlag
from augur.app.app import create_app
from augur.model import build

SRC = Path(__file__).resolve().parents[1] / "src" / "augur"
M2, CPI = "M2 growth (yoy %)", "CPI inflation (yoy %)"


@pytest.fixture(scope="module")
def served(tmp_path_factory):
    """A demo bundle plus a short external series (Divisia M4, Jan 2017 – Jun 2021), served by the real app."""
    scratch = tmp_path_factory.mktemp("augur-v026")
    rng = np.random.default_rng(31505)
    pd.DataFrame(
        {
            "date": pd.date_range("2017-01-01", periods=54, freq="MS"),
            "value": 100 * np.exp(np.cumsum(rng.normal(0.003, 0.005, 54))),
        }
    ).to_csv(scratch / "DIVM4.csv", index=False)
    mp = pytest.MonkeyPatch()
    mp.setenv("AUGUR_EXTERNAL", str(scratch))
    b = build("demo", cache_dir=scratch / "data", n_perm=0)
    mp.undo()
    app = create_app(b)
    client = app.server.test_client()
    assert client.get("/").status_code == 200
    key = next(k for k in app.callback_map if "ll-ccf.figure" in k)
    return b, app, client, key, dict(b.menu)


def _call(served, x_name, y_name, mx, start, menu=None):
    b, app, client, key, base = served
    b.menu.clear()
    b.menu.update(menu or base)
    cb = app.callback_map[key]
    outputs = [dict(zip(("id", "property"), s.rsplit(".", 1), strict=True)) for s in key.strip(".").split("...")]
    inputs = [dict(d, value=v) for d, v in zip(cb["inputs"], [x_name, y_name, mx, start], strict=True)]
    r = client.post(
        "/_dash-update-component",
        data=json.dumps(
            {"output": key, "outputs": outputs, "inputs": inputs, "state": [], "changedPropIds": ["ll-start.value"]}
        ),
        content_type="application/json",
    )
    body = r.get_json(silent=True) or {}
    resp = body.get("response", {})
    title = re.sub(
        "<[^>]*>", " ", resp.get("ll-ccf", {}).get("figure", {}).get("layout", {}).get("title", {}).get("text", "")
    )
    return r.status_code, title, json.dumps(resp)


IDX = pd.date_range("1990-01-01", periods=300, freq="MS")
EARLY = pd.Series([-1.0, 1.0] + 298 * [0.0], index=IDX)
LATE = EARLY.iloc[::-1].set_axis(IDX)


def _normal(seed):
    return pd.Series(np.random.default_rng(seed).standard_normal(300), index=IDX)


# ====================================================================== A. the panel always answers
@pytest.mark.parametrize("seed", [3991, 7, 24])
def test_sparse_leading_series_renders_with_explanation(served, seed):
    """Reviewer case 1: X = 298 zeros then +1, −1 (v0.2.5: HTTP 500, LinAlgError in the regime check)."""
    code, title, body = _call(served, M2, CPI, 36, "1960", {M2: LATE, CPI: _normal(seed)})
    assert code == 200
    assert "Search-corrected test unavailable" in title  # the scan still renders, with the reason
    assert "Regime check" in body and "Granger" in body


def test_short_external_window_is_unavailable_not_an_error(served):
    """Reviewer case 2: Divisia M4 from 2020 leaves 18 overlapping months (v0.2.5: HTTP 500, KeyError)."""
    code, _, body = _call(served, "Divisia M4 growth (yoy %)", CPI, 36, "2020")
    assert code == 200
    assert "fewer than 24 overlapping months at every lead" in body and "18 overlapping" in body


@pytest.mark.parametrize(
    "name, x, y",
    [
        ("early changes in Y", _normal(3991), EARLY),
        ("constant Y", _normal(3991), pd.Series(0.0, index=IDX)),
        ("constant X", pd.Series(2.0, index=IDX), _normal(5)),
        ("all missing X", pd.Series(np.nan, index=IDX), _normal(5)),
        ("alternate months", _normal(1).iloc[::2], _normal(2).iloc[::2]),
        ("23 overlapping months", _normal(3).iloc[-23:], _normal(4)),
        ("24 overlapping months", _normal(3).iloc[-24:], _normal(4)),
        ("47 gap-free months", _normal(3).iloc[-47:], _normal(4)),
        ("48 gap-free months", _normal(3).iloc[-48:], _normal(4)),
    ],
)
@pytest.mark.parametrize("mx", [6, 48])
def test_degenerate_and_boundary_inputs_return_200(served, name, x, y, mx):
    code, title, body = _call(served, M2, CPI, mx, "1960", {M2: x, CPI: y})
    assert code == 200, name
    assert "navailable" in body or "Search-corrected test (" in title, name


def test_every_menu_series_at_boundary_selections_returns_200(served):
    b, _, _, _, base = served
    bad = []
    for s in sorted(base):
        for xn, yn in ((s, CPI), (M2, s)):
            for start, mx in (("2020", 48), ("1960", 6)):
                code, _, _ = _call(served, xn, yn, mx, start)
                if code != 200:
                    bad.append((xn, yn, start, mx, code))
    assert bad == []


def test_regime_check_reports_constant_buckets_instead_of_fitting():
    th = leadlag.threshold_link(LATE, _normal(3991), 1)
    assert th["slope"].isna().any() and th["note"].str.contains("constant").any()
    assert leadlag.threshold_link(pd.Series(dtype=float), pd.Series(dtype=float), 0).empty


def test_scan_without_any_usable_lag_has_its_columns():
    ccf = leadlag.cross_correlation(_normal(1).iloc[-18:], _normal(2), 36)
    assert ccf.empty and list(ccf.columns) == ["corr", "n", "n_eff", "band"]
    assert leadlag.peak_lag(ccf) == (None, pytest.approx(np.nan, nan_ok=True)) or leadlag.peak_lag(ccf)[0] is None


# ====================================================================== B. which family the p-value tests
def test_planted_30_month_lead_is_marked_outside_the_tested_family(served):
    t = pd.date_range("2015-01-01", periods=96, freq="MS")
    a = pd.Series(np.random.default_rng(314).standard_normal(96), t)
    y = a.shift(30, fill_value=0) + 0.05 * pd.Series(np.random.default_rng(315).standard_normal(96), t)
    code, title, body = _call(served, M2, CPI, 36, "2015", {M2: a, CPI: y})
    assert code == 200
    assert "lead k = 30" in title and "leads 0–24" in title and "you selected 0–36" in title
    assert "its best lead is k = 12" in title and "p = 0.925" in title
    assert "outside the tested range, so this p-value does not evaluate it" in title
    assert "not in the search-corrected test" in body  # shaded region on the chart
    # Each sentence on its own line: Plotly titles do not wrap, so a single line clipped the key sentence.
    assert "<br>The displayed peak at k = 30 is outside the tested range" in body


@pytest.mark.parametrize("mx", [18, 36, 48])
def test_demo_recent_window_states_the_effective_cap(served, mx):
    code, title, _ = _call(served, M2, CPI, mx, "2020")
    assert code == 200
    assert "leads 0–17" in title and f"you selected 0–{mx}" in title and "gap-free n = 69" in title
    # v0.2.8 (R6-04): with the prewhitening order no longer dependent on units, the test's best lead on this
    # demo window is 17, the displayed peak (v0.2.7: 6, so the title then also said the two differ). The
    # "differs" sentence is covered independently by test_title_says_when_the_tests_best_lead_differs.
    assert "its best lead is k = 17" in title and "differs from the displayed peak" not in title


def test_peak_significance_reports_requested_and_tested_range():
    r = leadlag.peak_significance(_normal(1).iloc[-96:], _normal(2).iloc[-96:], 36, 0, n_perm=49)
    assert r["max_lag_requested"] == 36 and r["max_lag_tested"] == 24 and r["n_lags"] == 25


def test_link_screen_shows_the_tested_range():
    from augur.model import LINKS, evaluate_links

    p = LINKS[0]
    L = [m for m in evaluate_links({p.x: _normal(1), p.y: _normal(2)}, n_perm=49) if m.name == p.name][0]
    assert L.p_max_lag == 30
    assert "leads 0–{L.p_max_lag} tested" in (SRC / "app" / "app.py").read_text()


# ====================================================================== C. calendar before differences
def _pair(seed):
    idx = pd.date_range("2000-01-01", periods=180, freq="MS")
    a, b = np.random.default_rng(seed).standard_normal((2, 180))
    return pd.Series(a, idx), pd.Series(b, idx), idx[60]


@pytest.mark.parametrize("seed", [16, *range(0, 16)])
def test_deleted_row_and_explicit_nan_give_identical_granger_tables(seed):
    x, y, gap = _pair(seed)
    explicit = leadlag.granger_display(x.mask(x.index == gap), y.mask(y.index == gap))
    deleted = leadlag.granger_display(x.drop(gap), y.drop(gap))
    pd.testing.assert_frame_equal(explicit, deleted)
    if seed == 16:  # reviewer's case: v0.2.5 gave 0.052598 vs 0.041663
        assert explicit["p (Holm, across lags)"].min() == pytest.approx(0.052598, abs=1e-6)


def test_velocity_demand_differences_on_a_complete_quarterly_grid():
    """A missing quarter removes the two changes that span it; it never becomes a one-quarter change."""
    import statsmodels.api as sm

    from augur.analytics.money import velocity_demand

    q = pd.date_range("1990-01-01", periods=120, freq="QS")
    rng = np.random.default_rng(9)
    v = pd.Series(np.exp(np.cumsum(rng.normal(0, 0.01, 120))) * 1.5, q)
    tb = pd.Series(np.abs(rng.normal(3, 1, 360)), pd.date_range("1990-01-01", periods=360, freq="MS"))
    gap = q[50]
    got = velocity_demand(v.drop(gap), tb)
    lv = pd.DataFrame({"logv": np.log(v.mask(v.index == gap)), "tbill": tb.resample("QS").mean()}).loc[q]
    d = lv.diff().dropna()  # calendar differences: the two spanning the gap are missing
    ref = sm.OLS(d["logv"], sm.add_constant(d["tbill"])).fit(cov_type="HAC", cov_kwds={"maxlags": 4})
    assert len(d) == 117
    assert got["slope_diffs"] == pytest.approx(ref.params["tbill"]) and got["t_diffs"] == pytest.approx(
        ref.tvalues["tbill"]
    )
    assert velocity_demand(v.mask(v.index == gap), tb)["slope_diffs"] == pytest.approx(got["slope_diffs"])


def test_no_new_positional_differencing_in_source():
    """Ratchet, like `.shift(`: every `.diff(` must be on a complete calendar grid. New uses fail until reviewed."""
    allowed = {  # reviewed: each operates on a series reindexed to a complete grid first
        "analytics/leadlag.py": 2,  # granger_display, on _grid output
        "analytics/money.py": 1,  # velocity_demand, complete quarterly grid
        "analytics/liquidity.py": 1,  # net liquidity, complete 7-day grid
        "causal/localproj.py": 2,  # after reindexing to a complete monthly grid
        "app/app.py": 1,  # net liquidity 13-week change, complete 7-day grid
    }
    for path in SRC.rglob("*.py"):
        rel = path.relative_to(SRC).as_posix()
        n = len(re.findall(r"(?<!np)\.diff\(", path.read_text()))
        assert n <= allowed.get(rel, 0), f"{rel}: {n} .diff( calls (allowed {allowed.get(rel, 0)})"


# ====================================================================== neighbouring panels (found by the callback sweep)
def _post(served, output_contains, values):
    b, app, client, _, base = served
    b.menu.clear()
    b.menu.update(base)
    key = next(k for k in app.callback_map if output_contains in k)
    cb = app.callback_map[key]
    outputs = [dict(zip(("id", "property"), s.rsplit(".", 1), strict=True)) for s in key.strip(".").split("...")]
    inputs = [dict(d, value=v) for d, v in zip(cb["inputs"], values, strict=True)]
    r = client.post(
        "/_dash-update-component",
        data=json.dumps(
            {
                "output": key,
                "outputs": outputs,
                "inputs": inputs,
                "state": [],
                "changedPropIds": [f"{inputs[0]['id']}.value"],
            }
        ),
        content_type="application/json",
    )
    return r.status_code, json.dumps((r.get_json(silent=True) or {}).get("response", {}))


@pytest.mark.parametrize("signal", ["S&P 500 (yoy %)", "Divisia M4 growth (yoy %)"])
def test_event_lab_with_short_history_explains_instead_of_failing(served, signal):
    """v0.2.5: HTTP 500 (IndexError) — too few months for real-time quintiles, including the stock S&P 500 series."""
    code, body = _post(served, "ev-fig.figure", [signal, CPI, 12, "diff", "rt"])
    assert code == 200 and "Base rates unavailable" in body and "120 earlier months" in body


@pytest.mark.parametrize("pair", [("Divisia M4 growth (yoy %)", CPI), (M2, "Divisia M4 growth (yoy %)")])
def test_response_lab_with_short_history_explains_instead_of_failing(served, pair):
    """v0.2.5: HTTP 500 (KeyError 'h') — no horizon had the 60 complete months a local projection needs."""
    code, body = _post(served, "lp-fig.figure", [pair[0], pair[1], "recursive", "none"])
    assert code == 200 and "60 complete months" in body
