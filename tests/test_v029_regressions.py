"""Regression tests for the round-7 review findings on v0.2.8 (v0.2.9 remediation).

R7-01  An unavailable test became an adjusted p-value of zero. The Diebold–Mariano test needs 24 common origins;
       below that its raw p is NaN, and the Holm helper's running maximum ``max(0.0, nan)`` stayed 0, so the CLI
       printed nine adjusted zeros. In a mixed family each unavailable member inherited the last finite value.
       Unavailable now stays unavailable through the adjustment, and every view prints n/a with the reason.
R7-02  With a short external history no regime reached 24 origins, the regime table had only its count column,
       and the heatmap's ``np.vectorize`` on an empty array raised: the whole Arena callback returned HTTP 500.
R7-03  The release verifier chose text members by suffix and skipped ``.env.example`` and ``MANIFEST.sha256``.
       Members are now classified by content; unknown types fail; the manifest and allowlist are enforced.
R7-05  (found in this review) A regime that could not be identified at a date (missing input) was counted as
       "not in regime": the Arena's regime rows and the Response Lab's state-dependent projections used months
       of unknown state as "off". Unknown is now NaN and leaves both groups.
R7-04  IAAFT surrogates took the phase of Fourier coefficients that are zero in exact arithmetic (common for
       integer-valued data), so a 0/1 series and the same series times 100 could get different nulls and p-values.

Tests marked `fails_on_v028` use only interfaces v0.2.8 also has and fail on the unchanged v0.2.8 archive (under
the release pins). Tests marked `v029_interface` exercise behaviour added in v0.2.9. Unmarked tests are controls
that pass on both.
"""

import hashlib
import io
import sys
import zipfile
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from scipy import signal
from statsmodels.stats.multitest import multipletests

from augur.analytics import leadlag, nulls
from augur.arena import backtest, scoring
from augur.views_arena import regime_heatmap

ROOT = Path(__file__).resolve().parents[1]


# ===================================================================================== R7-01 unavailable tests
def _ref_holm(p):
    """Independent reference: statsmodels' Holm with an unavailable test entered as p = 1, then masked."""
    p = np.asarray(p, float)
    ok = np.isfinite(p)
    if not ok.any():
        return np.full(len(p), np.nan)
    return np.where(ok, multipletests(np.where(ok, p, 1.0), method="holm")[1], np.nan)


@pytest.mark.fails_on_v028
@pytest.mark.parametrize("m", [1, 2, 9])
def test_all_unavailable_family_stays_unavailable(m):
    assert np.isnan(leadlag.holm(np.full(m, np.nan))).all()


@pytest.mark.fails_on_v028
@pytest.mark.parametrize("seed", range(20))
def test_mixed_family_keeps_unavailable_members_unavailable(seed):
    rng = np.random.default_rng(seed)
    p = rng.uniform(0, 0.2, 9)
    p[rng.choice(9, rng.integers(1, 8), replace=False)] = np.nan
    adj = leadlag.holm(p)
    assert np.array_equal(np.isnan(adj), np.isnan(p))
    np.testing.assert_allclose(adj, _ref_holm(p), rtol=0, atol=1e-15, equal_nan=True)


@pytest.mark.parametrize("seed", range(30))
def test_finite_families_match_statsmodels_and_keep_holm_properties(seed):
    rng = np.random.default_rng(100 + seed)
    m = int(rng.integers(1, 15))
    p = [rng.uniform(0, 1, m), rng.uniform(0, 0.05, m), np.round(rng.uniform(0, 1, m), 2)][seed % 3]
    adj = leadlag.holm(p)
    np.testing.assert_allclose(adj, multipletests(p, method="holm")[1], rtol=0, atol=1e-15)
    assert (adj >= p - 1e-15).all() and (adj <= 1).all()
    o = np.argsort(p, kind="stable")
    assert (np.diff(adj[o]) >= -1e-15).all()  # step-down order preserved


def test_finite_members_of_a_mixed_family_are_unchanged_from_v028_policy():
    """v0.2.8 sorted NaN last, so its finite members were already adjusted as if the missing ones had p = 1."""
    p = np.array([0.001, np.nan, 0.02, np.nan, 0.04])
    adj = leadlag.holm(p)
    np.testing.assert_allclose(adj[[0, 2, 4]], [0.005, 0.08, 0.12], rtol=0, atol=1e-15)


