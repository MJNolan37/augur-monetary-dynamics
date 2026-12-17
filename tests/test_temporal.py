"""Gate 2 — temporal integrity.

These tests pin behaviour to *external facts* (agency release dates, NBER announcements) or to
properties that do not depend on Augur's own lag table. v0.2.0's no-peek test defined
'unpublished' with the same lag table the code used, so it could never detect a wrong lag.
"""

import re
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from augur import transforms as T
from augur.arena.backtest import run_arena
from augur.arena.models import build_features, target_series
from augur.data import synthetic
from augur.data.fred import DataStore
from augur.release_calendar import KNOWN_RELEASES, ReleaseCalendar, recession_label_known
from augur.temporal import calendar_lag, pct_change_months, regularize

SRC = Path(__file__).resolve().parents[1] / "src" / "augur"


@pytest.fixture(scope="module")
def raw(tmp_path_factory):
    st = DataStore(tmp_path_factory.mktemp("c"), mode="demo")
    from augur import catalog

    return {k: st.load(k) for k in catalog.CATALOG if catalog.get(k).source == "fred"}


# ------------------------------------------------------------------ missing observations (Codex P0-1b)
def test_regression_missing_cpi_month_does_not_distort_yoy():
    """v0.2.0: October 2025 CPI is absent → Nov-2025 'yoy' silently became a 13-month change."""
    full = synthetic.generate()["PCEPI"].rename("CPIAUCSL")  # a complete monthly price index
    gappy = regularize(full.drop(pd.Timestamp("2025-10-01")), "M")
    truth = pct_change_months(full, 12)
    got = T.yoy(gappy)
    assert np.isnan(got["2025-10-01"])  # the gap is visible…
    assert np.isnan(got["2026-10-01"])  # …and so is its echo twelve months later
    assert got["2025-11-01"] == pytest.approx(truth["2025-11-01"])  # neighbours are exact
    keep = got.index.difference(pd.DatetimeIndex(["2025-10-01", "2026-10-01"]))
    pd.testing.assert_series_equal(got[keep].dropna(), truth[keep].dropna(), check_names=False)


def test_demo_data_mirrors_real_october_2025_gaps(raw):
    assert np.isnan(raw["CPIAUCSL"]["2025-10-01"]) and np.isnan(raw["UNRATE"]["2025-10-01"])
    assert pd.infer_freq(raw["CPIAUCSL"].index) == "MS"  # gap kept as an explicit row


def test_calendar_lag_is_date_based():
    s = pd.Series([1.0, 2.0, 4.0], index=pd.to_datetime(["2020-01-01", "2020-02-01", "2021-01-01"]))
    assert calendar_lag(s, 12)["2021-01-01"] == 1.0  # not the positional neighbour (2.0)


def test_no_positional_period_arithmetic_in_source():
    """Ratchet: period arithmetic must go through temporal.py. New uses fail here until reviewed."""
    allowed = {  # file: count of reviewed `.shift(` uses on series guaranteed to be on a complete grid
        "analytics/leadlag.py": 5,
        "analytics/recession.py": 3,
        "causal/localproj.py": 7,  # all after reindexing to a complete monthly grid
        "arena/backtest.py": 1,
        "model.py": 1,  # on leadlag._grid output
        "app/app.py": 1,  # weekly S&P change on a complete 7-day grid
    }
    for path in SRC.rglob("*.py"):
        rel = path.relative_to(SRC).as_posix()
        text = path.read_text()
        assert ".pct_change(" not in text, f"{rel}: use temporal.pct_change_months"
        n = len(re.findall(r"\.shift\(", text))
        assert n <= allowed.get(rel, 0), f"{rel}: {n} positional .shift( calls (allowed {allowed.get(rel, 0)})"


def test_gap_invariance_of_research_menu():
    """Deleting one CPI observation may only change CPI-derived values inside its 12-month echo."""
    from augur.model import Bundle, research_menu

    d = synthetic.generate()
    d2 = dict(d)
    d2["CPIAUCSL"] = d["CPIAUCSL"].drop(pd.Timestamp("2015-06-01"))
    menus = []
    for src in (d, d2):
        raw = {k: regularize(v, "M") if pd.infer_freq(v.index[:24]) == "MS" else v for k, v in src.items()}
        b = Bundle(raw=raw, demo=True, errors={}, manifest={})
        menus.append(research_menu(b))
    affected = pd.date_range("2015-06-01", "2016-06-01", freq="MS")
    for label in menus[0]:
        a, b2 = menus[0][label], menus[1][label]
        outside = a.index.difference(affected).intersection(b2.index)
        pd.testing.assert_series_equal(a[outside], b2[outside], check_names=False, obj=label)


# ------------------------------------------------------------------ release dates (Codex P0-1a)
def test_regression_gdp_q3_2025_not_known_before_dec_23_2025(raw):
    """BEA cancelled the Q3-2025 advance estimate; Q3 was first published 2025-12-23 (BEA 25-48)."""
    cal = ReleaseCalendar()
    k = cal.known(raw["GDPC1"], "GDPC1")
    used = k.attrs["obs_date"]
    for origin in ("2025-10-01", "2025-11-01"):
        assert used[origin] < pd.Timestamp("2025-07-01"), origin
    assert used["2025-12-01"] == pd.Timestamp("2025-07-01")
    assert used["2026-01-01"] == pd.Timestamp("2025-07-01")  # Q4-2025 advance moved to 2026-02-20
    assert used["2026-02-01"] == pd.Timestamp("2025-10-01")


