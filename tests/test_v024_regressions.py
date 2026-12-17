"""Regression tests for the v0.2.3 review findings (v0.2.4 remediation).

Finding 1 replays the reviewer's PCEPI counterexample through the production ALFRED parser and cache
(only HTTP is stubbed). Finding 2 perturbs withheld month-end rate data. Finding 3 feeds Gate 4 missing,
contradictory, keyless, stale, future-dated, wrong-release and fixture-only evidence, and one complete
authenticated fixture.
"""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from augur import catalog
from augur.arena.backtest import ArenaUnavailable, recession_backtest, run_arena
from augur.arena.models import build_features, target_series
from augur.data import fred as fred_mod
from augur.data import synthetic
from augur.data.fred import API_URL, META_URL, DataStore, FredClient, same_vintage_base
from augur.live_evidence import assess, release_identity, required_checks
from augur.model import build
from augur.release_calendar import KNOWN_RELEASES, ReleaseCalendar

FRED_IDS = [k for k, m in catalog.CATALOG.items() if m.source == "fred"]
AUG22, AUG23 = pd.Timestamp("2022-08-01"), pd.Timestamp("2023-08-01")


class _Resp:
    def __init__(self, js):
        self._js = js

    def json(self):
        return self._js


def _release_dates(values):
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


def _pcepi_vintages(drop_sept_2023_rebase=False):
    """The reviewer's public ALFRED facts for PCEPI, as real-time periods.

    Aug 2022 first published 123.721 (Sept 30, 2022 vintage); in the Sept 29, 2023 vintage (after the
    comprehensive update rebased the index) Aug 2022 reads 116.890 and Aug 2023 first appears at 120.953.
    """
    rows = [
        (AUG22, "2022-09-30", "2023-09-28", 123.721),
        (AUG23, "2023-09-29", "9999-12-31", 120.953),
    ]
    if not drop_sept_2023_rebase:
        rows.append((AUG22, "2023-09-29", "9999-12-31", 116.890))
    return rows


def fred_http_stub(values, pcepi_rows):
    """FRED API (observations, metadata) and ALFRED (output_type 1 and 4) with PCEPI's real vintages."""
    release = _release_dates(values)

    def periods(sid):
        s, rel = values[sid].dropna(), release[sid]
        out = [(d, rel[d].strftime("%Y-%m-%d"), "9999-12-31", v) for d, v in s.items() if d not in (AUG22, AUG23)]
        if sid == "PCEPI":
            out += pcepi_rows
        else:
            out += [(d, rel[d].strftime("%Y-%m-%d"), "9999-12-31", s[d]) for d in (AUG22, AUG23) if d in s.index]
        return out

    def get(self, url, params):
        sid = params["series_id"]
        if url == META_URL:
            m = catalog.get(sid)
            return _Resp({"seriess": [{"units": m.units, "frequency_short": m.freq}]})
        assert url == API_URL
        ot = params.get("output_type")
        if ot in (1, 4):
            rows = periods(sid)
            if ot == 4:  # initial release only: the earliest period of each date
                first = {}
                for d, rs, re_, v in sorted(rows, key=lambda r: (r[0], r[1])):
                    first.setdefault(d, (d, rs, re_, v))
                rows = list(first.values())
            obs = [
                {"date": d.strftime("%Y-%m-%d"), "realtime_start": rs, "realtime_end": re_, "value": f"{v:.6f}"}
                for d, rs, re_, v in rows
            ]
            return _Resp({"observations": obs, "count": len(obs)})
        s = values[sid].dropna()
        if sid == "CPIAUCSL":
            s = s.drop(pd.Timestamp("2025-10-01"), errors="ignore")
        if sid == "PCEPI":  # latest revised (post-rebase) levels for the two months
            s = s.copy()
            s[AUG22], s[AUG23] = 116.890, 121.0
        return _Resp({"observations": [{"date": d.strftime("%Y-%m-%d"), "value": f"{v:.6f}"} for d, v in s.items()]})

    return get


@pytest.fixture(scope="module")
def d():
    g = synthetic.generate()
    return {k: g[k].rename(k) for k in FRED_IDS}


def _refreshed(tmp_path, d, monkeypatch, rows):
    monkeypatch.setattr(fred_mod.time, "sleep", lambda *_: None)
    monkeypatch.setattr(FredClient, "_get", fred_http_stub(d, rows))
    st = DataStore(tmp_path, mode="live")
    st._client = FredClient(key="k")
    assert all(v.startswith("ok") for v in st.refresh_all().values())
    status = st.refresh_first_release()
    assert all(v.startswith("ok") for v in status.values()), status
    return build("cache", cache_dir=tmp_path, vintage="first", n_perm=0)


