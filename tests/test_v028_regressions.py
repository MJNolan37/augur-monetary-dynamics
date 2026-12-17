"""Regression tests for the round-6 review findings on v0.2.7 (v0.2.8 remediation).

R6-01  Calendar alignment lost dates. Under pandas 3.0.5, aligning two regular monthly series whose dates are a
       strict subset/superset (shorter first) dropped the months after the shorter one ends. The lead-lag grid, the
       significance test's contiguous run and the Event Lab all lost months. Every datetime alignment now goes
       through augur.align, which computes the union with numpy.
R6-02  The rolling correlation used pandas' running-sum formula, which cancels catastrophically for series with a
       large level and small variation (values such as -63 or +68). It is now a two-pass Pearson per window.
R6-03  The rolling chart dropped missing windows before drawing, so the line bridged a 147-month gap. Lines now
       keep their calendar gaps (adjacent charts too: the money benchmark, sparklines, the Arena forecast chart).

Tests marked `fails_on_v027` use only interfaces v0.2.7 also has and fail on the unchanged v0.2.7 archive (under
the release pins, pandas 3.0.5 / NumPy 2.5.3). Tests marked `v028_interface` exercise helpers added in v0.2.8.
Unmarked tests are controls that pass on both.
"""

import base64
import math
import re
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import pytest

from augur.analytics import events, leadlag, nulls
from augur.app.app import create_app
from augur.model import build
from augur.views import rolling_fig
from augur.views_arena import forecast_fig

ROOT = Path(__file__).resolve().parents[1]
DIV, CPI = "Divisia M4 growth (yoy %)", "CPI inflation (yoy %)"


def _key(t):
    return t.year * 12 + t.month


