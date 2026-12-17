"""Regression tests for the round-8 review findings on v0.2.9 (v0.2.10 remediation).

R8-01  A yield curve with no inversion of 3+ months made the app fail to start: the episode table had no columns,
       the probit was stored before the table failed, and the Credit tab indexed the missing table.
R8-02  A state with no supporting months got a response of exactly zero with a zero-width band (the pseudo-inverse's
       answer for an all-zero column). States now need STATE_MIN complete months and an identified interaction.
R8-03  With T10Y3M absent, "Curve inverted" silently returned the pooled, state-free estimate.
R8-04  Exactly tied peak statistics (integer-valued inputs) were counted or not depending on rounding, so p moved
       by one draw with the units. Float-level ties now count as ties under the inclusive rule.
R8-05  A private-terms file with a UTF-8 byte-order mark lost its first term.
R8-06  Of two archive entries with the same name only one was checked, depending on order.

`fails_on_v029` tests fail on the unchanged v0.2.9 archive; `v0210_interface` tests use behaviour new in v0.2.10;
unmarked tests are controls that pass on both.
"""

import hashlib
import json
import sys
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import statsmodels.api as sm

from augur.analytics import leadlag, nulls, recession
from augur.arena import backtest
from augur.causal import localproj

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
MONTHS = pd.date_range("1990-01-01", periods=300, freq="MS")


# ===================================================================================== R8-01 no inversion episode
@pytest.mark.fails_on_v029
def test_no_episode_table_keeps_its_columns():
    spread = pd.Series(np.abs(np.random.default_rng(1).normal(1, 1, 300)) + 0.25, MONTHS)
    eps = recession.inversion_episodes(spread)
    assert eps.empty and list(eps.columns) == ["start", "end", "months", "min spread"]
    usrec = pd.Series(0.0, MONTHS)
    out = recession.months_to_next_recession(eps, usrec)
    assert out.empty and "months to recession" in out


def test_two_month_dip_is_not_an_episode_and_three_is():
    v = pd.Series(1.0, MONTHS)
    v.iloc[100:102] = -0.5
    assert len(recession.inversion_episodes(v)) == 0
    v.iloc[102] = -0.5
    assert len(recession.inversion_episodes(v)) == 1


@pytest.fixture(scope="module")
def cache_builds(tmp_path_factory):
    """Real offline caches from the release's synthetic generator (seed 7), one per curve variant."""
    from augur import catalog
    from augur.data.synthetic import generate
    from augur.model import build

    raw = generate(seed=7, end="2026-10-01")
    out = {}
    for variant in ("never_inverted", "two_months", "three_months", "curve_absent"):
        p = tmp_path_factory.mktemp(f"cache-{variant}")
        for k, v in raw.items():
            if k not in catalog.CATALOG:
                continue
            if k == "T10Y3M":
                if variant == "curve_absent":
                    continue
                v = v.abs() + 0.25
                m = {"never_inverted": 0, "two_months": 2, "three_months": 3}[variant]
                v.loc[
                    (v.index >= "2003-01-01") & (v.index < pd.Timestamp("2003-01-01") + pd.DateOffset(months=m))
                ] *= -1
            v.rename(k).to_frame().to_parquet(p / f"{k}.parquet")
        mp = pytest.MonkeyPatch()
        mp.setenv("AUGUR_EXTERNAL", str(p))
        out[variant] = build("cache", cache_dir=p, n_perm=0)
        mp.undo()
    return out


def _text(node):
    if isinstance(node, str):
        return node
    if isinstance(node, dict):
        return _text(node.get("props", {}).get("children"))
    if isinstance(node, list):
        return " ".join(_text(n) for n in node)
    return ""


