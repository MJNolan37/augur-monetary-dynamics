"""Regression tests for the four v0.2.1 review cases (v0.2.2 remediation).

Each test reproduces a case through the production code path; only HTTP is stubbed.
"""

import numpy as np
import pandas as pd
import pytest

from augur import catalog
from augur import transforms as T
from augur.analytics import leadlag
from augur.arena.backtest import _by_resolution, run_arena
from augur.arena.models import build_features
from augur.data import synthetic
from augur.data.fred import DataStore, FetchResult, FirstReleaseMissing, FredClient
from augur.release_calendar import ReleaseCalendar


# ====================================================================== case 1: first-release round trip
class _Resp:
    def __init__(self, js):
        self._js = js

    def json(self):
        return self._js


def _alfred_stub(values: dict[str, pd.Series], release: dict[str, pd.Series]):
    """Stub of FredClient._get that serves ALFRED-shaped JSON for any series id (HTTP only)."""

    def get(url, params):
        sid = params["series_id"]
        s, rel = values[sid].dropna(), release[sid]
        obs = [
            {
                "realtime_start": rel[d].strftime("%Y-%m-%d"),
                "realtime_end": "9999-12-31",
                "date": d.strftime("%Y-%m-%d"),
                "value": f"{v:.6f}",
            }
            for d, v in s.items()
        ]
        obs.append({"realtime_start": "2026-01-05", "realtime_end": "9999-12-31", "date": "1900-01-01", "value": "."})
        return _Resp({"observations": obs})

    return get


def test_regression_first_release_refresh_writes_and_reloads(tmp_path):
    """Reviewer case: refresh failed with 'Object of type Series is not JSON serializable'."""
    vals = {"GDP": pd.Series([100.0], index=pd.to_datetime(["2025-07-01"]))}
    rel = {"GDP": pd.Series(pd.to_datetime(["2025-12-23"]), index=pd.to_datetime(["2025-07-01"]))}
    st = DataStore(tmp_path, mode="live")
    st._client = FredClient(key="k")
    st._client._get = _alfred_stub(vals, rel)
    saved = catalog.CATALOG
    catalog.CATALOG = {"GDP": saved["GDP"]}
    try:
        status = st.refresh_first_release()
    finally:
        catalog.CATALOG = saved
    assert status["GDP"].startswith("ok"), status
    assert (tmp_path / "GDP__first.parquet").exists()
    fresh = DataStore(tmp_path, mode="cache", vintage="first")
    s = fresh.load("GDP")
    assert s.dropna().loc["2025-07-01"] == 100.0
    assert fresh.first_release_dates["GDP"].loc["2025-07-01"] == pd.Timestamp("2025-12-23")
    cal = ReleaseCalendar(first_release_dates=fresh.first_release_dates)
    org, tiers = cal.origins_and_tiers("GDP", pd.DatetimeIndex(["2025-07-01"]))
    assert org.iloc[0] == pd.Timestamp("2025-12-01") and tiers.iloc[0] == "ALFRED first release"
    k = cal.known(s, "GDP", pd.date_range("2025-09-01", "2026-01-01", freq="MS"))
    assert np.isnan(k["2025-11-01"]) and k["2025-12-01"] == 100.0


def test_fetch_result_carries_release_dates_as_data_not_attrs():
    c = FredClient(key="k")
    c._get = _alfred_stub(
        {"GDP": pd.Series([1.0], index=pd.to_datetime(["2025-07-01"]))},
        {"GDP": pd.Series(pd.to_datetime(["2025-12-23"]), index=pd.to_datetime(["2025-07-01"]))},
    )
    r = c.fetch_first_release("GDP")
    assert r.series.attrs == {} and r.release_dates.loc["2025-07-01"] == pd.Timestamp("2025-12-23")


def test_missing_first_release_requires_explicit_choice(tmp_path):
    from augur.model import build

    st = DataStore(tmp_path, mode="cache")
    for sid, s in synthetic.generate().items():
        st._write_cache(FetchResult(s.rename(sid), "fixture", "2026-12-12T00:00:00+00:00"))
    with pytest.raises(FirstReleaseMissing) as e:
        build("cache", cache_dir=tmp_path, vintage="first", n_perm=0)
    assert {"GDP", "GDPC1", "PCEPI", "CPIAUCSL"} <= set(e.value.missing)  # every affected series surfaced
    b = build("cache", cache_dir=tmp_path, vintage="first", n_perm=0, allow_revised_fallback=True)
    assert b.vintage_used["GDPC1"].startswith("revised (explicitly accepted")


