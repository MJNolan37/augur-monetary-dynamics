"""v0.2 integrity tests: search bias, look-ahead, leakage, scoring, identification labels."""

import numpy as np
import pandas as pd
import pytest

from augur import catalog
from augur import transforms as T
from augur.analytics import events, leadlag
from augur.arena import scoring
from augur.arena.backtest import run_arena
from augur.arena.models import build_features
from augur.causal.localproj import local_projection, make_shock
from augur.data import synthetic


@pytest.fixture(scope="module")
def d():
    return synthetic.generate()


# ------------------------------------------------------------- multiple testing
def test_peak_significance_planted_vs_placebo(d):
    pi = T.yoy(d["CPIAUCSL"])
    planted = leadlag.peak_significance(T.yoy(d["M2SL"]), pi, 30, +1, n_perm=200)
    placebo = leadlag.peak_significance(T.yoy(d["REALLN"]), pi, 30, +1, n_perm=200)
    assert planted["p_familywise"] < 0.01
    assert placebo["p_familywise"] > 0.10


def test_max_null_exceeds_naive_band(d):
    """The point of the correction: searching lags raises the bar well above ±1.96/√n."""
    pi = T.yoy(d["CPIAUCSL"])
    raw = leadlag.peak_significance(T.yoy(d["REALLN"]), pi, 30, 0, n_perm=200, method="phase")
    assert raw["null_95"] > 1.96 / np.sqrt(raw["n"]) * 2  # persistence + search, raw scale
    pw = leadlag.peak_significance(T.yoy(d["REALLN"]), pi, 30, 0, n_perm=200)
    assert pw["null_95"] > 1.96 / np.sqrt(pw["n"])  # search alone, prewhitened scale


def test_split_sample_and_annual(d):
    gm, pi = T.yoy(d["M2SL"]), T.yoy(d["CPIAUCSL"])
    s = leadlag.split_sample_check(gm, pi, 30, +1)
    assert abs(s["lag_chosen_in_first_half"] - synthetic.PLANTED_INFLATION_LAG) <= 3
    assert s["corr_second_half"] > 0.5
    a = leadlag.nonoverlapping_corr(gm, pi, 18)
    assert 40 < a["n"] < 80 and a["corr"] > a["band"]


# ------------------------------------------------------------- look-ahead
def test_realtime_buckets_ignore_the_future():
    idx = pd.date_range("1960-01-01", periods=400, freq="MS")
    s = pd.Series(np.random.default_rng(1).normal(size=400), index=idx)
    b1 = events.realtime_buckets(s)
    s2 = s.copy()
    s2.iloc[300:] += 100  # a dramatic future
    b2 = events.realtime_buckets(s2)
    assert b1.iloc[:300].equals(b2.iloc[:300])


def _perturb_after(raw, cutoff):
    """Corrupt every value that was not yet *published* at `cutoff`."""
    out = {}
    for sid, s in raw.items():
        lag = catalog.get(sid).publication_lag
        s = s.copy()
        if T.infer_ppy(s) > 12:  # daily/weekly: monthly value for month m known at end of m + lag
            unpublished = s.index >= cutoff + pd.DateOffset(months=1 - lag)
        else:  # monthly/quarterly, period-start dated
            unpublished = s.index > cutoff - pd.DateOffset(months=lag)
        s[unpublished] = s[unpublished] * 1.5 + 7
        out[sid] = s
    return out


def test_features_use_only_published_data(d):
    t0 = pd.Timestamp("2005-06-01")
    f_full = build_features(d).loc[t0]
    f_pert = build_features(_perturb_after(d, t0)).loc[t0]
    pd.testing.assert_series_equal(f_full, f_pert, check_names=False)


def test_arena_forecasts_do_not_peek(d):
    """Corrupting everything unpublished at origin t0 must not change any forecast made at or before t0."""
    t0 = pd.Timestamp("2005-06-01")
    a = run_arena(d, "CPI inflation", 12, "1995-01-01").forecasts
    b = run_arena(_perturb_after(d, t0), "CPI inflation", 12, "1995-01-01").forecasts
    ka = a[a["origin"] <= t0].set_index(["origin", "model"])["mean"]
    kb = b[b["origin"] <= t0].set_index(["origin", "model"])["mean"]
    common = ka.index.intersection(kb.index)
    assert len(common) > 500
    assert np.allclose(ka.loc[common], kb.loc[common])


def test_arena_recovers_planted_winner(d):
    r = run_arena(d, "CPI inflation", 12, "1985-01-01")
    s = r.summary.set_index("key")
    assert s.loc["m2", "RMSE vs naive"] < 0.8 and s.loc["m2", "DM p vs naive"] < 0.05
    assert s["CRPS"].idxmin() in ("m2", "credit", "excess", "ensemble")