@pytest.mark.parametrize(
    "variant",
    [
        pytest.param("never_inverted", marks=pytest.mark.fails_on_v029),
        pytest.param("two_months", marks=pytest.mark.fails_on_v029),
        "three_months",
    ],
)
def test_app_starts_whatever_the_episode_count(cache_builds, variant):
    from augur.app.app import create_app

    b = cache_builds[variant]
    assert "probit" in b.stats
    c = create_app(b).server.test_client()
    assert c.get("/").status_code == 200
    layout = json.dumps(c.get("/_dash-layout").get_json())
    assert "Inversion episodes" in layout
    if variant != "three_months":
        assert "None in this sample" in layout


@pytest.mark.fails_on_v029
def test_app_starts_with_probit_but_no_episode_table(cache_builds):
    from augur.app.app import create_app

    b = cache_builds["three_months"]
    saved = b.stats.pop("inversions")
    try:
        assert create_app(b).server.test_client().get("/").status_code == 200
    finally:
        b.stats["inversions"] = saved


# ===================================================================================== R8-02 unsupported states
def _lp_data(seed=3):
    r = np.random.default_rng(seed)
    y = pd.Series(np.cumsum(r.normal(size=300)) * 0.1, MONTHS)
    sh = pd.Series(r.normal(size=300), MONTHS)
    return y, sh


def _state(on_index):
    s = pd.Series(0.0, MONTHS)
    s.iloc[on_index] = 1.0
    return s


@pytest.mark.fails_on_v029
def test_empty_state_is_not_estimable_not_zero():
    y, sh = _lp_data()
    res = localproj.local_projection(y, sh, 12, state=_state([]), identification="raw")
    assert res.irf["shock_on"].isna().all() and res.irf["shock_on_lo"].isna().all()
    assert res.irf["shock_off"].notna().all()
    assert (res.irf["n_on"] == 0).all()


@pytest.mark.fails_on_v029
def test_small_state_is_not_estimable():
    y, sh = _lp_data()
    res = localproj.local_projection(y, sh, 12, state=_state(slice(100, 110)), identification="raw")
    assert res.irf["shock_on"].isna().all()


@pytest.mark.fails_on_v029
def test_support_lost_at_later_horizons():
    """A state whose months sit at the end of the sample loses complete months as h grows."""
    y, sh = _lp_data()
    res = localproj.local_projection(y, sh, 24, state=_state(slice(266, 300)), identification="raw")
    on = res.irf["n_on"]
    assert res.irf.loc[on >= localproj.STATE_MIN, "shock_on"].notna().all()
    assert (on < localproj.STATE_MIN).any() and res.irf.loc[on < localproj.STATE_MIN, "shock_on"].isna().all()


@pytest.mark.fails_on_v029
def test_shock_without_variation_inside_the_state_is_not_estimable():
    y, sh = _lp_data()
    s = _state(slice(60, 160))
    sh = sh.where(s == 0, 0.0)  # the shock never moves while the state is on
    res = localproj.local_projection(y, sh, 6, state=s, identification="raw")
    assert res.irf["shock_on"].isna().all() and res.irf["shock_off"].notna().all()


@pytest.mark.fails_on_v029
def test_no_estimable_state_raises_unavailable():
    """65 complete months (enough for the pooled rule), but neither state is estimable: 'on' has 50 months in which
    the shock never moves, 'off' has 15."""
    y, sh = _lp_data()
    s = pd.Series(np.nan, MONTHS)
    s.iloc[100:150], s.iloc[150:165] = 1.0, 0.0
    sh = sh.where(s != 1, 0.0)
    with pytest.raises(ValueError, match="neither state"):
        localproj.local_projection(y, sh, 0, state=s, identification="raw", control_lags=1)