def test_end_to_end_vintage_cache_fixture(tmp_path):
    """Revised cache + ALFRED first-release cache (stubbed HTTP) → build → calendar → Arena features."""
    from augur.model import build

    d = synthetic.generate()
    st = DataStore(tmp_path, mode="live")
    for sid, s in d.items():
        st._write_cache(FetchResult(s.rename(sid), "fixture", "2026-12-12T00:00:00+00:00"))
    first_vals = {sid: s * 0.99 for sid, s in d.items()}  # first releases differ from revised values
    rel = {}
    cal0 = ReleaseCalendar()
    for sid, s in d.items():
        if sid in catalog.CATALOG and catalog.get(sid).revisable:
            org = cal0.origins(sid, s.dropna().index)
            rel[sid] = pd.Series(org + pd.Timedelta(days=20), index=s.dropna().index)
    st._client = FredClient(key="k")
    st._client._get = _alfred_stub(first_vals, rel)
    status = st.refresh_first_release()
    assert all(v.startswith("ok") for v in status.values()), status
    b = build("cache", cache_dir=tmp_path, vintage="first", n_perm=0)
    assert b.vintage_used["GDPC1"] == "first-release"
    # v0.2.4: first-release values feed the Arena; the Observatory keeps one coherent (revised) vintage.
    assert b.arena_inputs["GDPC1"].dropna().iloc[-1] == pytest.approx(d["GDPC1"].dropna().iloc[-1] * 0.99)
    assert b.raw["GDPC1"].dropna().iloc[-1] == pytest.approx(d["GDPC1"].dropna().iloc[-1])
    assert "GDPC1" in b.calendar.first_release_dates
    F = build_features(b.arena_inputs, b.calendar)
    used = b.calendar.known(b.arena_inputs["GDPC1"], "GDPC1").attrs["obs_date"]
    assert used["2025-11-01"] < pd.Timestamp("2025-07-01") <= used["2025-12-01"]
    assert np.isfinite(F.loc["2025-12-01", "excess"])
    r = run_arena(b.arena_inputs, "CPI inflation", 12, "auto", cal=b.calendar, vintage_used=b.vintage_used)
    t = r.timing.set_index("series")
    assert t.loc["GDPC1", "evaluation: ALFRED"] > 0.9 and t.loc["GDPC1", "values"] == "first-release"


# ====================================================================== case 2: December 2018 PCE
@pytest.fixture(scope="module")
def raw(tmp_path_factory):
    st = DataStore(tmp_path_factory.mktemp("c"), mode="demo")
    return {k: st.load(k) for k in catalog.CATALOG if catalog.get(k).source == "fred"}


def test_regression_dec_2018_pce_not_known_before_march_2019():
    for mode in ("rules", "conservative"):
        o = ReleaseCalendar(mode).release_origin_of("PCEPI", pd.DatetimeIndex(["2018-12-01"])).iloc[0]
        assert o == pd.Timestamp("2019-03-01"), mode
    jan = ReleaseCalendar().release_origin_of("PCEPILFE", pd.DatetimeIndex(["2019-01-01", "2019-02-01"]))
    assert list(jan) == [pd.Timestamp("2019-03-01"), pd.Timestamp("2019-04-01")]


def test_dec_2018_pce_perturbation_invariance(raw):
    """Changing December 2018 PCE must not move January/February 2019 features or forecasts; March may."""
    pert = dict(raw)
    s = raw["PCEPI"].copy()
    s["2018-12-01"] *= 1.10
    pert["PCEPI"] = s
    F0, F1 = build_features(raw), build_features(pert)
    for o in ("2019-01-01", "2019-02-01"):
        assert F0.loc[o, "pi_pce"] == pytest.approx(F1.loc[o, "pi_pce"]), o
    # March: the observation becomes usable. (January 2019 is also released in March and is newer, so prove
    # usability with December as the newest observation.)
    cut = {**raw, "PCEPI": raw["PCEPI"][:"2018-12-01"]}
    k = ReleaseCalendar().known(T.yoy(cut["PCEPI"]), "PCEPI", pd.date_range("2018-12-01", "2019-04-01", freq="MS"))
    assert k.attrs["obs_date"]["2019-02-01"] == pd.Timestamp("2018-11-01")
    assert k.attrs["obs_date"]["2019-03-01"] == pd.Timestamp("2018-12-01")
    a = run_arena(raw, "PCE inflation", 12, "1995-01-01").forecasts
    b = run_arena(pert, "PCE inflation", 12, "1995-01-01").forecasts
    key = ["origin", "model"]
    for o in ("2019-01-01", "2019-02-01"):
        fa = a[a["origin"] == o].set_index(key)["mean"]
        fb = b[b["origin"] == o].set_index(key)["mean"]
        assert len(fa) > 3 and np.allclose(fa, fb.loc[fa.index]), o
    # (Forecasts from March onward may use December; the newest-observation check above proves availability.)


def test_arena_reports_point_in_time_verification(raw):
    r = run_arena(raw, "PCE inflation", 12, "auto")
    t = r.timing.set_index("series")
    assert t.loc["PCEPI", "evaluation: exceptions"] > 0
    assert t.loc["M2SL", "release-date status"] == "assumed (rule-based)"
    assert t.loc["M2SL", "real-time inputs"] == "no: revised values, assumed release dates"
    assert any(n.startswith("Not a real-time test") for n in r.notes)


