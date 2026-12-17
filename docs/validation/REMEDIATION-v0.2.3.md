# Remediation map — v0.2.3

v0.2.3 is a remediation-only release. Feature development stays frozen.

The independent review of v0.2.2 found that the four v0.2.1 cases were fixed where they occurred, but the vintage-refresh fix broke two entry points downstream of it. A perturbation test also found a model input used before its release. This release fixes:

- three high-severity blockers
- two medium findings
- the validation gate that let the blockers through

All tests named here are in `tests/test_v023_regressions.py` unless another file is given.

**Live status.** Authenticated FRED and live ALFRED have **not been run** for this release, because the build environment cannot reach FRED. The reviewer's keyless run fetched all 31 catalog series. The credentialed path is exercised end to end with only the HTTP layer stubbed. That is evidence the code handles valid responses, not evidence about the live service. Empirical claims and public launch stay gated.

---

## Blocker 1 — A successful vintage refresh could stop Dash from starting

**Reproduced (v0.2.2):**

- Setup: HTTP-stubbed `refresh_all` plus `refresh_first_release`, then `create_app(build(...))`.
- Result: `TypeError: '>' not supported between instances of 'NoneType' and 'str'`, in revised mode and in first-release mode with fallback.

**Root cause:**

- First-release refreshes wrote `<sid>__first` manifest entries without first or last dates, into the same manifest the startup banner reads.
- The banner took `max()` over every entry.
- The v0.2.2 tests checked the storage boundary, not the app that reads it.

**Fix:**

- `src/augur/data/fred.py`:
  - One manifest schema for every entry (`MANIFEST_FIELDS`: series, vintage, source, fetched_at, first, last, n), written by `manifest_entry()` for both vintages.
  - `normalize_manifest()` brings entries written by earlier versions to the schema on load. Missing fields are left as None, never invented.
  - `active_manifest()` selects, per series, the entry for the vintage actually in use.
  - A cache entry without a timestamp counts as stale.
- `src/augur/app/app.py`: the banner reports provenance from the active vintage and skips missing values.
- `src/augur/app/layers.py`: the Data Ledger does the same.

**Tests:**

| Test | Checks |
|---|---|
| `test_manifest_schema_is_uniform_after_refresh` | Production refreshes write complete entries for both vintages |
| `test_dash_starts_after_vintage_refresh[revised]` / `[first]` | Refresh → reopen → bundle → Dash page and layout over HTTP → both Arena callbacks return 200; the banner shows a real date |
| `test_dash_starts_with_legacy_values_only_cache` | A v0.2.2-shaped cache (old manifest entries, first-release files without release dates) starts in both modes and claims no release timing |
| `test_dash_starts_with_mixed_cache` | First-release data for some series only; banner and ledger follow each series' vintage |
| `test_normalize_manifest_fills_schema_without_inventing_dates` | Legacy normalization |

## Blocker 2 — The authenticated verifier rejected valid ALFRED responses

**Reproduced (v0.2.2):**

- Setup: valid HTTP fixtures with correct metadata and every documented date.
- Result: all seven exception-series checks failed with `KeyError('realtime_start')`, and the command still **exited 0**.
- Keyless runs never reach this branch.

**Root cause:** v0.2.2 moved release dates from `Series.attrs` to `FetchResult.release_dates`, but `augur verify-live` was not updated. Nothing tested the credentialed branch from its entry point.

**Fix:**

- `src/augur/cli.py`: the documented exceptions are checked through the production path: ALFRED → `refresh_first_release(ids=…)` → parquet cache → a fresh `DataStore` → `release_dates()`. A failure anywhere in that chain is a FAIL. A missing observation is reported as "no ALFRED release date for this observation".
- Exit status: **0 PASS, 1 FAIL, 2 NOT RUN**.
- `src/augur/data/fred.py`:
  - `DataStore.release_dates()` is the single reader of cached release dates.
  - `refresh_first_release` accepts an explicit id list. That list may include M2V, a non-revisable series whose release timing still matters.
  - A response without release dates is an error.