def test_supported_states_match_an_independent_ols():
    """Both states well supported: coefficients equal a separately built OLS of the same design."""
    y, sh = _lp_data()
    s = _state(slice(40, 200))
    res = localproj.local_projection(y, sh, 3, state=s, identification="raw", control_lags=2)
    h = 3
    d = pd.DataFrame(
        {
            "dep": y.shift(-h) - y.shift(1),
            "dy_l1": y.diff().shift(1),
            "dy_l2": y.diff().shift(2),
            "y_level_l1": y.shift(1),
            "sh_l1": sh.shift(1),
            "sh_l2": sh.shift(2),
            "shock_on": sh * s,
            "shock_off": sh * (1 - s),
            "state": s,
        }
    ).dropna()
    m = sm.OLS(d["dep"], sm.add_constant(d.drop(columns="dep"))).fit(cov_type="HC1")
    assert res.irf.loc[h, "shock_on"] == pytest.approx(m.params["shock_on"], abs=1e-12)
    assert res.irf.loc[h, "shock_off_hi"] - res.irf.loc[h, "shock_off"] == pytest.approx(
        1.6448536 * m.bse["shock_off"], rel=1e-6
    )


@pytest.mark.v0210_interface
def test_chart_draws_only_estimable_states():
    from augur.views_arena import irf_fig

    y, sh = _lp_data()
    res = localproj.local_projection(y, sh, 12, state=_state([]), identification="raw")
    fig = irf_fig(res.irf, "y", "x", res.identification, "Curve inverted", res.unavailable)
    assert [t.name for t in fig.data if t.name] == ["Curve inverted: no"]
    assert "Not estimable" in fig.layout.annotations[0].text and "0 complete months" in fig.layout.annotations[0].text


def _levels(start, end):
    months = pd.date_range(start, end, freq="MS")
    return pd.Series(100 * np.exp(np.random.default_rng(8002).normal(0.004, 0.006, len(months)).cumsum()), months)


@pytest.fixture(scope="module")
def single_state_app(tmp_path_factory):
    from augur.app.app import create_app
    from augur.model import build

    tmp = tmp_path_factory.mktemp("augur-v0210-single-state")
    _levels("2012-01-01", "2020-12-01").to_csv(tmp / "DIVM4.csv", index_label="date", header=["value"])
    mp = pytest.MonkeyPatch()
    mp.setenv("AUGUR_EXTERNAL", str(tmp))
    b = build("demo", cache_dir=tmp / "cache", n_perm=0)
    mp.undo()
    return create_app(b)


def _lp_call(app, x, y, kind, state):
    key = next(k for k in app.callback_map if "lp-fig.figure" in k)
    outs = [dict(zip(("id", "property"), s.rsplit(".", 1), strict=True)) for s in key.strip(".").split("...")]
    ins = [dict(d, value=v) for d, v in zip(app.callback_map[key]["inputs"], [x, y, kind, state], strict=True)]
    r = app.server.test_client().post(
        "/_dash-update-component",
        json={"output": key, "outputs": outs, "inputs": ins, "state": [], "changedPropIds": []},
    )
    assert r.status_code == 200
    return r.get_json()["response"]


@pytest.mark.fails_on_v029
def test_response_lab_does_not_draw_an_unsupported_state(single_state_app):
    resp = _lp_call(single_state_app, "Divisia M4 growth (yoy %)", "CPI inflation (yoy %)", "raw", "Curve inverted")
    names = [t.get("name") for t in resp["lp-fig"]["figure"]["data"] if t.get("name")]
    assert "Curve inverted: yes" not in names and "Curve inverted: no" in names
    assert "not estimable" in _text(resp["lp-note"]["children"])


# ===================================================================================== R8-03 missing state input
@pytest.mark.fails_on_v029
def test_regime_without_its_input_is_unknown_not_absent():
    F = pd.DataFrame(
        {"pi": np.linspace(1, 5, 200), "m2_g": np.linspace(2, 8, 200)},
        index=pd.date_range("1990-01-01", periods=200, freq="MS"),
    )
    fl = backtest.regime_flags(F, "pi")
    assert "Curve inverted" in fl and fl["Curve inverted"].isna().all()