# ====================================================================== finding 1: vintage-coherent growth
def test_same_vintage_base_reads_the_level_current_when_t_was_first_published():
    hist = pd.DataFrame(
        [(AUG22, pd.Timestamp(a), pd.Timestamp(b.replace("9999-12-31", "2262-04-10")), v) for _, a, b, v in []]
        + [
            (AUG22, pd.Timestamp("2022-09-30"), pd.Timestamp("2023-09-28"), 123.721),
            (AUG22, pd.Timestamp("2023-09-29"), pd.Timestamp("2262-04-10"), 116.890),
        ],
        columns=["date", "realtime_start", "realtime_end", "value"],
    )
    base = same_vintage_base(hist, pd.Series([pd.Timestamp("2023-09-29")], index=[AUG23]))
    assert base[AUG23] == pytest.approx(116.890)  # the rebased level published the same day, not 123.721


def test_reviewer_counterexample_august_2023_target_and_september_feature(tmp_path, d, monkeypatch):
    b = _refreshed(tmp_path, d, monkeypatch, _pcepi_vintages())
    first = b.arena_inputs["PCEPI"]
    assert first[AUG22] == pytest.approx(123.721) and first[AUG23] == pytest.approx(120.953)
    stitched = (first[AUG23] / first[AUG22] - 1) * 100
    assert stitched == pytest.approx(-2.2373, abs=1e-4)  # what v0.2.3 computed
    # Target: origin 2022-09 forecasts the August 2023 observation 12 months ahead (L = 1).
    Y = target_series(b.arena_inputs, "PCEPI", 12, b.calendar)
    row = Y.loc[pd.Timestamp("2022-09-01")]
    assert row["obs"] == AUG23 and row["target"] == pytest.approx(3.4759, abs=1e-4)
    assert row["resolved"] == pd.Timestamp("2023-09-01")
    # Feature at the September 2023 origin: August 2023 PCE inflation as first published.
    F = build_features(b.arena_inputs, b.calendar)
    assert F.loc["2023-09-01", "pi_pce"] == pytest.approx(3.4759, abs=1e-4)
    # And the Arena itself scores the comparable number.
    r = run_arena(b.arena_inputs, "PCE inflation", 12, "auto", cal=b.calendar, vintage_used=b.vintage_used)
    pce = r.forecasts.query("model == 'naive'").set_index("origin")
    assert pce.loc["2022-09-01", "actual"] == pytest.approx(3.4759, abs=1e-4)
    assert r.timing.set_index("series").loc["PCEPI", "growth basis"] == "same vintage (ALFRED)"


def test_missing_same_vintage_level_is_unavailable_and_explained(tmp_path, d, monkeypatch):
    b = _refreshed(tmp_path, d, monkeypatch, _pcepi_vintages(drop_sept_2023_rebase=True))
    Y = target_series(b.arena_inputs, "PCEPI", 12, b.calendar)
    assert np.isnan(Y.loc[pd.Timestamp("2022-09-01"), "target"])  # not −2.24%: no comparable base
    F = build_features(b.arena_inputs, b.calendar)
    jul = (d["PCEPI"][pd.Timestamp("2023-07-01")] / d["PCEPI"][pd.Timestamp("2022-07-01")] - 1) * 100
    assert F.loc["2023-09-01", "pi_pce"] == pytest.approx(jul)  # newest *comparable* growth is July's
    r = run_arena(b.arena_inputs, "PCE inflation", 12, "auto", cal=b.calendar, vintage_used=b.vintage_used)
    assert any("First-release growth unavailable for 1 observation(s) of PCEPI" in n for n in r.notes)


def test_first_release_cache_without_bases_cannot_score_and_says_why(tmp_path, d, monkeypatch):
    monkeypatch.setattr(FredClient, "_get", fred_http_stub(d, _pcepi_vintages()))
    st = DataStore(tmp_path, mode="live")
    st._client = FredClient(key="k")
    st.refresh_all()
    frame = d["PCEPI"].dropna().to_frame("PCEPI")
    frame.index.name = "date"
    frame.to_parquet(tmp_path / "PCEPI__first.parquet")  # a v0.2.3-style values-only cache
    b = build("cache", cache_dir=tmp_path, vintage="first", n_perm=0, allow_revised_fallback=True)
    with pytest.raises(ArenaUnavailable, match="no same-vintage year-earlier levels"):
        run_arena(b.arena_inputs, "PCE inflation", 12, "auto", cal=b.calendar)


def test_observatory_and_exploration_use_one_coherent_vintage_in_first_mode(tmp_path, d, monkeypatch):
    b = _refreshed(tmp_path, d, monkeypatch, _pcepi_vintages())
    assert b.raw["PCEPI"][AUG22] == pytest.approx(116.890)  # latest revised, not first release
    pce = b.menu["PCE inflation (yoy %)"]
    assert pce[AUG23] == pytest.approx((121.0 / 116.890 - 1) * 100)
    assert "Observatory & Exploration: latest revised" in b.provenance


