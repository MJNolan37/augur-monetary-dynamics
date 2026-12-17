"""Regression tests for the round-3 review findings on v0.2.4 (v0.2.5 remediation).

1. An undefined lag statistic must never yield a p-value (it produced 0.002 / 0.005).
2. The Granger rate the study reports must be the rate of the table the app displays.
3. Every ranked model must be scored on the same origins with finite RMSE, CRPS and log score.
Also: the release-date verifier compares exact days, and no test hard-codes /tmp.
"""

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from augur import catalog
from augur.analytics import leadlag
from augur.arena.backtest import run_arena
from augur.data import fred as fred_mod
from augur.data import synthetic
from augur.data.fred import DataStore, FredClient

FRED_IDS = [k for k, m in catalog.CATALOG.items() if m.source == "fred"]
IDX = pd.date_range("1990-01-01", periods=300, freq="MS")


def _normal(seed=3991):
    return pd.Series(np.random.default_rng(seed).standard_normal(300), index=IDX)


def _two_changes_then_zeros():
    s = pd.Series(0.0, index=IDX)
    s.iloc[:2] = [-1.0, 1.0]
    return s


# ====================================================================== 1: undefined lag statistic
@pytest.mark.parametrize("max_lag, sign, draws", [(30, +1, 499), (36, 0, 199)])  # Link Screen; Lead–Lag view
@pytest.mark.parametrize(
    "case",
    ["reviewer: −1, +1, then 298 zeros", "two late changes", "constant series"],
)
def test_undefined_peak_statistic_is_unavailable_not_significant(case, max_lag, sign, draws):
    x, y = _normal(), _two_changes_then_zeros()
    if case == "two late changes":
        x, y = y.iloc[::-1].set_axis(IDX), _normal(7)
    if case == "constant series":
        y = pd.Series(0.0, index=IDX)
    r = leadlag.peak_significance(x, y, max_lag, sign, n_perm=draws)
    assert np.isnan(r["p_familywise"]) and np.isnan(r["stat"]) and r["lag"] is None
    assert r["available"] is False and r["note"].startswith("unavailable:")


def test_lead_lag_chart_shows_unavailable_instead_of_a_p_value():
    from augur.views import ccf_fig

    x, y = _normal(), _two_changes_then_zeros()
    fw = leadlag.peak_significance(x, y, 36, 0, n_perm=199)
    ccf = leadlag.cross_correlation(x, y, 36)
    title = ccf_fig(ccf, "x", "y", leadlag.peak_lag(ccf), fw).layout.title.text
    assert "unavailable" in title and "0.005" not in title and "0.002" not in title


def test_link_screen_marks_undefined_significance_unavailable():
    from augur.model import LINKS, evaluate_links

    proto = LINKS[0]
    menu = {proto.x: _normal(), proto.y: _two_changes_then_zeros()}
    L = [m for m in evaluate_links(menu, n_perm=99) if m.name == proto.name][0]
    assert L.checks["significance"] == "unavailable"
    assert L.verdict.startswith(("inconclusive", "not distinguishable"))


def test_link_screen_and_lead_lag_survive_series_with_no_defined_correlation():
    """v0.2.4 raised ValueError here (reviewer's lag_controls.csv, 'two_late_changes_x')."""
    from augur.model import LINKS, evaluate_links

    proto = LINKS[0]
    sparse = pd.Series(0.0, index=IDX)
    sparse.iloc[-2:] = [1.0, -1.0]
    L = [m for m in evaluate_links({proto.x: sparse, proto.y: _normal()}, n_perm=99) if m.name == proto.name][0]
    assert L.checks["significance"] == "unavailable" and L.checks["split-sample"] == "unavailable"
    assert not L.verdict.startswith(("passes", "held"))  # never positive; a failed check may still be reported
    constant = pd.Series(1.0, index=IDX)
    assert leadlag.peak_lag(leadlag.cross_correlation(constant, _normal(), 36))[0] is None


def test_defined_statistics_still_detect_a_planted_lead():
    x, y = _normal(), _normal(11)
    signal = 0.95 * x.shift(12, fill_value=0) + 0.2 * y
    r = leadlag.peak_significance(x, signal, 30, +1, n_perm=199)
    assert r["p_familywise"] < 0.05 and r["lag"] == 12


# ====================================================================== 2: one Granger family
def test_app_and_study_use_the_same_granger_table():
    app_src = (Path(__file__).resolve().parents[1] / "src/augur/app/app.py").read_text()
    study_src = (Path(__file__).resolve().parents[1] / "validation/statistical/mc_inference_checks.py").read_text()
    assert "leadlag.granger_display(x, y)" in app_src and "loc[[1, 3, 6, 9, 12]]" not in app_src
    assert "granger_display(x, y)" in study_src


def test_granger_display_adjusts_across_exactly_the_displayed_lags():
    rng = np.random.default_rng(5)
    idx = pd.date_range("1970-01-01", periods=400, freq="MS")
    x, y = (pd.Series(rng.standard_normal(400), index=idx).cumsum() for _ in range(2))
    g = leadlag.granger_display(x, y)
    assert list(g.index) == list(leadlag.GRANGER_DISPLAY_LAGS)
    np.testing.assert_allclose(g["p (Holm, across lags)"], leadlag.holm(g["p"].to_numpy()))
    full = leadlag.granger(x.diff(), y.diff(), 12)  # the v0.2.4 study's family: Holm over all 12, then subset
    np.testing.assert_allclose(full.loc[list(leadlag.GRANGER_DISPLAY_LAGS), "p"], g["p"])
    assert (g["p (Holm, across lags)"] <= full.loc[list(leadlag.GRANGER_DISPLAY_LAGS), "p (Holm, across lags)"]).all()