@pytest.mark.v029_interface
def test_holm_rejects_values_that_are_not_probabilities():
    with pytest.raises(ValueError):
        leadlag.holm(np.array([0.2, 1.5]))


def test_dm_needs_24_origins():
    rng = np.random.default_rng(1)
    for T, avail in [(10, False), (23, False), (24, True), (40, True)]:
        r = scoring.diebold_mariano(rng.normal(size=T) ** 2, rng.normal(size=T) ** 2, 12)
        assert np.isfinite(r["p"]) == avail


def test_dm_identical_errors_are_unavailable():
    e = np.random.default_rng(2).normal(size=60) ** 2
    assert np.isnan(scoring.diebold_mariano(e, e.copy(), 12)["p"])


@pytest.mark.fails_on_v028
@pytest.mark.parametrize("scale", [1e-6, 1.0, 1e6])
def test_dm_constant_loss_differential_is_not_a_perfect_rejection(scale):
    """A constant non-zero differential has zero long-run variance: v0.2.8 returned p = 0 (infinite statistic)."""
    b = np.random.default_rng(3).normal(size=60) ** 2 * scale
    r = scoring.diebold_mariano(b + 0.5 * scale, b, 12)
    assert np.isnan(r["p"])


def _common(T, models=("naive", "a", "b", "c"), clone=None):
    rng = np.random.default_rng(T)
    origins = pd.date_range("2020-01-01", periods=T, freq="MS")
    rows = []
    base = rng.normal(size=T) ** 2
    for m in models:
        sq = base.copy() if m in ("naive", clone) else rng.normal(size=T) ** 2
        rows.append(
            pd.DataFrame(
                {
                    "origin": origins,
                    "model": m,
                    "sqerr": sq,
                    "crps": sq,
                    "logs": -sq,
                    "mean": 0.0,
                    "sd": 1.0,
                    "actual": 0.0,
                }
            )
        )
    return pd.concat(rows, ignore_index=True)


@pytest.mark.fails_on_v028
@pytest.mark.parametrize("T", [10, 22, 23])
def test_short_sample_scoreboard_has_no_adjusted_zeros(T):
    s = backtest._summary(_common(T), 12)
    comp = s[s["key"] != "naive"]
    assert comp["DM p vs naive"].isna().all()
    assert comp["DM p (Holm)"].isna().all()


@pytest.mark.parametrize("T", [24, 33, 45])
def test_scoreboard_at_and_above_the_minimum_matches_the_reference(T):
    s = backtest._summary(_common(T), 12)
    comp = s[s["key"] != "naive"]
    assert comp["DM p vs naive"].notna().all()
    np.testing.assert_allclose(comp["DM p (Holm)"], _ref_holm(comp["DM p vs naive"]), rtol=0, atol=1e-15)


@pytest.mark.fails_on_v028
def test_mixed_scoreboard_family():
    """One model's errors equal naive's (DM unavailable): it stays n/a; the others keep a conservative Holm."""
    s = backtest._summary(_common(40, clone="b"), 12)
    comp = s[s["key"] != "naive"].set_index("key")
    assert np.isnan(comp.loc["b", "DM p (Holm)"])
    np.testing.assert_allclose(
        comp["DM p (Holm)"], _ref_holm(comp["DM p vs naive"]), rtol=0, atol=1e-15, equal_nan=True
    )


@pytest.mark.v029_interface
def test_unavailability_is_explained():
    s = backtest._summary(_common(10), 12)
    reg = pd.DataFrame({"n months": [10, 0, 9]}, index=["A: yes", "A: no", "B: yes"])
    notes = " ".join(backtest._availability_notes(s, reg))
    assert "unavailable for all 3 models" in notes and "only 10 common forecast origins" in notes
    assert "Regime breakdown unavailable" in notes and "largest 10" in notes
    assert set(s.loc[s["key"] != "naive", "DM status"]) == {"only 10 common forecast origins; the test needs 24"}


