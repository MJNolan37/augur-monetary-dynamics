"""Regression tests for the v0.2.2 review findings (v0.2.3 remediation).

Each test enters where a user or an automation would: HTTP (stubbed at FredClient._get only), the
`augur` CLI, the Dash server (Flask test client), or the model build. Nothing downstream is mocked.
"""

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from augur import catalog
from augur.arena.backtest import run_arena
from augur.arena.models import COMPOSITE_FEATURES, build_features
from augur.data import fred as fred_mod
from augur.data import synthetic
from augur.data.fred import (
    API_URL,
    FIRST_SUFFIX,
    MANIFEST_FIELDS,
    META_URL,
    DataStore,
    FredClient,
    active_manifest,
    normalize_manifest,
)
from augur.model import Link, build, link_checks, link_verdict
from augur.release_calendar import KNOWN_RELEASES, ReleaseCalendar

FRED_IDS = [k for k, m in catalog.CATALOG.items() if m.source == "fred"]


# ============================================================================ HTTP fixture
class _Resp:
    def __init__(self, js):
        self._js = js

    def json(self):
        return self._js


def _release_dates(values: dict[str, pd.Series]) -> dict[str, pd.Series]:
    """Plausible first-release dates: rule origin + 20 days, with every documented exception exact."""
    cal = ReleaseCalendar()
    out = {}
    for sid, s in values.items():
        idx = s.dropna().index
        rel = pd.Series(cal.origins(sid, idx) + pd.Timedelta(days=20), index=idx)
        for obs, (date, _src) in KNOWN_RELEASES.get(sid, {}).items():
            if pd.Timestamp(obs) in rel.index:
                rel[pd.Timestamp(obs)] = pd.Timestamp(date)
        out[sid] = rel
    return out


def fred_http_stub(values, first_values=None, release=None, drop_cpi_oct_2025=True):
    """Serves FRED API observations, ALFRED output_type=4 and series metadata, shaped like the real API."""
    first_values = first_values or values
    release = release or _release_dates(values)

    def get(self, url, params):
        sid = params["series_id"]
        if url == META_URL:
            m = catalog.get(sid)
            return _Resp({"seriess": [{"id": sid, "units": m.units, "frequency_short": m.freq}]})
        assert url == API_URL, url
        if params.get("output_type") in (1, 4):  # first release; for these fixtures each value has one period
            s, rel = first_values[sid].dropna(), release[sid]
            obs = [
                {
                    "realtime_start": rel[d].strftime("%Y-%m-%d"),
                    "realtime_end": "9999-12-31",
                    "date": d.strftime("%Y-%m-%d"),
                    "value": f"{v:.6f}",
                }
                for d, v in s.items()
                if d in rel.index
            ]
            return _Resp({"observations": obs})
        s = values[sid].dropna()
        if sid == "CPIAUCSL" and drop_cpi_oct_2025:
            s = s.drop(pd.Timestamp("2025-10-01"), errors="ignore")
        return _Resp({"observations": [{"date": d.strftime("%Y-%m-%d"), "value": f"{v:.6f}"} for d, v in s.items()]})

    return get


@pytest.fixture(scope="module")
def d():
    g = synthetic.generate()
    return {k: g[k].rename(k) for k in FRED_IDS}


@pytest.fixture
def no_sleep(monkeypatch):
    monkeypatch.setattr(fred_mod.time, "sleep", lambda *_: None)


@pytest.fixture
def refreshed_cache(tmp_path, d, monkeypatch, no_sleep):
    """A cache built by the production refresh paths (revised + ALFRED vintages); only HTTP is stubbed."""
    monkeypatch.setattr(FredClient, "_get", fred_http_stub(d, {k: v * 0.99 for k, v in d.items()}))
    st = DataStore(tmp_path, mode="live")
    st._client = FredClient(key="k")
    assert all(v.startswith("ok") for v in st.refresh_all().values())
    assert all(v.startswith("ok") for v in st.refresh_first_release().values())
    return tmp_path