# ====================================================================== finding 2: month-end rate cutoff
@pytest.fixture(scope="module")
def raw(tmp_path_factory):
    # Portable scratch space (v0.2.5): a hard-coded /tmp failed on Windows.
    st = DataStore(tmp_path_factory.mktemp("augur-v024-demo"), mode="demo")
    return {k: st.load(k) for k in FRED_IDS}


@pytest.mark.parametrize("month", ["2024-01-01", "2025-11-01"])
def test_withheld_monthly_fed_funds_cannot_move_that_months_forecast(raw, month):
    m = pd.Timestamp(month)
    alt = dict(raw)
    alt["FEDFUNDS"] = raw["FEDFUNDS"].copy()
    alt["FEDFUNDS"][m] += 1.0  # published the first business day of the next month
    f0, f1 = build_features(raw)["real_ff"], build_features(alt)["real_ff"]
    pre = f0.index <= m
    pd.testing.assert_series_equal(f0[pre], f1[pre])
    assert f1[m + pd.DateOffset(months=1)] == pytest.approx(f0[m + pd.DateOffset(months=1)] + 1.0)
    # PCE target: synthetic CPI, like BLS, has no October 2025 observation, so CPI has no target there.
    fc = [
        run_arena(r, "PCE inflation", 12, "auto").forecasts.query("model == 'rates'").set_index("origin")["mean"]
        for r in (raw, alt)
    ]
    upto = fc[0].index[fc[0].index <= m]
    assert len(upto) > 100 and m in upto
    pd.testing.assert_series_equal(fc[0].loc[upto], fc[1].loc[upto])


@pytest.mark.parametrize("last_day", ["2024-01-31", "2025-11-28"])
def test_last_business_day_spread_is_not_known_at_that_month_end(raw, last_day):
    day = pd.Timestamp(last_day)
    m = day.to_period("M").to_timestamp()
    alt = dict(raw)
    alt["T10Y3M"] = raw["T10Y3M"].copy()
    alt["T10Y3M"][day] += 5.0
    assert build_features(raw).loc[m, "curve"] == build_features(alt).loc[m, "curve"]
    earlier = alt["T10Y3M"].copy()
    earlier[day - pd.offsets.BDay(1)] += 5.0  # the previous business day *is* published within the month
    assert build_features({**raw, "T10Y3M": earlier}).loc[m, "curve"] != build_features(raw).loc[m, "curve"]
    # The month-end day is never in any month's cutoff mean, so no recession forecast may move.
    p0 = recession_backtest(raw["T10Y3M"], raw["USREC"])["forecasts"]["p"]
    p1 = recession_backtest(alt["T10Y3M"], raw["USREC"])["forecasts"]["p"]
    pd.testing.assert_series_equal(p0, p1)


def test_monthly_market_averages_are_published_the_next_month():
    for sid in ("FEDFUNDS", "TB3MS", "GS10", "GS2"):
        assert catalog.get(sid).publication_lag == 1, sid
    org = ReleaseCalendar().release_origin_of("FEDFUNDS", pd.DatetimeIndex(["2024-01-01"])).iloc[0]
    assert org == pd.Timestamp("2024-02-01")  # ALFRED: January 2024 first appears February 1, 2024


def test_rule_only_inputs_are_never_labelled_real_time(raw):
    t = run_arena(raw, "CPI inflation", 12, "auto").timing.set_index("series")
    for sid in ("FEDFUNDS", "T10Y3M"):
        assert t.loc[sid, "release-date status"] == "assumed (rule-based)"
        assert t.loc[sid, "real-time inputs"].startswith("no:")


# ====================================================================== finding 3: Gate 4 evidence
NOW = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)


def _complete(**over):
    started = NOW - timedelta(hours=1)
    ev = {
        "started_utc": started.isoformat(),
        "transport": "fred-api",
        "checks": [{"check": n, "status": "PASS", "detail": ""} for n in required_checks()],
        "gate": "PASS",
        "release": release_identity(),
        "http": {
            "requests": 60,
            "hosts": ["api.stlouisfed.org"],
            "non_200": 0,
            "first_server_date": (started + timedelta(seconds=5)).isoformat(),
            "last_server_date": (started + timedelta(minutes=3)).isoformat(),
        },
    }
    ev.update(over)
    return ev


def test_complete_authenticated_evidence_passes():
    status, reasons = assess(_complete(), NOW)
    assert status == "PASS", reasons