@pytest.mark.fails_on_v028
def test_cli_prints_na_not_zero_for_unavailable_tests():
    from augur import cli

    s = backtest._summary(_common(10), 12)
    s["theory"], s["80% coverage"] = "t", 1.0
    r = SimpleNamespace(notes=["note"], summary=s, excluded=pd.DataFrame(), timing=pd.DataFrame())
    buf = io.StringIO()
    with redirect_stdout(buf):
        cli._arena_print(
            SimpleNamespace(target="CPI inflation", h=12, start="auto", out=None), SimpleNamespace(provenance="test"), r
        )
    rows = [ln for ln in buf.getvalue().splitlines() if ln.strip().startswith(("1 ", "2 ", "3 ", "4 "))]
    assert rows and all(ln.rstrip().endswith("n/a") for ln in rows)
    assert "NaN" not in buf.getvalue()


# ===================================================================================== R7-02 short histories
@pytest.mark.fails_on_v028
def test_regime_panel_with_no_scored_regime_explains_itself():
    reg = pd.DataFrame(
        {"n months": [10, 0, 9, 1, 0, 10]},
        index=[f"{a}: {b}" for a in ("High inflation", "Money", "Curve") for b in ("yes", "no")],
    )
    fig = regime_heatmap(reg)
    assert not fig.data
    text = fig.layout.annotations[0].text
    assert "unavailable" in text and "24" in text and "High inflation: yes: 10" in text


@pytest.mark.fails_on_v028
def test_regime_panel_with_columns_but_no_finite_ratio_explains_itself():
    reg = pd.DataFrame({"M2": [np.nan, np.nan], "n months": [5, 7]}, index=["A: yes", "A: no"])
    fig = regime_heatmap(reg)
    assert not fig.data and "unavailable" in fig.layout.annotations[0].text


@pytest.mark.v029_interface
def test_mixed_regime_rows_are_labelled_not_scored():
    reg = pd.DataFrame({"M2": [0.9, np.nan], "naive": [1.0, np.nan], "n months": [30, 5]}, index=["A: yes", "A: no"])
    fig = regime_heatmap(reg)
    assert fig.data[0].y[0] == "A: yes  (n=30)" and fig.data[0].y[1] == "A: no  (n=5; < 24, not scored)"
    assert fig.data[0].text[1] == ["", ""]


def _levels(start):
    months = pd.date_range(start, "2025-12-01", freq="MS")
    rng = np.random.default_rng(7013)
    return pd.Series(100 * np.exp(rng.normal(0.004, 0.006, len(months)).cumsum()), months)


@pytest.fixture(
    scope="module",
    params=[  # 10 and 23 common origins fail on v0.2.8; 24 (the minimum) is the control
        pytest.param("2013-01-01", marks=pytest.mark.fails_on_v028),
        pytest.param("2011-11-01", marks=pytest.mark.fails_on_v028),
        "2011-10-01",
    ],
)
def short_app(request, tmp_path_factory):
    from augur.app.app import create_app
    from augur.model import build

    tmp = tmp_path_factory.mktemp("augur-v029-short")
    _levels(request.param).to_csv(tmp / "DIVM4.csv", index_label="date", header=["value"])
    mp = pytest.MonkeyPatch()
    mp.setenv("AUGUR_EXTERNAL", str(tmp))
    b = build("demo", cache_dir=tmp / "cache", n_perm=0)
    mp.undo()
    return request.param, b, create_app(b)


def _post(app, panel, values):
    key = next(k for k in app.callback_map if panel in k)
    outs = [dict(zip(("id", "property"), s.rsplit(".", 1), strict=True)) for s in key.strip(".").split("...")]
    ins = [dict(d, value=v) for d, v in zip(app.callback_map[key]["inputs"], values, strict=True)]
    return app.server.test_client().post(
        "/_dash-update-component",
        json={"output": key, "outputs": outs, "inputs": ins, "state": [], "changedPropIds": []},
    )