# ============================================================================ Dash over HTTP
def _post_callback(app, client, output_contains: str, values: list):
    key = next(k for k in app.callback_map if output_contains in k)
    cb = app.callback_map[key]
    outputs = []
    for part in key.strip(".").split("..."):
        cid, prop = part.rsplit(".", 1)
        outputs.append({"id": cid, "property": prop})
    inputs = [{"id": i["id"], "property": i["property"], "value": v} for i, v in zip(cb["inputs"], values, strict=True)]
    payload = {
        "output": key,
        "outputs": outputs if len(outputs) > 1 else outputs[0],
        "inputs": inputs,
        "changedPropIds": [f"{inputs[0]['id']}.{inputs[0]['property']}"],
        "state": [],
    }
    return client.post("/_dash-update-component", data=json.dumps(payload), content_type="application/json")


def _smoke_app(b):
    from augur.app.app import create_app

    app = create_app(b)
    c = app.server.test_client()
    assert c.get("/").status_code == 200
    layout = c.get("/_dash-layout")
    assert layout.status_code == 200
    r = _post_callback(app, c, "ar-timing.children", ["CPI inflation", 12, "auto"])
    assert r.status_code == 200, r.data[:300]
    assert b"Release-date coverage" in r.data
    r = _post_callback(app, c, "ar-fc.figure", ["CPI inflation", 12, "auto", "money"])
    assert r.status_code == 200, r.data[:300]
    return layout.data.decode()


# ====================================================================== blocker 1: refresh → Dash
def test_manifest_schema_is_uniform_after_refresh(refreshed_cache):
    man = json.loads((refreshed_cache / "manifest.json").read_text())
    assert any(k.endswith(FIRST_SUFFIX) for k in man)
    for key, e in man.items():
        assert set(MANIFEST_FIELDS) <= set(e), key
        assert all(e[f] is not None for f in ("series", "vintage", "fetched_at", "first", "last")), key
        assert e["vintage"] == ("first-release" if key.endswith(FIRST_SUFFIX) else "revised")


@pytest.mark.parametrize("vintage", ["revised", "first"])
def test_dash_starts_after_vintage_refresh(refreshed_cache, vintage):
    """Refresh (revised + vintages) → reopen → bundle → Dash layout and both Arena callbacks, in both modes."""
    b = build("cache", cache_dir=refreshed_cache, vintage=vintage, n_perm=0, allow_revised_fallback=True)
    page = _smoke_app(b)
    assert "latest observation 20" in page  # a real date, from the vintage in use
    if vintage == "first":
        assert b.vintage_used["GDPC1"] == "first-release"


def test_dash_starts_with_legacy_values_only_cache(tmp_path, d, monkeypatch, no_sleep):
    """A cache written by v0.2.2 (old manifest schema, first-release files without release dates)."""
    monkeypatch.setattr(FredClient, "_get", fred_http_stub(d))
    st = DataStore(tmp_path, mode="live")
    st._client = FredClient(key="k")
    st.refresh_all()
    legacy = {
        sid: {k: v for k, v in e.items() if k in ("fetched_at", "source", "first", "last", "n")}
        for sid, e in st.manifest.items()
    }
    for sid in ("GDPC1", "PCEPI"):  # values-only first-release files + the old entry shape (no dates)
        frame = d[sid].dropna().to_frame(sid)
        frame.index.name = "date"
        frame.to_parquet(tmp_path / f"{sid}{FIRST_SUFFIX}.parquet")
        legacy[f"{sid}{FIRST_SUFFIX}"] = {
            "fetched_at": "2026-12-12T00:00:00+00:00",
            "source": "alfred-first-release",
            "n": 3,
        }
    (tmp_path / "manifest.json").write_text(json.dumps(legacy))
    for vintage in ("revised", "first"):
        b = build("cache", cache_dir=tmp_path, vintage=vintage, n_perm=0, allow_revised_fallback=True)
        _smoke_app(b)
        assert "GDPC1" not in b.calendar.first_release_dates  # values-only: timing is not claimed


