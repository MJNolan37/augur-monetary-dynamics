# Validation architecture

> **December 17, 2026 · Experimental source preview.** The maintainer approved public inspection and local experiments. The public launch criterion below applies to a formal release. Gate 4 remains **NOT RUN**. See the [preview notes](../preview.md) for the platform results and the [evidence guide](../../validation/README.md) for how to read the original report.

A passing test suite says the code does what its tests check. It does not say the instrument is trustworthy.
v0.2.0 proved the gap. It passed 42 tests, lint and a render check, and independent validation still found four release blockers. Each blocker sat in a category the suite didn't represent. Augur now validates in six gates, each with its own evidence and its own pass criteria ([ADR 0012](../adr/0012-validation-gates.md)).

```bash
python scripts/validate.py          # runs all gates → validation/results/gate-report.md (+ .json)
augur verify-live                   # Gate 4 evidence; run where FRED is reachable (API key for full coverage)
```

| Gate | Question | Evidence | Pass criteria |
|---|---|---|---|
| **1 · Software correctness** | Does the code do what it says, including at the entry points users and automation start from? | the whole `tests/` suite, including entry-point tests (Dash over HTTP after a vintage refresh; `augur verify-live` from its CLI with only HTTP stubbed); ruff lint and format | all pass |
| **2 · Temporal integrity** | Could any computation see the future, or be corrupted by a missing observation? | `tests/test_temporal.py`: pins to agency release dates and NBER announcements, gap-invariance under deleted observations, no-peek under the release calendar, ratchet against positional period arithmetic; v0.2.2/v0.2.3 regressions, including composite inputs released on different dates | all pass |
| **3 · Statistical validity** | Does each inferential output reject *absent* effects at its nominal rate, find *present* ones, and compare models fairly? | `tests/test_statistical.py`, `tests/test_arena_comparability.py`, `tests/test_integrity.py`; Monte Carlo in `validation/statistical/` | tests pass; default lag test size ≤ 0.07 in every stationary cell (R = 1000); power ≥ 0.90 at corr ≈ 0.4, n ≥ 300 (pre-registered); application path at the app's own method and draws: size ≤ 0.07, power ≥ 0.85 (set in v0.2.3), no p-value without consecutive months; every study's recorded source hashes match the current source |
| **4 · Empirical integration** | Does the live data path work against the real services? | `augur verify-live` → `validation/results/live_integration.json`. **Never mocks.** | derived by `augur.live_evidence.assess`: authenticated transport; every required named check PASS (derived from the code); HTTP responses from api.stlouisfed.org during the run; ≤ 30 days old and not future-dated; release version and source SHA-256 match. Contradictory or failed evidence → FAIL. `verify-live` exit status 0 PASS · 1 FAIL · 2 NOT RUN (of its checks) |
| **5 · Security & privacy** | Can credentials or private records leak? | key-redaction test, key-literal scan, no private records in the tree | all pass |
| **6 · Repository & release integrity** | Is the *shipped artifact* exactly what we intend to ship? | `scripts/build_dist.py` (allowlist) + `scripts/verify_dist.py` on the built archive; `tests/test_release.py` with planted-leak negative tests | archive clean; planted leaks caught |

**Verdicts.**
- A *remediation release* requires gates 1, 2, 3, 5 and 6.
- *Empirical claims, or a public launch,* also require Gate 4 = PASS.
- Gate 4 status NOT RUN is reported as NOT RUN, never as a pass.

## Why the v0.2.0 framework missed the blockers (double loop)

| Blocker | What the old suite did | Why that couldn't catch it | What changed |
|---|---|---|---|
| Data used before release | No-peek test perturbed values "unpublished" per the **code's own lag table** | Self-referential: a wrong lag table makes both the code and the test wrong in the same way | Tests pin **external facts** (BEA/BLS release dates, NBER announcements); live cross-check against ALFRED |
| Missing CPI distorted y/y | Synthetic data on a **perfectly regular calendar** | The synthetic world had no gaps, delays or revisions, so it couldn't exercise them | Synthetic data mirrors the real October-2025 gaps; gap-invariance property test; arithmetic ratchet |
| False positives | Only **positive controls**: planted effects are found | Detecting what exists says nothing about rejecting what doesn't | Negative controls across seven processes and three sample sizes, with Monte Carlo uncertainty and pre-registered criteria |
| Mixed-sample ranking | Tested each model vs naive | Never asserted that *ranked* models share a sample | Tests assert identical origins, targets and horizon for every ranked model |
| Private files shipped | Tested `.gitignore` intent | Git rules describe a repository; the archive was built from the working tree | Build from an allowlist; inspect the **built archive**; planted-leak tests |

The common pattern: **every check validated the system against its own assumptions.** The remedy is evidence from outside the system: agency calendars, null processes with known truth, and the artifact as actually shipped.

## Documents
- [Statistical validity](statistical-validity.md): root cause, Monte Carlo design, size/power tables, limitations
- [Remediation report v0.2.1](REMEDIATION-v0.2.1.md): every finding mapped to root cause, fix, tests and evidence
- Generated results: `validation/results/` (CSV, JSON, `mc_summary.md`, `gate-report.md`)
