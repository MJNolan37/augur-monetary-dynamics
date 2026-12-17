"""Run Augur's six validation gates and write a gate report.

    python scripts/validate.py                 # all gates; writes validation/results/gate-report.{md,json}

A passing unit-test suite is evidence for Gate 1 only. Each gate has its own evidence and its own
pass criteria (docs/validation/README.md, ADR 0012). Gate 4 is never inferred from mocks: without
live evidence it is NOT RUN, and NOT RUN blocks any empirical claim or public launch.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "validation" / "results"
STATIONARY = ["iid", "ar0.5", "ar0.9", "ar0.97", "yoy", "t3_ar0.9"]
DEFAULT_METHOD = "pw_iaaft"
MAX_SIZE = 0.07  # pre-registered: point estimate per cell (≈ 3 MC s.e. above 5% at R = 1000)
MIN_POWER = 0.90  # pre-registered: true corr ≈ 0.40, n ≥ 300
APP_MIN_POWER = 0.85  # set in v0.2.3 (after v0.2.2's results were seen): planted lag-12 signal, n = 300


def run(cmd: list[str]) -> tuple[bool, str]:
    p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    tail = (p.stdout + p.stderr).strip().splitlines()[-3:]
    return p.returncode == 0, " | ".join(tail)


def pytest(*files) -> tuple[bool, str]:
    return run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *files])


def gate_software():
    # v0.2.3: the whole suite, including the downstream entry points (Dash over HTTP after a vintage
    # refresh, the authenticated verifier from its CLI entry, model builds). v0.2.2 ran test_core only,
    # which is how two broken entry points passed this gate.
    ok1, d1 = pytest("tests")
    ok2, d2 = run(["ruff", "check", "src", "tests", "scripts", "validation"])
    ok3, d3 = run(["ruff", "format", "--check", "src", "tests", "scripts", "validation"])
    return ok1 and ok2 and ok3, {"full test suite (incl. entry-point tests)": d1, "lint": d2, "format": d3}


def gate_temporal():
    ok, d = pytest(
        "tests/test_temporal.py",
        "tests/test_v022_regressions.py",
        "tests/test_v023_regressions.py",
        "tests/test_v024_regressions.py",
        "tests/test_v025_regressions.py",
        "tests/test_v026_regressions.py",
        "tests/test_v027_regressions.py",
        "tests/test_v028_regressions.py",
        "tests/test_v029_regressions.py",
        "tests/test_v0210_regressions.py",
    )
    return ok, {"temporal tests (external-fact pins, gap invariance, no-peek, ratchet) + v0.2.2–v0.2.10 regressions": d}


def gate_statistical():
    ok, d = pytest("tests/test_statistical.py", "tests/test_arena_comparability.py", "tests/test_integrity.py")
    ev = {"fast statistical tests": d}
    sys.path.insert(0, str(ROOT / "validation" / "statistical"))
    sys.path.insert(0, str(ROOT / "src"))
    import inspect

    from provenance import check, environment_note

    from augur.analytics.leadlag import peak_significance
    from augur.model import build

    runtime = {
        "method": inspect.signature(peak_significance).parameters["method"].default,
        "draws": inspect.signature(peak_significance).parameters["n_perm"].default,
        "link_screen_draws": inspect.signature(build).parameters["n_perm"].default,
    }
    stale = []
    for study in ("mc_lag_screen", "mc_application_path", "mc_inference_checks"):
        mf = RES / f"{study}_meta.json"
        meta = json.loads(mf.read_text()) if mf.exists() else {}
        stale += check(meta, study, ROOT)
        ev[f"{study} provenance"] = (
            "current source" if not check(meta, study, ROOT) else "; ".join(check(meta, study, ROOT))
        ) + f"; {environment_note(meta)}"
    prov_ok = not stale
    am = RES / "mc_application_path_meta.json"
    am = json.loads(am.read_text()) if am.exists() else {}
    config_ok = am.get("null_draws") == runtime["link_screen_draws"] and am.get("method") == runtime["method"]
    ev["runtime configuration"] = (
        f"app uses {runtime['method']} with {runtime['link_screen_draws']} draws (Link Screen); "
        f"application-path study ran {am.get('method')} with {am.get('null_draws')} draws"
        + ("" if config_ok else " — MISMATCH")
        + "; method-selection study uses 199 draws for every method by design"
    )
    csv = RES / "mc_lag_screen.csv"
    if not csv.exists():
        return False, ev | {"monte carlo": "missing: run validation/statistical/mc_lag_screen.py"}
    mc = pd.read_csv(csv)
    m = mc[(mc["method"] == DEFAULT_METHOD) & mc["dgp"].isin(STATIONARY)]
    size = m[m["kind"] == "size"]
    power = m[(m["kind"] == "power") & (m["beta"] > 0.4) & (m["n"] >= 300)]
    worst = size.loc[size["rate"].idxmax()]
    weakest = power.loc[power["rate"].idxmin()]
    size_ok = bool((size["rate"] <= MAX_SIZE).all()) and len(size) == len(STATIONARY) * 3
    power_ok = bool((power["rate"] >= MIN_POWER).all())
    ev["mc size (default method, stationary DGPs)"] = (
        f"max {worst['rate']:.3f} at {worst['dgp']} n={worst['n']} (criterion ≤ {MAX_SIZE}); {len(size)} cells"
    )
    ev["mc power (corr≈0.4, n≥300)"] = f"min {weakest['rate']:.2f} at {weakest['dgp']} n={weakest['n']} (≥ {MIN_POWER})"
    brk = mc[(mc["method"] == DEFAULT_METHOD) & (mc["dgp"] == "break") & (mc["kind"] == "size")]
    if len(brk):
        ev["known limitation (level shifts, not gated)"] = f"size {brk['rate'].min():.3f}–{brk['rate'].max():.3f}"
    app = RES / "mc_application_path.csv"
    app_ok = True
    if app.exists():
        ap = pd.read_csv(app)
        alt = ap[ap["calendar"] == "alternate"]
        app_ok = bool((alt["available"] == 0).all()) and len(alt) > 0  # deterministic property
        rest = ap[ap["calendar"] != "alternate"]
        app_size_ok = bool((rest[rest["kind"] == "size"]["rate"] <= MAX_SIZE).all())
        app_power_ok = bool((rest[rest["kind"] == "power"]["rate"] >= APP_MIN_POWER).all())
        ev["app path criteria"] = (
            f"size ≤ {MAX_SIZE} in every complete/one-gap cell: {'met' if app_size_ok else 'NOT met'}; "
            f"power ≥ {APP_MIN_POWER}: {'met' if app_power_ok else 'NOT met'}"
        )
        app_ok = app_ok and app_size_ok and app_power_ok
        for _, r in ap[ap["calendar"] != "alternate"].iterrows():
            ev[f"app path · {r['dgp']} · {r['calendar']} · {r['kind']}"] = (
                f"{r['rate']:.3f} [{r['ci_low']:.3f}, {r['ci_high']:.3f}], median n {r['median_n']:.0f}"
            )
        ev["app path · alternate months (no consecutive months)"] = (
            "unavailable in every replicate" if app_ok else "FAIL: a p-value was produced"
        )
    else:
        app_ok = False
        ev["app path"] = "missing: run validation/statistical/mc_application_path.py"
    inf = RES / "mc_inference_checks.csv"
    if inf.exists():
        ic = pd.read_csv(inf)
        for _, r in ic.iterrows():
            ev[f"{r['check']} · {r['dgp']} · n={r['n']} · {r['statistic']}"] = (
                f"{r['rate']:.3f} [{r['ci_low']:.3f}, {r['ci_high']:.3f}] vs nominal {r['nominal']}"
            )
    return ok and size_ok and power_ok and app_ok and prov_ok and config_ok, ev


def gate_empirical(path: Path | None = None):
    """Gate 4 verdict derived from the evidence (named checks, transport, HTTP provenance, age, release)."""
    sys.path.insert(0, str(ROOT / "src"))
    from augur.live_evidence import assess

    f = path or RES / "live_integration.json"
    j = json.loads(f.read_text()) if f.exists() else None
    status, reasons = assess(j)
    ev = {"assessment": status, "reasons": "; ".join(reasons)}
    if j:
        ev["checks"] = pd.Series([c.get("status") for c in j.get("checks", [])]).value_counts().to_dict()
        ev["transport"] = j.get("transport")
    return {"PASS": True, "FAIL": False}.get(status), ev


def gate_security():
    ok, d = pytest("tests/test_core.py::test_api_key_is_redacted")
    leaks = []
    for p in (ROOT / "src").rglob("*.py"):
        t = p.read_text()
        if "api_key=" in t.lower() and "redact" not in t.lower() and "params" not in t:
            leaks.append(p.name)
    private_in_tree = [str(p.relative_to(ROOT)) for p in ROOT.glob("council*")]
    ev = {
        "key redaction test": d,
        "suspicious key literals": leaks or "none",
        "private records inside project tree": private_in_tree or "none",
    }
    return ok and not leaks and not private_in_tree, ev


def gate_release():
    ok, d = pytest("tests/test_release.py")
    # v0.2.9 (R7-03): positive controls — a planted fictional term in every shipped member type, the manifest,
    # encodings, unknown types and the allowlist — must each be caught.
    okc, dc = pytest(
        "tests/test_v029_regressions.py", "-k", "private_term or generic_scan or verifier or clean_rebuilt"
    )
    # v0.2.10 (R8-05, R8-06): terms-file encodings, duplicate and unsafe member names.
    okd, dd = pytest(
        "tests/test_v0210_regressions.py", "-k", "terms_file or duplicate or unsafe or clean_archive or cli_exit"
    )
    okc, dc = okc and okd, {"v0.2.9 controls": dc, "v0.2.10 controls": dd}
    sys.path.insert(0, str(ROOT / "scripts"))
    from build_dist import build
    from verify_dist import PRIVATE_TERMS_ENV, load_private_terms, verify

    terms = load_private_terms()  # maintainer-held terms file, never in the repository (v0.2.8)
    with tempfile.TemporaryDirectory() as tmp:
        arch = build(ROOT, Path(tmp))
        problems = verify(arch, ROOT, private_terms=terms)
    scan = (
        f"ran ({len(terms)} terms; matches reported by number only)" if terms else f"NOT RUN (no {PRIVATE_TERMS_ENV})"
    )
    return ok and okc and not problems, {
        "release tests": d,
        "verifier positive controls": dc,
        "built-archive inspection": problems or "clean",
        "private-term scan of built archive": scan,
    }


GATES = [
    ("1", "Software correctness", gate_software, True),
    ("2", "Temporal integrity", gate_temporal, True),
    ("3", "Statistical validity", gate_statistical, True),
    ("4", "Empirical integration", gate_empirical, False),  # required for empirical claims / public launch
    ("5", "Security & privacy", gate_security, True),
    ("6", "Repository & release integrity", gate_release, True),
]


def main() -> int:
    rows = []
    for num, name, fn, required_for_remediation in GATES:
        ok, ev = fn()
        status = "PASS" if ok is True else ("FAIL" if ok is False else "NOT RUN")
        rows.append(
            {
                "gate": num,
                "name": name,
                "status": status,
                "required_for_remediation_release": required_for_remediation,
                "evidence": ev,
            }
        )
        print(f"Gate {num} {name:32s} {status}")
    rem_ok = all(r["status"] == "PASS" for r in rows if r["required_for_remediation_release"])
    emp = next(r for r in rows if r["gate"] == "4")["status"]
    verdict = {
        "remediation_release": "PASS" if rem_ok else "FAIL",
        "empirical_claims_and_public_launch": "PERMITTED" if (rem_ok and emp == "PASS") else "BLOCKED",
        "generated_utc": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    RES.mkdir(parents=True, exist_ok=True)
    (RES / "gate-report.json").write_text(json.dumps({"verdict": verdict, "gates": rows}, indent=2, default=str))
    md = [
        "# Validation gate report",
        "",
        f"Generated {verdict['generated_utc']}.",
        "",
        f"- **Remediation release:** {verdict['remediation_release']}",
        f"- **Empirical claims / public launch:** {verdict['empirical_claims_and_public_launch']}",
        "",
        "| Gate | Status | Evidence |",
        "|---|---|---|",
    ]
    for r in rows:
        ev = "<br>".join(f"{k}: {v}" for k, v in r["evidence"].items())
        md.append(f"| {r['gate']} · {r['name']} | **{r['status']}** | {ev} |")
    (RES / "gate-report.md").write_text("\n".join(md) + "\n")
    print(json.dumps(verdict))
    return 0 if rem_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