def test_dash_starts_with_mixed_cache(tmp_path, d, monkeypatch, no_sleep):
    """First-release data for some series only; the banner and ledger follow the vintage each one uses."""
    monkeypatch.setattr(FredClient, "_get", fred_http_stub(d, {k: v * 0.99 for k, v in d.items()}))
    st = DataStore(tmp_path, mode="live")
    st._client = FredClient(key="k")
    st.refresh_all()
    st.refresh_first_release(ids=["GDPC1", "PCEPI"])
    b = build("cache", cache_dir=tmp_path, vintage="first", n_perm=0, allow_revised_fallback=True)
    act = active_manifest(b.manifest, b.vintage_used, list(b.raw))
    assert act["GDPC1"]["vintage"] == "first-release" and act["M2SL"]["vintage"] == "revised"
    assert b.vintage_used["M2SL"].startswith("revised (explicitly accepted fallback")
    _smoke_app(b)


def test_normalize_manifest_fills_schema_without_inventing_dates():
    man = normalize_manifest({"GDP": {"fetched_at": "x", "source": "s"}, "GDP__first": {"n": 3}, "junk": 5})
    assert man["GDP"]["vintage"] == "revised" and man["GDP__first"]["vintage"] == "first-release"
    assert man["GDP__first"]["series"] == "GDP" and man["GDP__first"]["last"] is None
    assert "junk" not in man


# ====================================================================== blocker 2: authenticated verifier
def _verify(tmp_path, monkeypatch, stub):
    from augur.cli import main

    monkeypatch.setenv("FRED_API_KEY", "fixture-key")
    monkeypatch.setattr(FredClient, "_get", stub)
    out = tmp_path / "live"
    code = 0
    try:
        main(["verify-live", "--out", str(out)])
    except SystemExit as e:
        code = e.code
    return code, json.loads((out / "live_integration.json").read_text())


def test_verify_live_accepts_valid_alfred_fixture(tmp_path, d, monkeypatch, no_sleep):
    """Normal entry point, credentialed branch, valid responses → every check passes, exit status 0."""
    code, res = _verify(tmp_path, monkeypatch, fred_http_stub(d))
    failed = [c for c in res["checks"] if c["status"] != "PASS"]
    assert code == 0 and res["gate"] == "PASS", failed[:5]
    cal = [c for c in res["checks"] if c["check"].startswith("calendar ")]
    expected = sum(len(t) for t in KNOWN_RELEASES.values())
    assert len(cal) == expected and {c["check"].split()[1] for c in cal} == set(KNOWN_RELEASES)


def test_verify_live_fails_with_exit_1_on_wrong_release_date(tmp_path, d, monkeypatch, no_sleep):
    rel = _release_dates(d)
    rel["PCEPI"][pd.Timestamp("2018-12-01")] = pd.Timestamp("2019-01-31")  # contradicts the documented date
    code, res = _verify(tmp_path, monkeypatch, fred_http_stub(d, release=rel))
    bad = [c for c in res["checks"] if c["status"] == "FAIL"]
    assert code == 1 and res["gate"] == "FAIL"
    assert [c["check"] for c in bad] == ["calendar PCEPI 2018-12-01"]


def test_verify_live_reports_missing_release_date_evidence(tmp_path, d, monkeypatch, no_sleep):
    rel = _release_dates(d)
    rel["GDP"] = rel["GDP"].drop(pd.Timestamp("2025-07-01"))  # ALFRED has no vintage for this observation
    code, res = _verify(tmp_path, monkeypatch, fred_http_stub(d, release=rel))
    msg = {c["check"]: c["detail"] for c in res["checks"] if c["status"] == "FAIL"}
    assert code == 1 and msg["calendar GDP 2025-07-01"] == "no ALFRED release date for this observation"


def test_verify_live_not_run_has_its_own_exit_status(tmp_path, monkeypatch):
    def down(self, url, params):
        raise RuntimeError("network unavailable")

    code, res = _verify(tmp_path, monkeypatch, down)
    assert code == 2 and res["gate"] == "NOT RUN"
    assert {c["status"] for c in res["checks"]} == {"NOT RUN"}