@pytest.mark.fails_on_v029
def test_missing_curve_is_reported_not_pooled(cache_builds):
    from augur.app.app import create_app

    app = create_app(cache_builds["curve_absent"])
    pooled = _lp_call(app, "M2 growth (yoy %)", "CPI inflation (yoy %)", "recursive", "none")
    curve = _lp_call(app, "M2 growth (yoy %)", "CPI inflation (yoy %)", "recursive", "Curve inverted")
    assert curve != pooled
    assert "cannot be identified" in _text(curve["lp-note"]["children"]) and not curve["lp-fig"]["figure"].get("data")


def test_pooled_selection_still_works_without_the_curve(cache_builds):
    from augur.app.app import create_app

    resp = _lp_call(
        create_app(cache_builds["curve_absent"]), "M2 growth (yoy %)", "CPI inflation (yoy %)", "recursive", "none"
    )
    assert "n at h=0" in _text(resp["lp-note"]["children"])


# ===================================================================================== R8-04 exact ties
PAIRS = {  # the reviewer's two 48-month binary pairs (x, y), as bit strings
    "binary_pair": (
        "011111001000110010001000011100111111000100100111",
        "110000011110011010110110011000010010011011010000",
    ),
    "tie_flip": (
        "000000111000011111010001111010010001110110011101",
        "111000001010111110011111011001010000111000010110",
    ),
}


def _bits(s):
    return pd.Series([float(c) for c in s], pd.date_range("2000-01-01", periods=len(s), freq="MS"))


@pytest.mark.fails_on_v029
@pytest.mark.parametrize("name", list(PAIRS))
def test_reviewer_tied_pairs_give_the_exact_inclusive_p_at_both_scales(name):
    x, y = (_bits(s) for s in PAIRS[name])
    r1 = leadlag.peak_significance(x, y, 36, 0, n_perm=199)
    r2 = leadlag.peak_significance(100 * x, y, 36, 0, n_perm=199)
    assert r1["lag"] == r2["lag"] == 6
    assert r1["p_familywise"] == r2["p_familywise"] == pytest.approx(0.05)  # (1 + 8 + 1) / 200


@pytest.mark.fails_on_v029
def test_binary_pairs_are_unit_free():
    changed = 0
    for i in range(40):
        r = np.random.default_rng([830, i])
        x, y = (_bits("".join(str(int(v)) for v in r.random(48) < 0.5)) for _ in range(2))
        if x.nunique() < 2 or y.nunique() < 2:
            continue
        a = leadlag.peak_significance(x, y, 36, 0, n_perm=199)["p_familywise"]
        b = leadlag.peak_significance(100 * x, y, 36, 0, n_perm=199)["p_familywise"]
        changed += (a == a) and a != b
    assert changed == 0


@pytest.mark.v0210_interface
def test_tie_tolerance_separates_ties_from_distinct_values():
    obs = 0.4272727272727273
    assert nulls.exceedances(np.array([obs - 2.2e-16, obs, obs + 1e-12]), obs) == 3  # rounding-level ties count
    assert nulls.exceedances(np.array([obs - 1e-7, obs - 9.9e-8, obs - 1e-6]), obs) == 0  # distinct, smaller
    assert nulls.exceedances(np.array([obs + 1e-7]), obs) == 1


def test_continuous_inputs_keep_their_p_values():
    """With continuous data no null value sits within 1e-9 of the observed peak: p is the strict-rule value."""
    for i in range(10):
        r = np.random.default_rng([84, i])
        x = pd.Series(r.normal(size=120), MONTHS[:120])
        y = pd.Series(0.3 * np.r_[np.zeros(3), x.to_numpy()[:-3]] + r.normal(size=120), MONTHS[:120])
        p = leadlag.peak_significance(x, y, 24, 0, n_perm=199)["p_familywise"]
        assert p * 200 == pytest.approx(round(p * 200))  # a multiple of 1/200, unchanged in kind


# ===================================================================================== R8-05 terms-file encodings
MARK = "Example" + "OrangeFinch" + "827"  # invented; assembled at run time so this file does not contain it