**Tests:**

| Test | Checks |
|---|---|
| `test_verify_live_accepts_valid_alfred_fixture` | `augur verify-live` from its CLI entry, with a key and only HTTP stubbed: every check passes, all documented dates for all seven series are checked, exit 0 |
| `test_verify_live_fails_with_exit_1_on_wrong_release_date` | One contradicting date → exactly that check fails, exit 1 |
| `test_verify_live_reports_missing_release_date_evidence` | Absent ALFRED vintage → explicit FAIL message, exit 1 |
| `test_verify_live_not_run_has_its_own_exit_status` | Network unavailable → NOT RUN, exit 2 |
| `test_no_module_reads_release_dates_from_attrs` | Contract check across the package |

## Blocker 3 — The credit feature could use consumer credit before its release

**Reproduced (v0.2.2):**

- Fixture (the reviewer's): May 2005 BUSLOANS released June 7, May 2005 CONSUMER released July 22.
- Perturbing the withheld consumer value by 25% moved the June credit-growth feature. The reviewer saw 7.86% → 19.09% on public-cache values; this repository's synthetic data gives 2.35% → 14.03%.

**Root cause:** `credit_gdp_g` is y/y growth of BUSLOANS + CONSUMER, but it was timed by BUSLOANS alone.

**Fix:**

- `src/augur/release_calendar.py`: `ReleaseCalendar.origins_multi()` takes the latest origin across all components and all month lags used by the transformation, and the weakest verification tier. `known_multi()` applies it.
- `src/augur/arena/models.py`: a `COMPOSITE_FEATURES` registry lists observation-level composites; currently `credit_gdp_g` = (BUSLOANS, CONSUMER) with lags (0, 12).
- **Audit of every other feature:**
  - `excess` and `real_ff` combine values at the forecast origin, each already the newest published, so they are correct as they were.
  - All other features use one series, and the per-series calendar is non-decreasing.
- The coverage table adds a row for each composite, timed by its latest input.

**Tests:**

| Test | Checks |
|---|---|
| `test_credit_feature_waits_for_latest_component` | Features through June are invariant to the withheld value. With June consumer data withheld too, the May value becomes usable in July |
| `test_credit_forecasts_invariant_before_later_release` | Credit-model forecasts at every origin through June 2005 are identical, while later forecasts change |
| `test_composite_schedule_in_timing_disclosure` | Combined availability = July 2005; tier = weakest input; row shown in the coverage table |
| `test_v022_credit_timing_would_have_leaked` | The old single-series timing does leak, so the fixture detects the defect |

## Medium — The point-in-time disclosure overstated validation

**Finding:**

- The table said "verified" when no observation in its slice was rule-timed, even with revised values.
- The slice started 24 months before evaluation, although training expands and some predictors reach further back.
- The Arena text claimed every forecast used only data published at the time.

**Fix:**

- `timing_coverage()` now reports **release-date coverage** for a **training** slice (before the first evaluation origin) and an **evaluation** slice. The evaluation slice starts from each input's real lookback (`FEATURE_LOOKBACK`; default 12 months).
- Release-date status is kept apart from the value vintage.
- A new column, "real-time inputs", says yes only when both dates and values are those an analyst could have had. Otherwise it gives the reasons, e.g. "no: revised values, assumed release dates".
- The Arena introduction, the forecast chart subtitle and the layer badge now say results are **pseudo-real-time** by default: revised values on an approximate release calendar.
- Code: `release_calendar.py`, `arena/backtest.py`, `cli.py`, `app/layers.py`, `views_arena.py`, `app/app.py`.

**Tests:** `test_verified_release_dates_with_revised_values_are_not_real_time`, `test_arena_text_discloses_revised_values_and_approximate_calendar`, and `tests/test_v022_regressions.py::test_arena_reports_point_in_time_verification` (updated).

## Medium — An unavailable test could still give a positive Link Screen verdict

**Finding:**

- A NaN p-value fell through the significance check.
- The annual statistic never gated the verdict.
- The p-value (computed on the contiguous sample at its own lag) was shown beside the full-sample peak lead without a label.

**Fix:**

- `src/augur/model.py`: `link_checks()` gives significance, split sample and annual sample a pass, fail or unavailable state. `link_verdict()` returns "inconclusive: … unavailable" if any check is unavailable. The annual check requires the hypothesized sign beyond ±1.96/√n.
- `Link` records the p-value's lag, sample size and sample period.
- `src/augur/app/app.py`: the table shows the p-value with its lag and sample, and labels the lead "Peak lead (full sample)".

**Tests:** `test_unavailable_significance_never_passes`, `test_annual_check_gates_the_verdict`, `test_alternate_month_link_is_inconclusive_not_positive`, `test_link_p_value_reports_its_own_lag_and_sample`.

## The gate that let these through

v0.2.2's "remediation release: PASS" was not wrong about the code it ran; it ran too little:

- **Gate 1** ran only `tests/test_core.py`.
- **Gate 3** accepted Monte Carlo files with no link to the code or settings that produced them.

Changes (`scripts/validate.py`, ADR 0012 amendment):

- **Gate 1** runs the whole suite, including the entry-point tests above.
- **Gate 3:**
  - Checks provenance. Every study records the SHA-256 of the source files it exercises and its package environment (`validation/statistical/provenance.py`). Stale evidence fails, and a different environment is reported.
  - Checks runtime configuration. The application-path study must use the app's own method and null draws (499).
  - Adds application-path criteria: size ≤ 0.07 and power ≥ 0.85. The power criterion was set now, after v0.2.2's results were seen.

All three studies were rerun under these rules. `test_gate_rejects_stale_or_unprovenanced_monte_carlo_evidence` pins the stale-evidence check.

**Application-path study at runtime defaults:**

- Setup: `leadlag.peak_significance` with dated inputs, `pw_iaaft`, 499 null draws, n = 300.
- Size: 300 replicates per cell. Power: 150 replicates, with a planted lag-12 relationship and a rejection counted only when the reported lag is within ±1 of 12.

| DGP | Calendar | Size (nominal 5%) | Power |
|---|---|---|---|
| iid | complete | 0.030 | 1.000 |
| iid | one gap | 0.047 | 0.993 |
| AR(0.9) | complete | 0.057 | 1.000 |
| AR(0.9) | one gap | 0.057 | 0.980 |
| y/y of I(1) | complete | 0.060 | 0.967 |
| y/y of I(1) | one gap | 0.030 | 0.893 |
| any | alternate months | unavailable in 50/50 | — |

With R = 300, a cell at 0.060 has a 95% interval of about 0.038–0.093. These runs bound size near the nominal level; they do not establish a precise upper bound.

## Still open (carried forward, not in this release's scope)

- FRED catalog unit drift (BOGMBASE, INDPRO).
- The Granger view's Holm family differs from the Link Screen's.
- Granger is oversized on overlapping y/y data (0.17 at lag 12; `mc_inference_checks.csv`).
- Degenerate forecast distributions.
- Recession labels still unresolved.
- A first-release-only archive cannot reconstruct every revision available at a historical origin.

## Evidence pack

| Check | Result |
|---|---|
| Full test suite | 121 passed |
| Lint / format | clean |
| Validation gates | `validation/results/gate-report.md` |
| Archive inspection | `scripts/verify_dist.py` on the built ZIP |
| Reviewer's blockers | Fail on v0.2.2; cleared on the delivered v0.2.3 archive |
| Demo CLI, Dash smoke | Demo, plus a non-demo app served from a refreshed fixture cache in first-release mode |
| Live FRED / ALFRED (authenticated) | **NOT RUN** |