def test_short_external_history_arena_callback_succeeds(short_app):
    """10, 23 and 24 common origins (the 23/24 boundary) through the real Dash callbacks, default settings."""
    start, b, app = short_app
    r = _post(app, "ar-score.children", ["CPI inflation", 12, "auto"])
    assert r.status_code == 200
    resp = r.get_json()["response"]
    rows = resp["ar-score"]["children"]["props"]["data"]
    res = backtest.run_arena(b.arena_inputs, "CPI inflation", 12, "auto", cal=b.calendar, vintage_used=b.vintage_used)
    n = len(res.h2h_origins)
    assert len(rows) == len(res.summary) and {row["n"] for row in rows} == {n}
    holm = [row["DM p (Holm)"] for row in rows if not row["model"].startswith("Naive")]
    if n < 24:
        assert holm and all(v == "n/a" for v in holm)
        assert "Regime breakdown unavailable" in str(resp["ar-notes"]["children"])
    else:
        assert all(isinstance(v, float) for v in holm)
    assert _post(app, "ar-fc.figure", ["CPI inflation", 12, "auto", "naive"]).status_code == 200


# ===================================================================================== R7-03 release verifier
sys.path.insert(0, str(ROOT / "scripts"))
MARK = "Quillfeather" + "ControlMarker"  # invented; assembled at run time so this file does not contain it


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    from build_dist import build

    a = build(ROOT, tmp_path_factory.mktemp("dist029"))
    with zipfile.ZipFile(a) as z:
        return {n: z.read(n) for n in z.namelist() if not n.endswith("/")}


def _rezip(tmp_path, members, manifest="auto"):
    top = next(iter(members)).split("/", 1)[0]
    p = tmp_path / "copy.zip"
    with zipfile.ZipFile(p, "w") as z:
        body = {k: v for k, v in members.items() if not k.endswith("/MANIFEST.sha256")}
        for k, v in body.items():
            z.writestr(k, v)
        if manifest == "auto":
            manifest = "".join(
                f"{hashlib.sha256(v).hexdigest()}  {k.split('/', 1)[1]}\n" for k, v in sorted(body.items())
            )
        if manifest is not None:
            z.writestr(f"{top}/MANIFEST.sha256", manifest)
    return p


def _member(built, suffix):
    return next(n for n in sorted(built) if n.endswith(suffix))


@pytest.mark.parametrize(
    "suffix",
    [  # v0.2.8 read text by suffix: the environment template and PNG bytes were skipped; the rest are controls
        pytest.param(".env.example", marks=pytest.mark.fails_on_v028),
        pytest.param(".png", marks=pytest.mark.fails_on_v028),
        "/.gitignore",
        ".yml",
        ".css",
        ".md",
        ".py",
        ".toml",
        ".csv",
    ],
)
def test_private_term_found_in_every_shipped_member_type(built, tmp_path, suffix):
    from verify_dist import verify

    n = _member(built, suffix)
    planted = {**built, n: built[n] + f"\n# {MARK}\n".encode()}
    problems = verify(_rezip(tmp_path, planted), ROOT, private_terms=[MARK.casefold()])
    assert any("private term #1 in " + n.split("/", 1)[1] == p for p in problems)


@pytest.mark.fails_on_v028
def test_private_term_in_manifest_is_read(built, tmp_path):
    from verify_dist import verify

    m = built[_member(built, "MANIFEST.sha256")] + f"{'0' * 64}  docs/{MARK}.md\n".encode()
    problems = verify(_rezip(tmp_path, built, manifest=m.decode()), ROOT, private_terms=[MARK.casefold()])
    assert "private term #1 in MANIFEST.sha256" in problems


@pytest.mark.fails_on_v028
def test_generic_scan_reads_env_template(built, tmp_path):
    from verify_dist import verify

    n = _member(built, ".env.example")
    planted = {**built, n: built[n] + ("\n# owner " + "someone" + "@" + "quillfeather-control.net\n").encode()}
    assert any(".env.example" in p for p in verify(_rezip(tmp_path, planted), ROOT))