def _archive_with_marker(tmp_path):
    from build_dist import build

    a = build(ROOT, tmp_path / "dist")
    out = tmp_path / "planted.zip"
    with zipfile.ZipFile(a) as z:
        items = {n: z.read(n) for n in z.namelist() if not n.endswith("/")}
    top = next(iter(items)).split("/", 1)[0]
    items[f"{top}/README.md"] += f"\n{MARK}\n".encode()
    body = {k: v for k, v in items.items() if not k.endswith("MANIFEST.sha256")}
    with zipfile.ZipFile(out, "w") as z:
        for k, v in body.items():
            z.writestr(k, v)
        z.writestr(
            f"{top}/MANIFEST.sha256",
            "".join(f"{hashlib.sha256(v).hexdigest()}  {k.split('/', 1)[1]}\n" for k, v in sorted(body.items())),
        )
    return out


@pytest.fixture(scope="module")
def planted(tmp_path_factory):
    return _archive_with_marker(tmp_path_factory.mktemp("planted"))


@pytest.mark.parametrize(
    "encoding,prefix",
    [
        pytest.param("utf-8", "", id="utf8"),
        pytest.param("utf-8-sig", "", marks=pytest.mark.fails_on_v029, id="utf8_bom"),
        pytest.param(
            "utf-8-sig", "# maintainer list\r\n\r\n", marks=pytest.mark.fails_on_v029, id="utf8_bom_comment_crlf"
        ),
        pytest.param("utf-16", "", marks=pytest.mark.fails_on_v029, id="utf16"),
    ],
)
def test_terms_file_encodings(planted, tmp_path, encoding, prefix):
    from verify_dist import load_private_terms, verify

    f = tmp_path / "terms.txt"
    f.write_bytes((prefix + MARK + "\r\n").encode(encoding))
    terms = load_private_terms(f)
    assert len(terms) == 1
    assert "private term #1 in README.md" in verify(planted, ROOT, terms)


def test_undecodable_terms_file_is_an_error(tmp_path):
    from verify_dist import load_private_terms

    f = tmp_path / "terms.txt"
    f.write_bytes(b"\x80\x81 not text\n")
    with pytest.raises(ValueError):
        load_private_terms(f)


@pytest.mark.v0210_interface
def test_cli_exit_code_for_an_unreadable_terms_file(planted, tmp_path):
    import subprocess

    f = tmp_path / "terms.txt"
    f.write_bytes(b"\x80\x81\n")
    r = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "verify_dist.py"), str(planted), "--private-terms", str(f)],
        capture_output=True,
        text=True,
    )
    assert r.returncode == 2 and "cannot read the private-terms file" in r.stdout


# ===================================================================================== R8-06 duplicate / ambiguous names
def _rezip(tmp_path, entries, manifest=True):
    """Write the entries; with manifest=True, replace the manifest with one listing every entry (by name), so that
    only the rule under test can reject the archive."""
    out = tmp_path / "dup.zip"
    top = entries[0][0].split("/", 1)[0]
    body = [(k, v) for k, v in entries if not k.endswith("/MANIFEST.sha256")]
    with zipfile.ZipFile(out, "w") as z:
        for k, v in body if manifest else entries:
            z.writestr(k, v)
        if manifest:
            listed = {k.split("/", 1)[1]: hashlib.sha256(v).hexdigest() for k, v in body}
            z.writestr(f"{top}/MANIFEST.sha256", "".join(f"{h}  {k}\n" for k, h in sorted(listed.items())))
    return out


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    from build_dist import build

    a = build(ROOT, tmp_path_factory.mktemp("dist0210"))
    with zipfile.ZipFile(a) as z:
        return [(n, z.read(n)) for n in z.namelist() if not n.endswith("/")]


def _with_draft(built, order):
    readme = next(e for e in built if e[0].endswith("/README.md"))
    draft = (readme[0], b"an earlier draft\n")
    return [draft, *built] if order == "draft_first" else [*built, draft]