def test_regression_arena_features_respect_gdp_release(raw):
    """The money-growth benchmark uses real GDP; at Oct/Nov 2025 origins it must not see Q3-2025."""
    F = build_features(raw)
    F2 = build_features({**raw, "GDPC1": raw["GDPC1"].where(raw["GDPC1"].index < "2025-07-01", raw["GDPC1"] * 3)})
    for origin in ("2025-10-01", "2025-11-01"):
        assert F.loc[origin, "excess"] == pytest.approx(F2.loc[origin, "excess"]), origin
    assert F.loc["2025-12-01", "excess"] != pytest.approx(F2.loc["2025-12-01", "excess"])


def test_documented_exceptions_are_later_than_rule(raw):
    """Every encoded exception must be a delay relative to the rule (otherwise it isn't needed)."""
    rule = ReleaseCalendar()
    for sid, table in KNOWN_RELEASES.items():
        for obs, (rel, src) in table.items():
            assert src, f"{sid} {obs}: exception without a source"
            lag_origin = pd.Timestamp(obs) + pd.DateOffset(months=__import__("augur").catalog.get(sid).publication_lag)
            assert pd.Timestamp(rel).to_period("M").to_timestamp() >= lag_origin, (sid, obs)
    assert rule.mode == "rules"


def test_pce_shutdown_delays(raw):
    k = ReleaseCalendar().known(raw["PCEPILFE"], "PCEPILFE")
    used = k.attrs["obs_date"]
    assert used["2025-11-01"] == pd.Timestamp("2025-08-01")  # Sep-2025 PCE released 2025-12-05
    assert used["2025-12-01"] == pd.Timestamp("2025-09-01")
    assert used["2026-01-01"] == pd.Timestamp("2025-11-01")  # Oct+Nov released 2026-01-22


def test_alfred_release_dates_override_rules(raw):
    rt = pd.Series(pd.to_datetime(["2001-02-20"]), index=pd.to_datetime(["2001-01-01"]))
    cal = ReleaseCalendar(first_release_dates={"CPIAUCSL": rt})
    org = cal.origins("CPIAUCSL", pd.DatetimeIndex(["2001-01-01"]))
    assert org.iloc[0] == pd.Timestamp("2001-02-01")


def test_conservative_mode_adds_a_month():
    obs = pd.DatetimeIndex(["2010-01-01"])
    assert ReleaseCalendar("conservative").origins("M2SL", obs).iloc[0] == ReleaseCalendar().origins("M2SL", obs).iloc[
        0
    ] + pd.DateOffset(months=1)


def test_target_resolution_uses_release_calendar(raw):
    """Training rows whose outcome (e.g. Q4/Oct-2025 PCE) wasn't yet released must be unusable."""
    Y = target_series(raw, "PCEPILFE", 12)
    # target obs Oct-2025 belongs to origin (Oct-2025 + L - h) = 2024-11-01; it resolved 2026-01-22
    assert Y.loc["2024-11-01", "obs"] == pd.Timestamp("2025-10-01")
    assert Y.loc["2024-11-01", "resolved"] == pd.Timestamp("2026-01-01")


# ------------------------------------------------------------------ NBER dating
@pytest.mark.parametrize(
    "month,origin,known",
    [
        ("2008-03-01", "2008-11-01", False),  # peak (Dec 2007) announced 2008-12-01
        ("2008-03-01", "2009-03-01", True),
        ("2009-09-01", "2010-08-01", False),  # trough (Jun 2009) announced 2010-09-20
        ("2009-09-01", "2010-10-01", True),
        ("2007-06-01", "2008-07-01", True),  # expansion month governed by the 2001 trough
        ("2020-03-01", "2020-05-01", False),  # 12-month floor
    ],
)
def test_nber_label_knowability(month, origin, known):
    assert recession_label_known(pd.Timestamp(month), pd.Timestamp(origin)) is known


# ------------------------------------------------------------------ independent no-peek property
def _perturb_unreleased(raw, cutoff, cal):
    out = {}
    for sid, s in raw.items():
        s = s.copy()
        if T.infer_ppy(s.dropna()) > 12:
            hidden = s.index >= cutoff + pd.DateOffset(months=1)
        else:
            org = cal.origins(sid, s.index)
            hidden = (org > cutoff).to_numpy()
        s[hidden] = s[hidden] * 1.5 + 7
        out[sid] = s
    return out


@pytest.mark.parametrize("cutoff", ["2005-06-01", "2025-11-01"])
def test_arena_forecasts_do_not_peek_under_release_calendar(raw, cutoff):
    t0 = pd.Timestamp(cutoff)
    cal = ReleaseCalendar()
    a = run_arena(raw, "CPI inflation", 12, "1995-01-01", cal=cal).forecasts
    b = run_arena(_perturb_unreleased(raw, t0, cal), "CPI inflation", 12, "1995-01-01", cal=cal).forecasts
    ka = a[(a["origin"] <= t0) & (a["model"] != "ensemble")].set_index(["origin", "model"])["mean"]
    kb = b[(b["origin"] <= t0) & (b["model"] != "ensemble")].set_index(["origin", "model"])["mean"]
    common = ka.index.intersection(kb.index)
    assert len(common) > 300
    assert np.allclose(ka.loc[common], kb.loc[common])