@pytest.mark.fails_on_v028
@pytest.mark.parametrize(
    "case",
    [
        "utf16",
        "unknown_binary",
        "fullwidth",
        "manifest_missing",
        "manifest_empty",
        "manifest_malformed",
        "manifest_absent_member",
        "not_allowlisted",
        "policy_outside_patterns",
    ],
)
def test_verifier_has_no_silent_gaps(built, tmp_path, case):
    from verify_dist import verify

    top = next(iter(built)).split("/", 1)[0]
    good = built[f"{top}/MANIFEST.sha256"].decode()
    members, manifest, terms = dict(built), "auto", None
    if case == "utf16":
        members[f"{top}/docs/notes.md"] = "plain words\n".encode("utf-16")
    elif case == "unknown_binary":
        members[f"{top}/docs/blob.bin"] = b"\x00\x01\x02\x03"
    elif case == "fullwidth":
        members[f"{top}/README.md"] += ("\n" + "".join(chr(ord(c) + 0xFEE0) for c in MARK) + "\n").encode()
        terms = [MARK.casefold()]
    elif case == "manifest_missing":
        manifest = None
    elif case == "manifest_empty":
        manifest = ""
    elif case == "manifest_malformed":
        manifest = good + "not a checksum line\n"
    elif case == "manifest_absent_member":
        manifest = good + f"{'0' * 64}  docs/absent.md\n"
    elif case == "not_allowlisted":
        members[f"{top}/notes/extra.md"] = b"hello\n"
    elif case == "policy_outside_patterns":
        members[f"{top}/release/policy.toml"] += ("\n# contact someone" + "@" + "quillfeather-control.net\n").encode()
    assert verify(_rezip(tmp_path, members, manifest), ROOT, private_terms=terms)


def test_clean_rebuilt_copy_passes(built, tmp_path):
    from verify_dist import verify

    assert verify(_rezip(tmp_path, built), ROOT, private_terms=[MARK.casefold()]) == []


# ===================================================================================== R7-04 units and ties
KINDS = {
    "binary": lambda r, n: (r.normal(size=n) > 0).astype(float),
    "ternary": lambda r, n: r.integers(-1, 2, n).astype(float),
    "counts": lambda r, n: r.poisson(2.0, n).astype(float),
    "quarter_points": lambda r, n: np.round(r.normal(size=n) * 2) / 4,
}


def _iaaft_v028(x, B, rng, iters=30):
    """v0.2.8's algorithm, verbatim, as the reference for series with no undefined phase."""
    n = len(x)
    xs = np.sort(x)
    amp = np.abs(np.fft.rfft(x - x.mean()))
    S = np.stack([rng.permutation(x) for _ in range(B)])
    for _ in range(iters):
        f = np.fft.rfft(S - S.mean(axis=1, keepdims=True), axis=1)
        S = np.fft.irfft(amp[None, :] * np.exp(1j * np.angle(f)), n=n, axis=1)
        S = xs[np.argsort(np.argsort(S, axis=1), axis=1)]
    return S


@pytest.mark.fails_on_v028
def test_reviewer_style_binary_case_has_unit_free_surrogates():
    """The reviewer's search (seed 728024, 48 months, binary X): v0.2.8 changed 12 of 199 surrogates under ×100."""
    z, _ = np.random.default_rng(728024).normal(size=(2, 48))
    x = (z > 0).astype(float)
    a = nulls.iaaft_surrogates(x - x.mean(), 199, np.random.default_rng(0))
    b = nulls.iaaft_surrogates(100 * x - (100 * x).mean(), 199, np.random.default_rng(0))
    np.testing.assert_allclose(a, b / 100, rtol=0, atol=1e-9)


@pytest.mark.fails_on_v028
def test_reviewer_style_binary_case_has_unit_free_p_value():
    g = pd.date_range("2000-01-01", periods=48, freq="MS")
    z, y = np.random.default_rng(728024).normal(size=(2, 48))
    x = (z > 0).astype(float)
    yy = y + 1.06 * np.r_[np.zeros(6), x[:-6]]
    r = [leadlag.peak_significance(pd.Series(v, g), pd.Series(yy, g), 36, 0, n_perm=199, seed=0) for v in (x, 100 * x)]
    assert r[0]["lag"] == r[1]["lag"] and r[0]["p_familywise"] == r[1]["p_familywise"]


@pytest.mark.fails_on_v028
@pytest.mark.parametrize("kind", list(KINDS))
@pytest.mark.parametrize("scale", [0.01, 0.37, 100.0])
def test_discrete_surrogates_are_unit_free(kind, scale):
    bad = 0
    for s in range(6):
        x = KINDS[kind](np.random.default_rng(50 + s), 48)
        if np.ptp(x) == 0:
            continue
        a = nulls.iaaft_surrogates(x - x.mean(), 99, np.random.default_rng(s))
        xb = scale * x
        b = nulls.iaaft_surrogates(xb - xb.mean(), 99, np.random.default_rng(s))
        bad += int((np.abs(a - b / scale).max(axis=1) > 1e-8 * np.ptp(x)).sum())
    assert bad == 0