@pytest.mark.filterwarnings("ignore:Duplicate name:UserWarning")
@pytest.mark.parametrize("order", [pytest.param("draft_first", marks=pytest.mark.fails_on_v029), "draft_last"])
def test_duplicate_member_rejected_in_either_order(built, tmp_path, order):
    """The reviewer's control: the archive keeps the verified README's manifest line; v0.2.9 passed it when the
    draft came first and rejected it when the draft came last."""
    from verify_dist import verify

    assert verify(_rezip(tmp_path, _with_draft(built, order), manifest=False), ROOT)


@pytest.mark.fails_on_v029
@pytest.mark.filterwarnings("ignore:Duplicate name:UserWarning")
@pytest.mark.parametrize("order", ["draft_first", "draft_last"])
def test_duplicate_member_is_named(built, tmp_path, order):
    from verify_dist import verify

    assert any("duplicate member name" in p for p in verify(_rezip(tmp_path, _with_draft(built, order)), ROOT))


@pytest.mark.fails_on_v029
@pytest.mark.parametrize(
    "extra,why",
    [
        pytest.param("README.MD", "collide", id="case_collision"),  # the same file as README.md on Windows/macOS
        pytest.param("docs/../../outside.md", "unsafe", id="parent_segment"),
        pytest.param("docs\\notes.md", "unsafe", id="backslash"),
        pytest.param("docs/CON.md", "not portable", id="windows_device"),
        pytest.param("docs/trailing.md.", "not portable", id="trailing_dot"),
    ],
)
def test_ambiguous_or_unsafe_names_rejected(built, tmp_path, extra, why):
    from verify_dist import verify

    top = built[0][0].split("/", 1)[0]
    problems = verify(_rezip(tmp_path, [*built, (f"{top}/{extra}", b"x\n")]), ROOT)
    assert any(why in p for p in problems), problems


def test_clean_archive_still_passes(built, tmp_path):
    from verify_dist import verify

    assert verify(_rezip(tmp_path, built), ROOT) == []


# ===================================================================================== R8-07 missing Arena target
@pytest.mark.fails_on_v029
def test_missing_target_series_is_explained_not_a_key_error(tmp_path):
    from augur.arena.backtest import ArenaUnavailable, run_arena
    from augur.data.synthetic import generate

    raw = {k: v for k, v in generate(seed=7, end="2026-10-01").items() if k != "CPIAUCSL"}
    with pytest.raises(ArenaUnavailable, match="CPIAUCSL is not loaded"):
        run_arena(raw, "CPI inflation", 12, "auto")


@pytest.mark.fails_on_v029
def test_target_too_short_to_train_is_explained():
    from augur.arena.backtest import ArenaUnavailable, run_arena
    from augur.data.synthetic import generate

    raw = generate(seed=7, end="2026-10-01")
    raw["CPIAUCSL"] = raw["CPIAUCSL"].iloc[-30:]
    with pytest.raises(ArenaUnavailable, match="months of resolved target history"):
        run_arena(raw, "CPI inflation", 12, "auto")


@pytest.mark.fails_on_v029
def test_response_lab_explains_an_unknown_series(cache_builds):
    from augur.app.app import create_app

    resp = _lp_call(create_app(cache_builds["three_months"]), "Not a series", "CPI inflation (yoy %)", "raw", "none")
    assert "is not loaded" in _text(resp["lp-note"]["children"])


@pytest.mark.v0210_interface
def test_tied_lags_report_the_earliest():
    v = np.array([0.1, 0.4272727272727271, 0.2, 0.4272727272727274, 0.4272727])
    assert nulls.best_lag(v) == 1  # 1 and 3 tie at rounding level; 4 is genuinely smaller (by 7e-8)
    assert nulls.best_lag(np.array([0.1, 0.3, 0.3 + 1e-7])) == 2  # a distinct larger value still wins
    s = pd.Series([np.nan, 0.5, 0.5 + 2e-16, 0.2], index=[0, 1, 2, 3])
    assert leadlag.peak_index(s) == 1