def test_no_module_reads_release_dates_from_attrs():
    """Contract check: release dates travel in FetchResult.release_dates, never Series.attrs."""
    src = Path(__file__).resolve().parents[1] / "src" / "augur"
    hits = [p.name for p in src.rglob("*.py") if 'attrs["realtime_start"]' in p.read_text()]
    assert hits == []


# ====================================================================== blocker 3: composite timing
@pytest.fixture(scope="module")
def raw(tmp_path_factory):
    # Portable scratch space (v0.2.5): a hard-coded /tmp failed on Windows.
    st = DataStore(tmp_path_factory.mktemp("augur-v023-demo"), mode="demo")
    return {k: st.load(k) for k in FRED_IDS}


def _async_calendar():
    """Codex's fixture: May 2005 BUSLOANS released June 7, May 2005 CONSUMER released July 22."""
    may = pd.Timestamp("2005-05-01")
    return ReleaseCalendar(
        "rules",
        {
            "BUSLOANS": pd.Series([pd.Timestamp("2005-06-07")], index=[may]),
            "CONSUMER": pd.Series([pd.Timestamp("2005-07-22")], index=[may]),
        },
    )


def _perturbed(raw):
    alt = dict(raw)
    alt["CONSUMER"] = raw["CONSUMER"].copy()
    alt["CONSUMER"][pd.Timestamp("2005-05-01")] *= 1.25
    return alt


def test_credit_feature_waits_for_latest_component(raw):
    cal = _async_calendar()
    f0, f1 = build_features(raw, cal)["credit_gdp_g"], build_features(_perturbed(raw), cal)["credit_gdp_g"]
    pre = f0.index <= pd.Timestamp("2005-06-01")
    pd.testing.assert_series_equal(f0[pre], f1[pre])
    # June data supersedes May at the July origin, so to show May becomes *usable* in July,
    # withhold June consumer credit in both worlds.
    no_june = lambda r: {**r, "CONSUMER": r["CONSUMER"].where(r["CONSUMER"].index != pd.Timestamp("2005-06-01"))}
    g0 = build_features(no_june(raw), cal)["credit_gdp_g"]
    g1 = build_features(no_june(_perturbed(raw)), cal)["credit_gdp_g"]
    pd.testing.assert_series_equal(g0[pre], g1[pre])
    assert g0["2005-07-01"] != pytest.approx(g1["2005-07-01"])


def test_v022_credit_timing_would_have_leaked(raw):
    """The defect itself: timing the sum by BUSLOANS alone lets the withheld May value in at June."""
    from augur import transforms as T

    cal = _async_calendar()
    grid = pd.date_range("2004-01-01", "2006-01-01", freq="MS")
    old = [
        cal.known(T.yoy(r["BUSLOANS"] + r["CONSUMER"]).rename("BUSLOANS"), "BUSLOANS", grid)
        for r in (raw, _perturbed(raw))
    ]
    assert old[0]["2005-06-01"] != pytest.approx(old[1]["2005-06-01"])


def test_credit_forecasts_invariant_before_later_release(raw):
    cal = _async_calendar()
    fc = [
        run_arena(r, "CPI inflation", 12, "auto", cal=cal).forecasts.query("model == 'credit'").set_index("origin")
        for r in (raw, _perturbed(raw))
    ]
    pre = fc[0].index[fc[0].index <= pd.Timestamp("2005-06-01")]
    assert len(pre) > 100
    pd.testing.assert_series_equal(fc[0].loc[pre, "mean"], fc[1].loc[pre, "mean"])
    assert not np.allclose(fc[0].loc["2005-07-01":, "mean"], fc[1].loc["2005-07-01":, "mean"])