# ------------------------------------------------------------- scoring
def test_crps_known_value():
    assert scoring.crps_normal(0, 1, 0) == pytest.approx(2 / np.sqrt(2 * np.pi) - 1 / np.sqrt(np.pi))


def test_crps_matches_numeric_integral():
    from scipy import integrate, stats

    mu, sd, y = 1.0, 2.0, 2.5
    f = lambda x: (stats.norm.cdf(x, mu, sd) - (x >= y)) ** 2
    num = integrate.quad(f, -30, y)[0] + integrate.quad(f, y, 30)[0]
    assert scoring.crps_normal(mu, sd, y) == pytest.approx(num, rel=1e-5)


def test_dm_test_behaves():
    rng = np.random.default_rng(0)
    e = rng.normal(size=400)
    assert scoring.diebold_mariano(e**2, e**2 + rng.normal(0, 1e-9, 400), 12)["p"] > 0.5
    assert scoring.diebold_mariano((0.5 * e) ** 2, e**2 + 0.5, 12)["p"] < 0.01


def test_coverage_and_pit_calibrated():
    rng = np.random.default_rng(2)
    y = rng.normal(size=5000)
    assert scoring.coverage(0, 1, y, 0.8) == pytest.approx(0.8, abs=0.02)
    assert np.histogram(scoring.pit(0, 1, y), 10, (0, 1))[0].min() > 400


# ------------------------------------------------------------- response lab
def test_local_projection_finds_planted_response_and_labels_identification(d):
    gm, pi = T.yoy(d["M2SL"]), T.yoy(d["CPIAUCSL"])
    res = local_projection(pi, make_shock(gm, pi, "recursive"), 24, identification="recursive")
    assert res.irf.loc[0, "shock"] == pytest.approx(0, abs=0.2)  # no contemporaneous effect planted
    assert res.irf.loc[24, "shock_lo"] > 0
    assert "RECURSIVE" in res.identification
    raw = local_projection(pi, make_shock(gm, pi, "raw"), 6, identification="raw")
    assert raw.identification == "ASSOCIATIONAL"


# ------------------------------------------------------------- provenance
def test_demo_figures_are_watermarked(d):
    from augur import views as V

    V.WATERMARK = "SYNTHETIC DATA"
    try:
        fig = V.sparkline(d["M2SL"])
        fig = V.base_layout(fig, "x")
        assert any("SYNTHETIC" in (a.text or "") for a in fig.layout.annotations)
    finally:
        V.WATERMARK = None


def test_first_release_vintage_preferred_when_cached(tmp_path):
    from augur.data.fred import DataStore

    s = pd.Series([1.0, 2.0], index=pd.date_range("2020-01-01", periods=2, freq="QS"), name="GDP")
    s.index.name = "date"
    s.to_frame().to_parquet(tmp_path / "GDP__first.parquet")
    st = DataStore(tmp_path, mode="cache", vintage="first")
    assert st.load("GDP").equals(s) and st.vintage_used["GDP"] == "first-release"


def test_alfred_request_and_parse(monkeypatch):
    from augur.data.fred import FredClient

    seen = {}

    class R:
        def json(self):
            return {
                "observations": [
                    {
                        "realtime_start": "2020-04-29",
                        "realtime_end": "2020-05-27",
                        "date": "2020-01-01",
                        "value": "100.0",
                    },
                    {"realtime_start": "2020-07-30", "realtime_end": "2020-08-26", "date": "2020-04-01", "value": "."},
                ]
            }

    c = FredClient(key="k")
    monkeypatch.setattr(c, "_get", lambda url, params: (seen.update(params), R())[1])
    r = c.fetch_first_release("GDP")
    assert seen["output_type"] == 4 and r.source == "alfred-first-release" and r.series.size == 1
    # v0.2.2: release dates travel as data, never in Series.attrs (attrs broke the parquet write).
    assert not r.series.attrs
    assert r.release_dates.loc["2020-01-01"] == pd.Timestamp("2020-04-29")


def test_live_code_path_via_cache(tmp_path, d):
    """Exercise the non-demo pipeline end to end (cache mode) without network access."""
    from augur.app.app import create_app
    from augur.data.fred import DataStore, FetchResult
    from augur.model import build

    st = DataStore(tmp_path, mode="cache")
    for sid, s in d.items():
        st._write_cache(FetchResult(s.rename(sid), "test-fixture", "2026-12-11T00:00:00+00:00"))
    b = build("cache", cache_dir=tmp_path, n_perm=20)
    assert not b.demo and "FRED" in b.provenance
    assert {k for k in b.errors if not k.startswith("DIVM4")} == set()
    app = create_app(b)
    from augur import views as V

    assert V.WATERMARK is None  # live mode is never watermarked as synthetic
    assert app.layout is not None
