"""Validation suite: transforms, unit handling, identities, and recovery of planted structure."""

import numpy as np
import pandas as pd
import pytest

from augur import catalog
from augur import transforms as T
from augur.analytics import credit, events, leadlag, liquidity, money, recession
from augur.data import synthetic
from augur.data.fred import DataStore, _redact


@pytest.fixture(scope="module")
def d():
    return synthetic.generate()


# ---------------------------------------------------------------- transforms
def test_yoy_monthly_exact():
    s = pd.Series(100 * 1.01 ** np.arange(36), index=pd.date_range("2000-01-01", periods=36, freq="MS"), name="X")
    assert T.yoy(s).dropna().sub((1.01**12 - 1) * 100).abs().max() < 1e-9


def test_yoy_quarterly_uses_four_periods():
    s = pd.Series(100 * 1.02 ** np.arange(12), index=pd.date_range("2000-01-01", periods=12, freq="QS"), name="X")
    assert T.yoy(s).dropna().sub((1.02**4 - 1) * 100).abs().max() < 1e-9


def test_annualized_constant_growth():
    s = pd.Series(np.exp(np.arange(40) * np.log(1.005)), index=pd.date_range("2000-01-01", periods=40, freq="MS"))
    a = T.annualized(s, 3).dropna()
    assert np.allclose(a, (1.005**12 - 1) * 100)


def test_to_monthly_respects_catalog_aggregation():
    idx = pd.date_range("2020-01-01", "2020-02-29", freq="D")
    s = pd.Series(np.arange(len(idx), dtype=float), index=idx, name="WALCL")  # catalog: last
    assert T.to_monthly(s).loc["2020-01-01"] == 30.0
    s.name = "RRPONTSYD"  # catalog: mean
    assert T.to_monthly(s).loc["2020-01-01"] == 15.0


def test_log_trend_gap_zero_on_exact_trend():
    idx = pd.date_range("2010-01-01", "2024-12-01", freq="MS")
    s = pd.Series(np.exp(0.005 * np.arange(len(idx))), index=idx, name="M")
    _, gap = T.log_trend_gap(s, "2010-01-01", "2019-12-01")
    assert gap.abs().max() < 0.05


# ---------------------------------------------------------------- units & plumbing
def test_net_liquidity_units(d):
    nl = liquidity.net_liquidity(d["WALCL"], d["WTREGEN"], d["RRPONTSYD"])
    # WALCL is in millions: $6.8tn must come out as ~6,800 billions, not 6.8 million
    assert 500 < nl["Fed assets"].iloc[-1] < 20_000
    assert np.allclose(nl["Net liquidity"], nl["Fed assets"] - nl["TGA"] - nl["ON RRP"])
    assert (nl.loc[:"2013-09-01", "ON RRP"] == 0).all()  # facility did not exist


def test_contributions_sum_to_change(d):
    nl = liquidity.net_liquidity(d["WALCL"], d["WTREGEN"], d["RRPONTSYD"])
    c = liquidity.contribution_to_change(nl)
    assert np.allclose(c[["Fed assets", "TGA", "ON RRP"]].sum(axis=1), c["Net liquidity Δ"])


def test_every_dollar_series_has_scale():
    for s in catalog.CATALOG.values():
        if "Dollars" in s.units and "Chained" not in s.units:
            assert s.to_billions is not None, s.id
            expected = {"Millions": 1e-3, "Billions": 1.0}
            key = "Millions" if "Millions" in s.units else "Billions"
            assert s.to_billions == expected[key], s.id


# ---------------------------------------------------------------- identities
def test_equation_of_exchange_is_exact(d):
    dec = money.exchange_decomposition(d["M2SL"], d["GDP"], d["GDPC1"])
    assert dec["resid MV"].abs().max() < 1e-9
    assert dec["resid PY"].abs().max() < 1e-9


def test_implied_velocity_matches_fred_construction(d):
    v = money.implied_velocity(d["GDP"], d["M2SL"])
    both = pd.concat([v, d["M2V"]], axis=1).dropna()
    assert (both.iloc[:, 0] / both.iloc[:, 1] - 1).abs().max() < 1e-12


# ---------------------------------------------------------------- planted structure is recovered
def test_leadlag_recovers_planted_inflation_lag(d):
    gm, pi = T.yoy(d["M2SL"]), T.yoy(d["CPIAUCSL"])
    k, r = leadlag.peak_lag(leadlag.cross_correlation(gm, pi, 36))
    assert abs(k - synthetic.PLANTED_INFLATION_LAG) <= 3 and r > 0.5


def test_leadlag_sign_convention():
    idx = pd.date_range("1990-01-01", periods=400, freq="MS")
    x = pd.Series(np.random.default_rng(0).normal(size=400), index=idx)
    y = x.shift(5) + 0.1 * pd.Series(np.random.default_rng(1).normal(size=400), index=idx)
    assert leadlag.peak_lag(leadlag.cross_correlation(x, y, 12), leads_only=False)[0] == 5  # + = x leads


def test_effective_n_shrinks_for_persistent_series():
    idx = pd.date_range("1990-01-01", periods=500, freq="MS")
    rng = np.random.default_rng(3)
    a = pd.Series(np.cumsum(rng.normal(size=500)) * 0.1, index=idx).diff().rolling(12).mean().dropna()
    b = pd.Series(np.cumsum(rng.normal(size=500)) * 0.1, index=idx).diff().rolling(12).mean().dropna()
    assert leadlag.effective_n(a, b) < len(a) / 3


