# 0012 · Six validation gates; unit tests are one of them

**Status:** accepted (v0.2.1)

## Context
v0.2.0 passed 42 tests, lint and screenshot checks, and still failed independent validation on four release blockers. Each blocker sat in a category the test suite didn't represent:

| Blocker | Category the suite didn't represent |
|---|---|
| Release timing | Temporal integrity checked against *external* facts |
| False positives | Negative controls |
| Unfair ranking | Comparability |
| Private files | The shipped artifact |

## Decision
Validation is organized into six gates, each with its own evidence and pass criteria (`scripts/validate.py`, report in `validation/results/gate-report.md`):

1. **Software correctness:** unit tests, lint, format.
2. **Temporal integrity:** external-fact pins, gap invariance, no-peek under the release calendar, the arithmetic ratchet.
3. **Statistical validity:** negative and positive controls, the Monte Carlo against pre-registered criteria, common-sample comparisons.
4. **Empirical integration:** live FRED/ALFRED evidence from `augur verify-live`, never from mocks, and no older than 30 days.
5. **Security & privacy:** key redaction, key-literal scan, no private records in the tree.
6. **Repository & release integrity:** build and inspection of the actual archive.

Verdicts:
- A *remediation release* requires gates 1, 2, 3, 5 and 6.
- *Empirical claims or a public launch* additionally require Gate 4 = PASS. NOT RUN blocks them.

## Consequences
"Tests pass" is no longer a release statement. The gate report is.

## Amendment (v0.2.3): a gate must run what depends on the change
v0.2.2 passed every required gate while two entry points were broken: Dash after a vintage refresh, and the authenticated verifier. Gate 1 ran only `tests/test_core.py`. Gate 3 accepted Monte Carlo files with no link to the source that produced them.

- **Gate 1 runs the whole suite.** It includes entry-point tests that start where a user or automation starts:
  - Dash served over HTTP after a production-path refresh, in both vintage modes and on legacy and mixed caches
  - `augur verify-live` invoked through its CLI with only HTTP stubbed
  - the model build
- **Contract checks.** When an interface changes, a test pins the new contract for every consumer (e.g. no module reads release dates from `Series.attrs`).
- **Monte Carlo evidence carries provenance.** Each study records:
  - the SHA-256 of the source files it exercises
  - the package versions it ran under
  - its configuration

  Gate 3 recomputes the hashes, and evidence from different source code fails. A different package environment is reported. The application-path study must run with the app's own method and number of null draws, and must meet size (≤ 0.07) and power (≥ 0.85) criteria. The power criterion was set in v0.2.3, after v0.2.2's results were seen.
- **`augur verify-live` exit status:** 0 PASS, 1 FAIL, 2 NOT RUN.

## Amendment (v0.2.4): Gate 4 is derived, not reported
v0.2.3's Gate 4 accepted a keyless evidence file whose top-level verdict said PASS while its only check was NOT RUN. `augur.live_evidence.assess` now derives the verdict.

**FAIL** if the evidence is:
- malformed
- contradictory (a top-level verdict that disagrees with its checks, or one check recorded with different statuses)
- future-dated
- carrying any failed check

**NOT RUN** unless all of the following hold:
- **Transport:** the run used the authenticated FRED API.
- **Required checks:** every required named check passed. The list is derived from the code: all catalog fetches, the October 2025 CPI absence, the catalog units, and every documented release exception.
- **HTTP evidence:** the responses came from `api.stlouisfed.org`, with status 200 and server dates within the run.
- **Age:** the evidence is at most 30 days old.
- **Release:** the evidence names this release: its version and a SHA-256 over the package source.

A fixture run (HTTP stubbed) exercises the code path, but it has no HTTP evidence from FRED, so it cannot pass.

## Amendment (v0.2.5)
- `augur verify-live` compares documented release exceptions with ALFRED's first vintage **to the day**. The month-level comparison could not tell December 1 from December 23.
- Statistical evidence must measure what the app displays. The Granger study now calls the app's own table function.
- Test fixtures use pytest's scratch directories. Hard-coded `/tmp` made ten tests fail to set up on Windows; a test now guards against it.

## Amendment (v0.2.6)
- **Panel tests run through the registered callback over HTTP.** Codex's two failing cases are covered, along with neighbouring boundaries:
  - constant, all-missing, alternate-month and sparse inputs
  - 23/24 overlapping and 47/48 gap-free months
  - every menu series as X and as Y at the extreme selections

  Each part of the panel must answer on its own.
- **A `.diff(` ratchet** joins the `.shift(` ratchet. Every difference must be taken on a complete calendar grid, so a missing month can never become a one-month change.
- **Release-evidence order.** Both archives are finalized before the comparison evidence is generated against those exact files. The evidence records both archive hashes, entry counts, unique-content counts, duplicate groups, intentional overlaps and the full command.

## Amendment (v0.2.7)
- **Degenerate inputs are a test class of their own.** Constant inputs are tested as zero, integer, decimal and constant-growth values, for X, Y and both. Near-constant but varying inputs are tested at relative spreads down to 1e-9, so the rule cannot overcorrect. Planted leads and legitimate correlations must keep their values.
- **Overlap is tested in each direction.** Separate tests cover negative-only and positive-only overlap and reversed X/Y selections.
- **Regime buckets must partition the sample.** No month may be counted twice, including when the quantile boundaries tie.
- **Before/after from one file.** `tests/test_v027_regressions.py` uses only interfaces that v0.2.6 also has, except for tests marked `v027_interface`. The same file runs against both releases, and every test marked `fails_on_v026` fails on the unchanged v0.2.6 archive.

## Amendment (v0.2.8)
- **Dates are aligned in one place.** Column-wise `pd.concat` and `Index.union` on dates are replaced by `augur.align`, which computes the union with numpy and is correct whatever the inputs' `freq`, order or resolution. A source ratchet (`test_no_direct_datetime_alignment_left_in_source`) fails on any new direct alignment.
- **Correctness tests compare against independent references.** Calendar pairs are checked against year-month lookups; rolling correlations against compensated two-pass sums; chart traces for joins across missing periods. Tests that read served chart JSON decode Plotly's typed arrays and do not skip undecodable traces.
- **Private identifiers are checked without being published.** Gate 6 checks the built archive against the maintainer's terms file (`AUGUR_PRIVATE_TERMS`), with no exemptions. It reports that check as NOT RUN when the file is not supplied. The public policy holds only generic rules, and its negative tests use invented terms.

## Amendment (v0.2.9)
- **Missing statistics stay missing end to end.** Tests cover all-unavailable and mixed families against an independent Holm reference, through the scoring function, the Arena summary, the CLI and the real Dash callbacks, at 10, 23 and 24 common origins.
- **Panels with nothing to show explain why.** No figure may assume a statistic exists. An empty regime table returns an explanatory panel, not an exception.
- **Release checks are tested by positive controls.** Gate 6 plants a fictional term in each shipped member type, the manifest, a UTF-16 file, an unknown binary type, a fullwidth spelling, a path, and a member outside the allowlist, and requires each to be caught.
- **Equivalent units give equivalent results.** Property tests run integer-valued and quantized series through scale changes and require identical surrogates.