def test_reviewer_contradictory_keyless_evidence_fails():
    ev = {
        "started_utc": (NOW - timedelta(hours=1)).isoformat(),
        "transport": "fredgraph-csv",
        "gate": "PASS",
        "checks": [{"check": "ALFRED first-release retrieval", "status": "NOT RUN"}],
    }
    status, reasons = assess(ev, NOW)
    assert status == "FAIL" and "contradictory" in reasons[0]


@pytest.mark.parametrize(
    "case, evidence, expected, says",
    [
        ("missing", None, "NOT RUN", "no live evidence"),
        ("malformed", {"gate": "PASS"}, "FAIL", "malformed"),
        ("keyless", "keyless", "NOT RUN", "not authenticated"),
        ("stale", "stale", "NOT RUN", "stale"),
        ("future-dated", "future", "FAIL", "future-dated"),
        ("wrong release", "release", "NOT RUN", "different release"),
        ("fixture only (no HTTP evidence)", "nohttp", "NOT RUN", "no HTTP evidence"),
        ("incomplete", "incomplete", "NOT RUN", "required check"),
        ("failed check", "failed", "FAIL", "failed check"),
        ("conflicting duplicates", "dup", "FAIL", "contradictory"),
    ],
)
def test_gate4_rejects_bad_evidence(case, evidence, expected, says):
    if isinstance(evidence, str):
        ev = _complete()
        if evidence == "keyless":
            ev["transport"] = "fredgraph-csv"
        elif evidence == "stale":
            ev["started_utc"] = (NOW - timedelta(days=31)).isoformat()
            ev["http"]["first_server_date"] = ev["http"]["last_server_date"] = ev["started_utc"]
        elif evidence == "future":
            ev["started_utc"] = (NOW + timedelta(days=2)).isoformat()
        elif evidence == "release":
            ev["release"] = {"augur_version": "0.2.3", "source_sha256": "0" * 64}
        elif evidence == "nohttp":
            ev["http"] = {"requests": 0, "hosts": [], "non_200": 0, "first_server_date": None, "last_server_date": None}
        elif evidence == "incomplete":
            ev["checks"] = ev["checks"][:-3]
        elif evidence == "failed":
            ev["checks"][0]["status"] = "FAIL"
            ev["gate"] = "FAIL"
        elif evidence == "dup":
            ev["checks"].append({"check": ev["checks"][0]["check"], "status": "FAIL"})
            ev["gate"] = "FAIL"
        evidence = ev
    status, reasons = assess(evidence, NOW)
    assert status == expected, (case, reasons)
    assert any(says in r for r in reasons), (case, reasons)


def test_gate4_script_rejects_the_reviewer_file(tmp_path):
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    from validate import gate_empirical

    f = tmp_path / "live_integration.json"
    f.write_text(
        json.dumps(
            {
                "started_utc": datetime.now(UTC).isoformat(),
                "transport": "fredgraph-csv",
                "gate": "PASS",
                "checks": [{"check": "ALFRED first-release retrieval", "status": "NOT RUN"}],
            }
        )
    )
    ok, ev = gate_empirical(f)
    assert ok is False and "contradictory" in ev["reasons"]
    assert gate_empirical(tmp_path / "absent.json")[0] is None


def test_fixture_run_of_verify_live_works_but_cannot_pass_gate4(tmp_path, d, monkeypatch):
    """The credentialed code path runs end to end on a fixture; without FRED's HTTP evidence it stays NOT RUN."""
    from augur.cli import main

    monkeypatch.setattr(fred_mod.time, "sleep", lambda *_: None)
    monkeypatch.setenv("FRED_API_KEY", "fixture-key")
    monkeypatch.setattr(FredClient, "_get", fred_http_stub(d, _pcepi_vintages()))
    out = tmp_path / "live"
    try:
        main(["verify-live", "--out", str(out)])
        code = 0
    except SystemExit as e:
        code = e.code
    ev = json.loads((out / "live_integration.json").read_text())
    assert code == 0 and ev["gate"] == "PASS"  # every check passed through the code path
    assert ev["release"] == release_identity()
    status, reasons = assess(ev)
    assert status == "NOT RUN" and any("no HTTP evidence" in r for r in reasons)
    assert ev["assessment"]["gate4"] == "NOT RUN"


def test_http_provenance_is_recorded_from_real_responses():
    class R:
        url = "https://api.stlouisfed.org/fred/series?series_id=GDP"
        status_code = 200
        headers = {"Date": "Mon, 14 Dec 2026 12:00:00 GMT"}

        def raise_for_status(self):
            pass

    c = FredClient(key="k")
    c.session.get = lambda *a, **k: R()
    c._get("https://api.stlouisfed.org/fred/series", {})
    assert c.http_log == [{"host": "api.stlouisfed.org", "status": 200, "date": "Mon, 14 Dec 2026 12:00:00 GMT"}]