def test_composite_schedule_in_timing_disclosure(raw):
    cal = _async_calendar()
    parts, lags = COMPOSITE_FEATURES["credit_gdp_g"]
    org, tier = cal.origins_multi(parts, pd.DatetimeIndex(["2005-05-01"]), lags)
    assert org.iloc[0] == pd.Timestamp("2005-07-01")
    assert tier.iloc[0] == "rule"  # t−12 inputs are rule-timed, so the composite is only as good as those
    t = run_arena(raw, "CPI inflation", 12, "auto", cal=cal).timing.set_index("series")
    assert "BUSLOANS+CONSUMER" in t.index
    assert "latest input" in t.loc["BUSLOANS+CONSUMER", "name"]


# ====================================================================== medium: honest disclosure
def test_verified_release_dates_with_revised_values_are_not_real_time(raw):
    idx = raw["M2SL"].dropna().index
    cal = ReleaseCalendar(
        "rules", {"M2SL": pd.Series(idx + pd.DateOffset(months=1) + pd.Timedelta(days=10), index=idx)}
    )
    t = run_arena(raw, "CPI inflation", 12, "auto", cal=cal).timing.set_index("series")
    assert t.loc["M2SL", "release-date status"] == "release dates verified"
    assert t.loc["M2SL", "real-time inputs"] == "no: revised values"
    assert t.loc["M2SL", "training obs"] > 0 and t.loc["M2SL", "evaluation obs"] > 0


def test_arena_text_discloses_revised_values_and_approximate_calendar():
    from augur.app.layers import arena_tab

    b = build("demo", n_perm=0)
    txt = str(arena_tab(b, lambda *a, **k: None, lambda *a, **k: None, {}))
    assert "pseudo-real-time" in txt and "only data published at the time" not in txt


# ====================================================================== medium: Link Screen states
def _link(**kw):
    base = dict(name="x→y", x="x", y="y", hypothesis="", expected_sign=1, corr=0.5, recent=0.5)
    base.update(kw)
    return Link(**base)


def test_unavailable_significance_never_passes():
    L = _link(p_fw=np.nan, second_half=0.4, annual=0.6, annual_band=0.2)
    assert link_checks(L)["significance"] == "unavailable"
    assert link_verdict(L).startswith("inconclusive")


def test_annual_check_gates_the_verdict():
    L = _link(p_fw=0.01, second_half=0.4, annual=0.1, annual_band=0.25)
    assert link_checks(L)["annual"] == "fail"
    assert link_verdict(L) == "not confirmed in annual (non-overlapping) sample"
    ok = _link(p_fw=0.01, second_half=0.4, annual=0.6, annual_band=0.25)
    assert link_verdict(ok) == "passes all three checks"


def test_alternate_month_link_is_inconclusive_not_positive():
    from augur.model import LINKS, evaluate_links

    proto = LINKS[0]
    idx = pd.date_range("1970-01-01", periods=600, freq="MS")
    x = pd.Series(np.random.default_rng(0).normal(size=600), index=idx).cumsum()
    menu = {proto.x: x.iloc[::2], proto.y: x.shift(8).iloc[::2] * proto.expected_sign}
    L = [m for m in evaluate_links(menu, n_perm=49) if m.name == proto.name][0]
    assert L.checks["significance"] == "unavailable"
    assert not L.verdict.startswith(("passes", "held"))


def test_link_p_value_reports_its_own_lag_and_sample():
    from augur.model import evaluate_links, research_menu

    b = build("demo", n_perm=0)
    links = evaluate_links(research_menu(b), n_perm=49)
    tested = [L for L in links if np.isfinite(L.p_fw)]
    assert tested and all(L.p_lag is not None and L.p_n >= 48 and "–" in L.p_sample for L in tested)


# ====================================================================== gate: evidence provenance
def test_gate_rejects_stale_or_unprovenanced_monte_carlo_evidence():
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "validation" / "statistical"))
    import provenance

    meta = provenance.record("mc_application_path", {"null_draws": 499})
    assert provenance.check(meta, "mc_application_path") == []
    meta["source_sha256"]["src/augur/analytics/leadlag.py"] = "0" * 64
    assert provenance.check(meta, "mc_application_path") == [
        "mc_application_path: src/augur/analytics/leadlag.py changed since the study ran"
    ]
    assert provenance.check({}, "mc_lag_screen")  # no provenance → not evidence