def _ref_corr(a, b):
    """Two-pass Pearson with compensated sums (independent of augur)."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    a, b = a - a[0], b - b[0]
    a, b = a - math.fsum(a) / len(a), b - math.fsum(b) / len(b)
    return math.fsum(a * b) / math.sqrt(math.fsum(a * a) * math.fsum(b * b))


def _planted():
    """X Jan 2000–Dec 2019 inside Y Jan 1995–Dec 2020, Y[t] = X[t-12] where both exist (reviewer's pinned pair)."""
    rng = np.random.default_rng(27)
    i = pd.date_range("2000-01-01", periods=240, freq="MS")
    j = pd.date_range("1995-01-01", periods=312, freq="MS")
    x, y = pd.Series(rng.normal(size=240), i), pd.Series(rng.normal(size=312), j)
    for v in range(12, len(y) - 60):
        y.iloc[v + 60] = x.iloc[v - 12]
    return x, y


def _codex_levels(tag):
    """The reviewer's two synthetic Divisia level series (rolling6.py): same generator and seed. On Linux the CSV
    bytes equal the reviewer's probe output; the reviewer's Windows copy differs in the last bit of 25 of 456
    values (platform `exp`), which changes no result below."""
    months = pd.date_range("1980-01-01", "2025-12-01", freq="MS")
    rng = np.random.default_rng(612267)
    if tag == "gap":
        lv = pd.Series(100 * np.exp(rng.normal(0.003, 0.008, len(months)).cumsum()), months)
        return lv.loc[(months < "1995-01-01") | (months > "2002-12-01")]
    return pd.Series(100 * 1.05 ** (np.arange(len(months)) / 12) * np.exp(rng.normal(0, 1e-10, len(months))), months)


def _bundle(tmp_path_factory, tag):
    tmp = tmp_path_factory.mktemp(f"augur-v028-{tag}")
    _codex_levels(tag).to_csv(tmp / "DIVM4.csv", index_label="date", header=["value"])
    mp = pytest.MonkeyPatch()
    mp.setenv("AUGUR_EXTERNAL", str(tmp))
    b = build("demo", cache_dir=tmp / "cache", n_perm=0)
    mp.undo()
    return b


@pytest.fixture(scope="module")
def gap_bundle(tmp_path_factory):
    return _bundle(tmp_path_factory, "gap")


@pytest.fixture(scope="module")
def precise_bundle(tmp_path_factory):
    return _bundle(tmp_path_factory, "precise")


# ===================================================================================== R6-01 calendar
SHAPES = {
    "nested": (("2000-01-01", 240), ("1995-01-01", 312)),
    "nested, same start": (("1995-01-01", 240), ("1995-01-01", 312)),
    "nested, same end": (("2000-01-01", 252), ("1995-01-01", 312)),
    "partial overlap": (("2000-01-01", 240), ("2010-01-01", 240)),
    "disjoint": (("2000-01-01", 60), ("2010-01-01", 60)),
    "equal": (("2000-01-01", 120), ("2000-01-01", 120)),
}


def _check_grid(shape, units, order):
    (sa, na), (sb, nb) = SHAPES[shape]
    a = pd.Series(1.0, pd.date_range(sa, periods=na, freq="MS", unit=units[0]))
    b = pd.Series(2.0, pd.date_range(sb, periods=nb, freq="MS", unit=units[1]))
    if order == "long first":
        a, b = b, a
    g = leadlag._grid(a, b)
    lo, hi = min(a.index.min(), b.index.min()), max(a.index.max(), b.index.max())
    assert g.index[0] == lo and g.index[-1] == hi and len(g) == _key(hi) - _key(lo) + 1
    assert int(g["x"].notna().sum()) == len(a) and int(g["y"].notna().sum()) == len(b)


@pytest.mark.fails_on_v027
@pytest.mark.parametrize("units", [("ns", "ns"), ("us", "us")])
def test_grid_keeps_months_after_a_shorter_first_series_ends(units):
    """The failing case under pandas 3.0.5: nested, shorter first, same datetime resolution."""
    _check_grid("nested", units, "short first")


GRID_CONTROLS = [
    (shape, units, order)
    for shape in SHAPES
    for units in [("ns", "ns"), ("us", "us"), ("us", "ns"), ("ns", "us")]
    for order in ["short first", "long first"]
    if not (shape == "nested" and units[0] == units[1] and order == "short first")  # the failing case, above
]


@pytest.mark.parametrize("shape, units, order", GRID_CONTROLS)
def test_grid_keeps_the_whole_calendar_for_every_shape(shape, units, order):
    """Controls: every other shape, resolution and order (pandas itself is correct for most of these)."""
    _check_grid(shape, units, order)


@pytest.mark.fails_on_v027
def test_every_lag_matches_a_month_key_reference():
    """Counts and correlations at every lag from -36 to +36 against a direct year-month lookup."""
    x, y = _planted()
    a, b = {_key(t): v for t, v in x.items()}, {_key(t): v for t, v in y.items()}
    ccf = leadlag.cross_correlation(x, y, 36)
    for lag in range(-36, 37):
        pairs = [(a[m - lag], b[m]) for m in b if m - lag in a]
        assert lag in ccf.index, lag
        assert ccf.loc[lag, "n"] == len(pairs), lag
        assert ccf.loc[lag, "corr"] == pytest.approx(_ref_corr(*np.array(pairs).T), abs=1e-12), lag
    assert ccf.loc[12, "n"] == 240 - 12 + 12  # X's last 12 lagged values pair with Y in 2020, after X ends


@pytest.mark.fails_on_v027
def test_reviewer_csv_recovers_lead_15(gap_bundle):
    x, y = gap_bundle.menu[DIV]["1960":], gap_bundle.menu[CPI]["1960":]
    lag, r = leadlag.peak_lag(leadlag.cross_correlation(x, y, 36))
    assert lag == 15 and r == pytest.approx(0.222364, abs=1e-6)
    assert leadlag._grid(x, y).index[-1] == pd.Timestamp("2026-09-01")  # CPI after X ends (Sep 2026) is kept
    assert int(leadlag.rolling_link_strength(x, y, 17, 120).count()) == 306


def test_contemporaneous_sites_lose_no_jointly_observed_month():
    """Control. The alignment audit found v0.2.7 also losing dates in the test's contiguous run, the Event Lab and
    an Event Lab count, but only dates after the shorter series ends, where it has no value; each site drops
    those rows next, so no result changed. Only the lead-lag grid, which shifts X into them, was affected."""
    x, y = _planted()
    xa, ya, idx = nulls.contiguous_pair(x, y.shift(-12))  # aligned contemporaneously: overlap 2000-01..2019-12
    assert len(xa) == 240 and idx[0] == pd.Timestamp("2000-01-01")
    short = pd.Series(np.arange(240.0), pd.date_range("2000-01-01", periods=240, freq="MS"))
    long = pd.Series(np.arange(312.0), pd.date_range("1995-01-01", periods=312, freq="MS"))
    tab = events.conditional_outcomes(short, long, realtime=False, min_history=0)
    assert int(tab["n"].sum()) == 240


@pytest.mark.fails_on_v027
def test_no_direct_datetime_alignment_left_in_source():
    """Ratchet: column-wise concat and index unions go through augur.align only (it bypasses pandas' unions)."""
    offenders = []
    for p in (ROOT / "src" / "augur").rglob("*.py"):
        if p.name == "align.py":
            continue
        text = p.read_text()
        for m in re.finditer(r"pd\.concat\((?:[^()]|\([^()]*\))*\)", text):
            if re.search(r"axis\s*=\s*(1|\"columns\")", m.group(0)):
                offenders.append(f"{p.name}: {m.group(0)[:60]}")
        offenders += [f"{p.name}: .union(" for _ in re.finditer(r"(?<!align)\.union\(", text)]
    assert offenders == []


# ===================================================================================== R6-02 rolling numerics
@pytest.mark.fails_on_v027
def test_rolling_self_correlation_is_one(precise_bundle):
    """Reviewer case: near-steady 5% growth with genuine 1e-10 variation, against itself at lag 0."""
    x = precise_bundle.menu[DIV]["1960":]
    r = leadlag.rolling_link_strength(x, x, 0, 120).dropna()
    assert len(r) == 461 and np.allclose(r, 1.0, atol=1e-9)


@pytest.mark.fails_on_v027
@pytest.mark.parametrize("scale", [1e-5, 1e-7, 1e-8, 1e-9])
@pytest.mark.parametrize("sign", [1, -1])
def test_rolling_matches_centred_reference_at_small_scales(scale, sign):
    _check_rolling(scale, sign)


@pytest.mark.parametrize("sign", [1, -1])
def test_rolling_matches_centred_reference_at_ordinary_scale(sign):
    """Control: at scale 1 pandas was already accurate; the two-pass result must agree."""
    _check_rolling(1.0, sign)


def _check_rolling(scale, sign):
    ix = pd.date_range("1980-01-01", periods=300, freq="MS")
    x = pd.Series(np.random.default_rng(27).normal(size=300), ix)
    y = sign * 0.65 * x.shift(12) + pd.Series(np.random.default_rng(28).normal(size=300), ix)
    u, v = 5 + x * scale, 3 + y * scale
    r = leadlag.rolling_link_strength(u, v, 12, 120)
    z = u.shift(12)
    for t in range(91, 300):
        w = z.iloc[max(t - 119, 0) : t + 1].dropna()
        assert r.iloc[t] == pytest.approx(_ref_corr(w.to_numpy(), v.loc[w.index].to_numpy()), abs=1e-9)
    assert (np.sign(r.dropna()) == sign).all()  # the negatively related control is recovered as negative


def test_rolling_is_bounded_and_unchanged_at_ordinary_scale():
    ix = pd.date_range("1960-01-01", periods=600, freq="MS")
    x = pd.Series(np.random.default_rng(3).normal(size=600), ix)
    y = 0.4 * x.shift(6) + pd.Series(np.random.default_rng(4).normal(size=600), ix)
    r = leadlag.rolling_link_strength(x, y, 6, 120)
    ref = x.shift(6).rolling(120, min_periods=80).corr(y)  # pandas is accurate at this scale
    assert (r.abs().dropna() <= 1.0).all() and np.allclose(r, ref, atol=1e-12, equal_nan=True)


def test_rolling_window_rules_are_unchanged():
    """At least 80 jointly observed months per 120-month window; missing months are not counted."""
    ix = pd.date_range("1990-01-01", periods=300, freq="MS")
    x = pd.Series(np.random.default_rng(5).normal(size=300), ix)
    y = pd.Series(np.random.default_rng(6).normal(size=300), ix)
    y.iloc[100:141] = np.nan  # 41 missing months
    r = leadlag.rolling_link_strength(x, y, 0, 120)
    for t in range(300):
        lo = max(0, t - 119)
        n = int((x.iloc[lo : t + 1].notna() & y.iloc[lo : t + 1].notna()).sum())
        assert np.isfinite(r.iloc[t]) == (n >= 80), t
    assert leadlag.rolling_link_strength(pd.Series(0.1, ix), y, 0, 120).isna().all()  # constants stay unavailable


# ===================================================================================== R6-03 chart continuity
def _values(v):
    """Trace values as floats, including Plotly's typed-array JSON form {"dtype", "bdata"}."""
    if isinstance(v, dict) and "bdata" in v:
        return np.frombuffer(base64.b64decode(v["bdata"]), dtype=v["dtype"]).astype(float)
    return np.array([np.nan if e is None else e for e in v], float)


def _bridges(trace, months=1):
    """Pairs of adjacent finite points further apart than `months` (a straight line through missing data)."""
    t = pd.DatetimeIndex(trace.x)
    y = _values(trace.y)
    k = t.year.to_numpy() * 12 + t.month.to_numpy()
    return [(t[j], t[j + 1]) for j in range(len(t) - 1) if np.isfinite(y[j : j + 2]).all() and k[j + 1] - k[j] > months]


@pytest.mark.fails_on_v027
@pytest.mark.parametrize("gap", [1, 147])
def test_rolling_chart_breaks_across_missing_windows(gap):
    ix = pd.date_range("1990-01-01", periods=400, freq="MS")
    roll = pd.Series(np.linspace(-0.5, 0.5, 400), ix, name="Rolling 120-month corr at lag 15")
    roll.iloc[200 : 200 + gap] = np.nan
    fig = rolling_fig(roll, None)
    line = next(tr for tr in fig.data if "lines" in tr.mode)
    assert _bridges(line) == []
    assert int(np.isfinite(_values(line.y)).sum()) == 400 - gap


@pytest.mark.fails_on_v027
def test_isolated_rolling_value_keeps_its_date():
    ix = pd.date_range("1990-01-01", periods=60, freq="MS")
    roll = pd.Series(np.nan, ix, name="Rolling 120-month corr at lag 0")
    roll.iloc[[10, 11, 30]] = [0.2, 0.3, 0.4]  # 30 has no observed neighbour
    fig = rolling_fig(roll, None)
    marks = [tr for tr in fig.data if tr.mode == "markers"]
    assert len(marks) == 1 and list(pd.DatetimeIndex(marks[0].x)) == [ix[30]] and list(marks[0].y) == [0.4]


@pytest.mark.fails_on_v027
def test_rolling_chart_from_the_reviewer_csv_breaks(gap_bundle):
    b = gap_bundle
    x, y = b.menu[DIV]["1960":], b.menu[CPI]["1960":]
    fig = rolling_fig(leadlag.rolling_link_strength(x, y, 15, 120), None)
    assert _bridges(next(tr for tr in fig.data if "lines" in tr.mode)) == []


@pytest.mark.fails_on_v027
def test_arena_forecast_chart_breaks_at_a_missing_month():
    obs = pd.date_range("2024-01-01", periods=24, freq="MS").delete(10)  # one month never published
    fc = pd.DataFrame(
        {
            "model": "m",
            "obs": obs,
            "origin": obs - pd.DateOffset(months=12),
            "resolved": obs + pd.DateOffset(months=1),
            "mean": np.linspace(2, 3, 23),
            "sd": 0.5,
            "actual": np.linspace(2.1, 3.1, 23),
        }
    )
    fig = forecast_fig(fc, "m", "Model", None, 12)
    lines = [tr for tr in fig.data if tr.mode == "lines" and tr.fill != "toself"]
    assert lines and all(_bridges(tr) == [] for tr in lines)
    assert len([tr for tr in fig.data if tr.fill == "toself"]) == 2  # one band polygon per uninterrupted run


@pytest.mark.fails_on_v027
def test_every_served_line_keeps_its_gaps(gap_bundle):
    """The whole app on the reviewer's gappy CSV: no line trace joins two points across a missing period."""
    app = create_app(gap_bundle)
    c = app.server.test_client()
    bad, checked = [], 0
    for key in [k for k in app.callback_map if "ll-ccf.figure" in k]:
        cb = app.callback_map[key]
        outs = [dict(zip(("id", "property"), s.rsplit(".", 1), strict=True)) for s in key.strip(".").split("...")]
        for xn, yn in [(DIV, CPI), ("M2 growth (yoy %)", DIV)]:
            ins = [dict(d, value=v) for d, v in zip(cb["inputs"], [xn, yn, 36, "1960"], strict=True)]
            body = {"output": key, "outputs": outs, "inputs": ins, "state": [], "changedPropIds": []}
            resp = c.post("/_dash-update-component", json=body).get_json()["response"]
            for comp in resp.values():
                fig = comp.get("figure")
                if not isinstance(fig, dict):
                    continue
                for tr in go.Figure(fig).data:
                    if "lines" not in str(getattr(tr, "mode", "")) or tr.x is None or len(tr.x) < 2:
                        continue
                    try:
                        pd.DatetimeIndex(tr.x)
                    except (TypeError, ValueError):  # not a dated trace (e.g. the lag axis of the scan)
                        continue
                    checked += 1
                    bad += _bridges(tr)
    assert checked >= 2 and bad == []


# ===================================================================================== helpers added in v0.2.8
@pytest.mark.v028_interface
def test_align_outer_is_exact_for_every_shape_unit_and_order():
    from augur import align

    for (sa, na), (sb, nb) in SHAPES.values():
        for ua, ub in [("ns", "ns"), ("us", "us"), ("us", "ns"), ("s", "ms")]:
            for freq in ("MS", "QS", "D"):
                a = pd.Series(np.arange(na, dtype=float), pd.date_range(sa, periods=na, freq=freq, unit=ua))
                b = pd.Series(-np.arange(nb, dtype=float), pd.date_range(sb, periods=nb, freq=freq, unit=ub))
                for p, q in ((a, b), (b, a)):
                    df = align.outer({"p": p, "q": q})
                    assert list(df.index) == sorted(set(p.index) | set(q.index))
                    assert df["p"].dropna().to_dict() == p.to_dict() and df["q"].dropna().to_dict() == q.to_dict()


@pytest.mark.v028_interface
def test_align_outer_mirrors_concat_columns():
    from augur import align

    ix = pd.date_range("2000-01-01", periods=5, freq="MS")
    a, b = pd.Series(1.0, ix, name="a"), pd.Series(2.0, ix[2:])
    frame = pd.DataFrame({"c": 3.0, "d": 4.0}, index=ix[:3])
    df = align.outer([a, b, frame])
    assert list(df.columns) == ["a", 1, "c", "d"] and df.shape == (5, 4)
    assert df.index.freq is None and align.union().empty


@pytest.mark.v028_interface
def test_with_breaks_monthly_weekly_daily():
    from augur.views import with_breaks

    m = pd.Series(1.0, pd.date_range("2020-01-01", periods=12, freq="MS")).drop(pd.Timestamp("2020-05-01"))
    assert with_breaks(m).isna().sum() == 1 and len(with_breaks(m)) == 12
    q = pd.Series(1.0, pd.date_range("2020-01-01", periods=8, freq="QS")).iloc[[0, 1, 5, 6, 7]]
    assert len(with_breaks(q)) == 8
    w = pd.Series(1.0, pd.date_range("2020-01-03", periods=10, freq="7D")).iloc[[0, 1, 2, 7, 8, 9]]
    assert len(with_breaks(w)) == 10
    d = pd.Series(1.0, pd.bdate_range("2020-01-01", periods=30))  # trading days: unchanged
    assert with_breaks(d).equals(d)


def test_reviewer_probe_inputs_have_the_documented_shape():
    gap, precise = _codex_levels("gap"), _codex_levels("precise")
    assert len(gap) == 456 and gap.index.max() == pd.Timestamp("2025-12-01") and len(precise) == 552
    assert not gap.loc["1995":"2002"].size and gap.loc[:"1994"].size == 180


# ===================================================================================== found in remediation
@pytest.mark.fails_on_v027
@pytest.mark.parametrize("base, scale", [(1.0, 100.0), (100.0, 0.01), (100.0, 1e-6)])
def test_significance_test_does_not_depend_on_units(base, scale):
    """Found in remediation: v0.2.7's AR order (AIC over unequal samples) depended on the data's units, so the
    prewhitened statistic and p-value did too (x100 drove the order to its maximum and flipped 5% decisions).
    Correlation is invariant to units and level; so must the test be. Checked in both directions."""
    _check_units(base, scale, 0.0)


def test_significance_test_does_not_depend_on_level():
    """Control: a pure level offset was already harmless in v0.2.7 (the AR fit centres the data)."""
    _check_units(1.0, 1.0, 1000.0)


def _check_units(base, scale, offset):
    from scipy import signal

    rng = np.random.default_rng(11)
    e = rng.normal(size=(2, 400))
    x = signal.lfilter([1], [1, -0.9], e[0])[100:] * base
    y = (signal.lfilter([1], [1, -0.9], e[1])[100:] + 0.5 * np.r_[np.zeros(6), x[:-6] / base]) * base
    a = nulls.peak_test(x, y, 30, 0, n_null=199, method="pw_iaaft", seed=3)
    b = nulls.peak_test(x * scale + offset, y * scale + offset, 30, 0, n_null=199, method="pw_iaaft", seed=3)
    assert len(nulls.fit_ar(x)[0]) == len(nulls.fit_ar(x * scale + offset)[0])
    assert b["lag"] == a["lag"] and b["p_familywise"] == a["p_familywise"]
    assert b["stat"] == pytest.approx(a["stat"], abs=1e-9)


def test_title_says_when_the_tests_best_lead_differs():
    """The scan title's 'differs' sentence, independent of demo data (its demo-based check changed with R6-04)."""
    from augur.views import lag_test_lines

    fw = dict(p_familywise=0.04, max_lag_requested=36, max_lag_tested=24, lag=6, n=100, method="pw_iaaft")
    assert any("differs from the displayed peak" in s for s in lag_test_lines((17, 0.5), fw))
    assert not any("differs" in s for s in lag_test_lines((6, 0.5), fw))
    outside = lag_test_lines((30, 0.5), fw)
    assert any("outside the tested range" in s for s in outside) and not any("differs" in s for s in outside)