# ====================================================================== 3: identical finite scoring sample
@pytest.fixture(scope="module")
def raw(tmp_path_factory):
    st = DataStore(tmp_path_factory.mktemp("augur-v025-demo"), mode="demo")
    return {k: st.load(k) for k in FRED_IDS}


@pytest.fixture(scope="module")
def plateau(raw):
    """The reviewer's stress case: CPI held at its December 1996 level from 1997 through 2010."""
    flat = raw["CPIAUCSL"].copy()
    flat.loc["1997-01-01":"2010-12-01"] = flat.loc["1996-12-01"]
    return run_arena({**raw, "CPIAUCSL": flat}, "CPI inflation", 12, "auto")


def test_every_ranked_model_scores_the_same_finite_origins(plateau):
    r = plateau
    led = r.forecasts[r.forecasts["origin"].isin(r.h2h_origins)]
    ranked = set(r.summary["key"])
    led = led[led["model"].isin(ranked)]
    assert np.isfinite(led[["sqerr", "crps", "logs"]].to_numpy()).all() and (led["sd"] > 0).all()
    per_model = led.groupby("model")["origin"].apply(lambda s: tuple(sorted(s)))
    assert per_model.nunique() == 1 and len(per_model.iloc[0]) == len(r.h2h_origins)
    assert (r.summary["n"] == len(r.h2h_origins)).all()


def test_degenerate_forecasts_are_excluded_for_everyone_and_explained(plateau):
    r = plateau
    zero = r.forecasts.query("model == 'naive' and sd == 0")["origin"]
    assert len(zero) > 0 and not zero.isin(r.h2h_origins).any()
    note = next(n for n in r.notes if "degenerate" in n)
    assert f"Naive (inflation persists) {len(zero)}" in note or "naive" in note.lower()


def test_scores_in_the_table_are_means_over_the_displayed_n(plateau):
    r = plateau
    for _, row in r.summary.iterrows():
        g = r.forecasts[(r.forecasts["model"] == row["key"]) & r.forecasts["origin"].isin(r.h2h_origins)]
        assert len(g) == row["n"]
        assert row["CRPS"] == pytest.approx(g["crps"].mean()) and row["log score"] == pytest.approx(g["logs"].mean())


def test_ordinary_ranking_is_unchanged(raw):
    r = run_arena(raw, "CPI inflation", 12, "auto")
    assert len(r.h2h_origins) == 394 and not any("degenerate" in n for n in r.notes)


# ====================================================================== verifier precision, portability
def test_release_date_check_compares_exact_days(tmp_path, monkeypatch):
    from augur.cli import main
    from test_v023_regressions import _release_dates, fred_http_stub

    g = synthetic.generate()
    d = {k: g[k].rename(k) for k in FRED_IDS}
    rel = _release_dates(d)
    rel["GDP"][pd.Timestamp("2025-07-01")] = pd.Timestamp("2025-12-01")  # right month, wrong day
    monkeypatch.setattr(fred_mod.time, "sleep", lambda *_: None)
    monkeypatch.setenv("FRED_API_KEY", "fixture-key")
    monkeypatch.setattr(FredClient, "_get", fred_http_stub(d, release=rel))
    out = tmp_path / "live"
    with pytest.raises(SystemExit) as e:
        main(["verify-live", "--out", str(out)])
    res = json.loads((out / "live_integration.json").read_text())
    bad = {c["check"]: c["detail"] for c in res["checks"] if c["status"] == "FAIL"}
    assert e.value.code == 1 and list(bad) == ["calendar GDP 2025-07-01"]
    assert bad["calendar GDP 2025-07-01"].endswith("(-22 days)")


def test_no_test_hard_codes_a_tmp_directory():
    here = Path(__file__).resolve().parent
    me = Path(__file__).name
    offenders = [p.name for p in here.glob("test_*.py") if p.name != me and 'Path("/tmp")' in p.read_text()]
    assert offenders == []


def test_lead_lag_view_over_http_reports_unavailable_for_undefined_series():
    """The Dash Lead–Lag callback, served over HTTP, shows 'unavailable' rather than a p-value or an error."""
    from augur.app.app import create_app
    from augur.model import build
    from test_v023_regressions import _post_callback

    b = build("demo", n_perm=0)
    m = b.menu["M2 growth (yoy %)"]
    flat = pd.Series(1.0, index=m.index)  # constant: no lead has a defined correlation
    sparse = pd.Series(0.0, index=m.index)
    sparse.iloc[:2] = [-1.0, 1.0]  # as Y, defined at two leads only: the peak test has no statistic
    b.menu = {**b.menu, "constant (test)": flat, "two changes (test)": sparse}
    app = create_app(b)
    c = app.server.test_client()
    assert c.get("/").status_code == 200
    # As in the reviewer's case, the sparse series is Y: most lead windows y[k:] then exclude its two changes.
    for xn, yn in (("constant (test)", "CPI inflation (yoy %)"), ("M2 growth (yoy %)", "two changes (test)")):
        r = _post_callback(app, c, "ll-ccf.figure", [xn, yn, 36, "1960-01-01"])
        assert r.status_code == 200, r.data[:200]
        body = r.data.decode()
        assert "navailable" in body and "0.005" not in body