@pytest.mark.parametrize("n", [48, 120, 301])
@pytest.mark.parametrize("ar", [0.0, 0.7])
def test_continuous_surrogates_are_bit_identical_to_v028(n, ar):
    e = np.random.default_rng(n).normal(size=n)
    x = signal.lfilter([1], [1, -ar], e)
    x = x - x.mean()
    np.testing.assert_array_equal(
        nulls.iaaft_surrogates(x, 99, np.random.default_rng(4)), _iaaft_v028(x, 99, np.random.default_rng(4))
    )


@pytest.mark.parametrize("kind", list(KINDS))
def test_surrogates_keep_the_exact_marginal(kind):
    x = KINDS[kind](np.random.default_rng(9), 60)
    S = nulls.iaaft_surrogates(x, 50, np.random.default_rng(1))
    assert (np.sort(S, axis=1) == np.sort(x)).all()


def test_constant_series_still_unavailable():
    g = pd.date_range("2000-01-01", periods=60, freq="MS")
    r = nulls.peak_test(
        pd.Series(np.ones(60), g),
        pd.Series(np.random.default_rng(1).normal(size=60), g),
        12,
        method="pw_iaaft",
        n_null=99,
    )
    assert np.isnan(r["p_familywise"])


def test_planted_binary_lead_is_detected():
    g = pd.date_range("2000-01-01", periods=120, freq="MS")
    rng = np.random.default_rng(11)
    x = (rng.normal(size=120) > 0).astype(float)
    y = 1.5 * np.r_[np.zeros(6), x[:-6]] + rng.normal(size=120)
    r = leadlag.peak_significance(pd.Series(x, g), pd.Series(y, g), 24, 0, n_perm=199, seed=0)
    assert r["lag"] == 6 and r["p_familywise"] < 0.01


# ===================================================================================== R7-05 unknown regimes
def _features(n=200):
    idx = pd.date_range("1975-01-01", periods=n, freq="MS")
    rng = np.random.default_rng(5)
    F = pd.DataFrame({"pi": rng.normal(3, 2, n), "m2_g": rng.normal(6, 3, n), "curve": rng.normal(1, 1, n)}, idx)
    F.iloc[:84, F.columns.get_loc("curve")] = np.nan  # curve data begin seven years later
    F.iloc[:3, F.columns.get_loc("pi")] = np.nan
    return F


@pytest.mark.fails_on_v028
def test_unknown_regime_is_not_counted_as_off():
    fl = backtest.regime_flags(_features(), "pi")
    assert fl["Curve inverted"].iloc[:84].isna().all() and fl["Curve inverted"].iloc[84:].notna().all()
    assert fl["High inflation (>3%)"].iloc[:3].isna().all()
    assert fl["Money growth: top tercile (real-time)"].iloc[:119].isna().all()  # needs 120 months of history


@pytest.mark.fails_on_v028
def test_regime_table_leaves_unknown_months_out_of_both_rows():
    F = _features()
    fl = backtest.regime_flags(F, "pi")
    common = _common(len(F))
    common["origin"] = np.tile(F.index, 4)
    reg = backtest._regime_table(common, fl)
    yes, no = reg.loc["Curve inverted: yes", "n months"], reg.loc["Curve inverted: no", "n months"]
    assert yes + no == len(F) - 84


def test_known_regimes_are_unchanged():
    fl = backtest.regime_flags(_features(), "pi")
    F = _features()
    known = F["curve"].notna()
    assert (fl.loc[known, "Curve inverted"] == (F.loc[known, "curve"] < 0).astype(float)).all()


@pytest.mark.v029_interface
def test_p_value_display_never_claims_zero():
    assert scoring.format_p(np.nan) == "n/a" and scoring.format_p(None) == "n/a"
    assert scoring.format_p(0.0) == "<0.001" and scoring.format_p(0.0004) == "<0.001"
    assert scoring.format_p(0.0006) == 0.001 and scoring.format_p(0.25) == 0.25