def test_velocity_demand_recovers_semi_elasticity(d):
    vd = money.velocity_demand(d["M2V"], d["TB3MS"])
    assert vd["slope_levels"] == pytest.approx(synthetic.PLANTED_VELOCITY_SEMI_ELASTICITY, abs=0.01)
    assert vd["slope_diffs"] == pytest.approx(synthetic.PLANTED_VELOCITY_SEMI_ELASTICITY, abs=0.01)


def test_probit_has_negative_slope(d):
    fit = recession.fit_probit(d["T10Y3M"], d["USREC"])
    assert fit["b"] < 0 and fit["model"].pvalues["spread"] < 0.01
    assert fit["prob"].between(0, 1).all()


def test_granger_detects_planted_lead(d):
    gm, pi = T.yoy(d["M2SL"]), T.yoy(d["CPIAUCSL"])
    g = leadlag.granger(gm.diff(), pi.diff(), 12)
    assert g["p"].min() < 0.01


# ---------------------------------------------------------------- events & credit
def test_conditional_outcomes_shape(d):
    gm, pi = T.yoy(d["M2SL"]), T.yoy(d["CPIAUCSL"])
    tab = events.conditional_outcomes(gm, events.forward_change(pi, 12))
    assert list(tab.index) == ["Q1", "Q2", "Q3", "Q4", "Q5"]
    assert tab["median"].iloc[-1] > tab["median"].iloc[0]  # planted: more money -> more inflation later
    assert (tab["episodes"] <= tab["n"]).all()


def test_episode_counter():
    idx = pd.DatetimeIndex(["2000-01-01", "2000-02-01", "2000-03-01", "2005-01-01", "2005-02-01"])
    assert events._episodes(idx) == 2


def test_credit_impulse_zero_for_constant_flow():
    idx = pd.date_range("2000-01-01", periods=60, freq="MS")
    loans = pd.Series(1000 + 10 * np.arange(60.0), index=idx, name="TOTLL")  # constant flow of 10/mo
    gdp = pd.Series(20000.0, index=pd.date_range("2000-01-01", periods=20, freq="QS"))
    assert credit.credit_impulse(loans, gdp).abs().max() < 1e-9


# ---------------------------------------------------------------- data layer
def test_demo_store_and_unknown_ids(tmp_path):
    st = DataStore(tmp_path, mode="demo")
    assert st.is_demo and st.load("M2SL").size > 100
    with pytest.raises(KeyError):
        st.load("NOT_A_SERIES")


def test_cache_roundtrip_offline(tmp_path):
    from augur.data.fred import FetchResult

    st = DataStore(tmp_path, mode="cache")
    s = pd.Series([1.0, 2.0, 3.0], index=pd.date_range("2020-01-01", periods=3, freq="MS"), name="M2SL")
    s.index.name = "date"
    st._write_cache(FetchResult(s, "test", "2026-01-01T00:00:00+00:00"))
    assert DataStore(tmp_path, mode="cache").load("M2SL").equals(s)


def test_api_key_is_redacted():
    assert "SECRET123" not in _redact("GET ...?api_key=SECRET123 failed", "SECRET123")


# ---------------------------------------------------------------- FRED transports (mocked: no network in CI)
class _Resp:
    def __init__(self, text=None, js=None):
        self.text, self._js, self.status_code = text, js, 200

    def raise_for_status(self):
        pass

    def json(self):
        return self._js


def test_fredgraph_csv_parsing_handles_missing(monkeypatch):
    from augur.data.fred import FredClient

    csv = "observation_date,T10Y3M\n2024-01-02,-1.20\n2024-01-03,.\n2024-01-04,-1.18\n"
    c = FredClient(key="")
    monkeypatch.setattr(c, "_get", lambda url, params: _Resp(text=csv))
    r = c.fetch("T10Y3M")
    assert r.source == "fredgraph-csv" and list(r.series.values) == [-1.20, -1.18]


def test_api_json_parsing(monkeypatch):
    from augur.data.fred import FredClient

    js = {"observations": [{"date": "2024-01-01", "value": "21000.5"}, {"date": "2024-02-01", "value": "."}]}
    c = FredClient(key="abc")
    monkeypatch.setattr(c, "_get", lambda url, params: _Resp(js=js))
    r = c.fetch("M2SL")
    assert r.source == "fred-api" and r.series.iloc[0] == 21000.5 and r.series.size == 1


def test_growth_benchmark_arithmetic():
    idx_q = pd.date_range("1990-01-01", periods=80, freq="QS")
    rgdp = pd.Series(100 * 1.03 ** (np.arange(80) / 4), index=idx_q)  # 3% real growth
    idx_m = pd.date_range("1990-01-01", periods=240, freq="MS")
    m = pd.Series(100 * 1.07 ** (np.arange(240) / 12), index=idx_m)  # 7% money growth
    bm = money.growth_benchmark(m, rgdp, target=2.0).dropna()
    assert np.allclose(bm["Benchmark (trend real + target)"], 5.0, atol=1e-6)
    assert np.allclose(bm["Excess vs benchmark"], 2.0, atol=1e-6)


def test_external_series_requires_file(tmp_path, monkeypatch):
    monkeypatch.setenv("AUGUR_EXTERNAL", str(tmp_path))
    st = DataStore(tmp_path / "c", mode="cache")
    with pytest.raises(FileNotFoundError):
        st.load("DIVM4")
    (tmp_path / "DIVM4.csv").write_text("date,value\n2024-01-01,25000\n2024-02-01,25100\n")
    assert st.load("DIVM4").iloc[-1] == 25100