# ====================================================================== case 3: resolution dating
def test_regression_delayed_outcome_carries_three_dates(raw):
    r = run_arena(raw, "Core PCE inflation", 12, "auto")
    row = r.forecasts[(r.forecasts["origin"] == "2024-11-01") & (r.forecasts["model"] == "naive")].iloc[0]
    assert row["obs"] == pd.Timestamp("2025-10-01") and row["resolved"] == pd.Timestamp("2026-01-01")


def _toy_common():
    """Two models, five origins; origins 4 and 5 resolve together, late (a delayed joint release)."""
    origins = pd.to_datetime(["2020-01-01", "2020-02-01", "2020-03-01", "2020-04-01", "2020-05-01"])
    resolved = pd.to_datetime(["2021-02-01", "2021-03-01", "2021-04-01", "2021-08-01", "2021-08-01"])
    rows = []
    for m, scale in (("naive", 1.0), ("m2", 0.5)):
        for i, (o, r) in enumerate(zip(origins, resolved, strict=True)):
            rows.append({"origin": o, "model": m, "resolved": r, "sqerr": scale * (i + 1), "logs": -scale * (i + 1)})
    return pd.DataFrame(rows)


def test_scores_update_only_when_outcomes_resolve():
    c = _toy_common()
    base = _by_resolution(c, "sqerr", 4, "sum")
    c2 = c.copy()
    c2.loc[c2["origin"] == "2020-04-01", "sqerr"] *= 100  # change a late-resolving outcome
    pert = _by_resolution(c2, "sqerr", 4, "sum")
    before = base.index < "2021-08-01"
    pd.testing.assert_frame_equal(base[before], pert[before])  # nothing learned before publication
    assert not np.allclose(base.loc["2021-08-01"], pert.loc["2021-08-01"])
    # months between resolutions carry the last state forward (no update at origin + h)
    assert base.loc["2021-05-01"].equals(base.loc["2021-04-01"])


def test_same_month_outcomes_enter_together():
    c = _toy_common()
    s = _by_resolution(c, "sqerr", 6, "sum")["naive"]
    assert s.loc["2021-07-01"] == pytest.approx(1 + 2 + 3)  # neither joint outcome yet
    assert s.loc["2021-08-01"] == pytest.approx(1 + 2 + 3 + 4 + 5)  # both at once; no intermediate state


def test_outcome_chart_uses_observation_month(raw):
    from augur import views_arena as VA

    r = run_arena(raw, "Core PCE inflation", 12, "auto")
    fig = VA.forecast_fig(r.forecasts, "naive", "Naive", None, 12)
    xs = pd.to_datetime(fig.data[1].x)
    obs = r.forecasts[r.forecasts["model"] == "naive"].sort_values("obs")["obs"]
    assert list(xs) == list(obs)


# ====================================================================== case 4: calendar before runs
def test_regression_alternate_months_are_not_consecutive():
    idx = pd.date_range("1970-01-01", periods=600, freq="MS")
    x = pd.Series(np.random.default_rng(0).normal(size=600), index=idx)
    y = x.shift(8)
    xs, ys = x.iloc[::2], y.iloc[::2]
    assert leadlag.peak_lag(leadlag.cross_correlation(xs, ys, 30))[0] == 8  # descriptive scan: calendar-aware
    out = leadlag.peak_significance(xs, ys, 30, 0, n_perm=99)
    assert out["n"] == 1 and np.isnan(out["p_familywise"]) and out["available"] is False
    with pytest.raises(ValueError, match="unavailable"):
        leadlag.granger(xs, ys, 12)


def test_dropped_row_and_nan_month_select_the_same_sample():
    idx = pd.date_range("1980-01-01", periods=300, freq="MS")
    rng = np.random.default_rng(1)
    x = pd.Series(rng.normal(size=300), index=idx)
    y = pd.Series(rng.normal(size=300), index=idx)
    gap = pd.Timestamp("2000-06-01")
    a = leadlag.peak_significance(x.drop(gap), y.drop(gap), 30, 0, n_perm=99, seed=3)
    xn = x.copy()
    xn[gap] = np.nan
    b = leadlag.peak_significance(xn, y, 30, 0, n_perm=99, seed=3)
    assert a["n"] == b["n"] < 300 and a["start"] == b["start"] and a["p_familywise"] == b["p_familywise"]


def test_non_month_start_dates_are_rejected():
    idx = pd.date_range("1980-01-31", periods=120, freq="ME")
    s = pd.Series(np.arange(120.0), index=idx)
    with pytest.raises(ValueError, match="month starts"):
        leadlag.peak_significance(s, s, 12, 0, n_perm=19)


def test_first_release_cache_without_release_dates_uses_rule_timing(tmp_path):
    """A values-only cache is still first-release data, but its timing is not claimed as verified."""
    from augur.data.fred import DataStore

    s = pd.Series([1.0, 2.0], index=pd.date_range("2020-01-01", periods=2, freq="QS"), name="GDP")
    s.index.name = "date"
    s.to_frame().to_parquet(tmp_path / "GDP__first.parquet")
    st = DataStore(tmp_path, mode="cache", vintage="first")
    assert st.load("GDP").equals(s)
    assert "GDP" not in st.first_release_dates
