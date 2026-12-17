# Remediation map — v0.2.2

v0.2.2 is a remediation-only release. Feature development stays frozen. It addresses four cases that an independent review of v0.2.1 reproduced and that blocked sign-off. For each case this map gives:

- the failure as reproduced against the v0.2.1 archive
- the root cause and the fix
- the regression tests that now hold the line

All tests named here are in `tests/test_v022_regressions.py`, and validation Gate 2 runs them (`scripts/validate.py`).

**Live status.** Authenticated FRED and live ALFRED retrieval have **not been run** for this release, because the build environment cannot reach `fred.stlouisfed.org`. Gate 4 records every live check as NOT RUN. No claim below rests on a live response: the cache round-trip is exercised end to end with stubbed HTTP only.

---

## Case 1 — First-release refresh failed at the parquet write

**Reproduced (v0.2.1):** `refresh_first_release("GDP")` raised `Object of type Series is not JSON serializable`, and no parquet was written. As a result the first-release vintage could never be populated through the production path.

**Root cause:** `fetch_first_release` stored release dates in `Series.attrs`. pandas serializes `attrs` into parquet metadata as JSON, and a Series cannot be serialized that way.

**Fix:**

- `src/augur/data/fred.py`
  - `FetchResult.release_dates` carries release dates as data.
  - `refresh_first_release` writes a frame with columns `{value, realtime_start}` and empty `attrs`.
  - `DataStore._read_first_release` reloads both columns.
  - Release timing from the cache feeds the calendar whichever value vintage is used.
  - A values-only cache keeps its values, but its timing is reported as rule-based.
- Missing first-release data no longer silently degrades to revised values:
  - `build(vintage="first")` raises `FirstReleaseMissing` and lists every affected series.
  - The CLI and app stop with an instruction to run `augur refresh --vintages` or to pass `--allow-revised-fallback`.
  - With the flag, the Data Ledger labels each series "revised (explicitly accepted fallback…)".
  - Code: `src/augur/model.py`, `src/augur/cli.py`, `src/augur/app/app.py`.

**Tests:**

| Test | Checks |
|---|---|
| `test_regression_first_release_refresh_writes_and_reloads` | Production write path → fresh `DataStore` reloads value and release date; the calendar makes Q3-2025 GDP available at the Dec-2025 origin |
| `test_fetch_result_carries_release_dates_as_data_not_attrs` | Contract: no `attrs`, dates in `release_dates` |
| `test_missing_first_release_requires_explicit_choice` | Missing data raises and names the series; the explicit flag permits the labelled fallback |
| `test_end_to_end_vintage_cache_fixture` | Stubbed ALFRED → `refresh` → cache → `build(vintage="first")` → Arena, with first-release values and release dates used throughout |
| `test_first_release_cache_without_release_dates_uses_rule_timing` | A values-only cache does not claim verified timing |

`tests/test_integrity.py::test_alfred_request_and_parse` was updated to the new contract.

## Case 2 — Fallback calendar admitted December 2018 PCE too early

**Reproduced (v0.2.1):**

- Rule-based availability for December 2018 PCEPI was 2019-01-01 (conservative mode: 2019-02-01).
- ALFRED shows the observation absent on Jan 31 and Feb 28, 2019, and present from Mar 1, 2019.

**Root cause:** The 2018–19 lapse in appropriations delayed BEA releases, and the documented-exception table did not cover the PCE releases it affected.

**Fix (`src/augur/release_calendar.py`, `_PCE`):** three exceptions, each pinned to a BEA publication.

| Observation | Available | Source |
|---|---|---|
| Dec 2018 | 2019-03-01 | BEA 19-06, *Personal Income and Outlays, December 2018* (released Mar 1, 2019) |
| Jan 2019 | 2019-03-29 | BEA 19-14; BEA revised release schedule, Feb 28, 2019 |
| Feb 2019 | 2019-04-29 | BEA 19-18; BEA revised release schedule, Apr 2, 2019 |

`UNVERIFIED_GAPS` now names the remaining known blind spot (the 1995–96 shutdowns) and states that any other delayed release not listed is timed by rule.

**Visibility:**

- The Arena (CLI and app) shows a **point-in-time verification** table for every input:
  - observation counts by tier (ALFRED / documented exception / rule-based)
  - the value vintage
  - a status: verified · market data · rule-based with N exceptions · assumed (rule-based)
- A note is added whenever any input is rule-based.
- Code: `timing_coverage()` in `release_calendar.py`; `src/augur/arena/backtest.py`, `src/augur/cli.py`, `src/augur/app/layers.py`.

**Tests:**

| Test | Checks |
|---|---|
| `test_regression_dec_2018_pce_not_known_before_march_2019` | Availability = 2019-03-01 in both modes |
| `test_dec_2018_pce_perturbation_invariance` | Perturbing Dec-2018 PCE leaves features and forecasts at the 2019-01 and 2019-02 origins unchanged; at 2019-03 the observation becomes usable |
| `test_arena_reports_point_in_time_verification` | The Arena result carries the coverage table and flags rule-based inputs |

## Case 3 — Arena scores and weights appeared before delayed outcomes resolved

**Reproduced (v0.2.1):** PCE at h=12 from origin 2024-11 targets October 2025, which was published January 2026. The chart, rolling error and weights dated it to origin + h = 2025-11, two months before it was known.

**Root cause:** Scores were indexed by origin + h, which assumes every outcome is known in the month it describes.

**Fix:**

- `src/augur/arena/backtest.py`
  - Every forecast row (ensemble included) carries `origin`, `obs` (observation month) and `resolved` (publication month).
  - `_by_resolution()` orders forecasts by (resolved, origin), rolls over the last *window* resolved forecasts, and takes the state after **all** outcomes published in a month.
  - Months without a publication carry the previous state forward.
  - `_rolling_ratio` and `predictive_weights` both use it.
- `src/augur/views_arena.py`: outcomes are plotted at their observation month, and the hover shows origin and publication month.

**Tests:**

| Test | Checks |
|---|---|
| `test_regression_delayed_outcome_carries_three_dates` | Origin 2024-11 → obs 2025-10 → resolved 2026-01 |
| `test_scores_update_only_when_outcomes_resolve` | A delayed release changes no score or weight until its resolution month |
| `test_same_month_outcomes_enter_together` | Two outcomes resolving in one month enter in the same update |
| `test_outcome_chart_uses_observation_month` | Chart x-values are observation months |

The common-sample regression `tests/test_arena_comparability.py` is retained and passing.

## Case 4 — Surrogate lag test treated absent months as consecutive

**Reproduced (v0.2.1):**

- Fixture: x is white noise (600 months), y = x.shift(8), and both are subsampled every other month.
- The test counted 296 "consecutive" observations and reported lag 4 with p = 0.01, a significant result on data with no consecutive months.

**Root cause:** Contiguity was judged by row adjacency, not calendar adjacency.

**Fix:**

- `src/augur/analytics/nulls.py`
  - `contiguous_pair` rejects non-month-start dates.
  - It reindexes both series to a complete month-start calendar, then selects the longest run of consecutive observed months.
  - Below 48 months, `peak_test` returns `available: False` with an explicit note.
- `src/augur/analytics/leadlag.py`: `granger` applies the same calendar check and raises "unavailable" when the run is too short.
- `src/augur/views.py`: the lead–lag chart shows the unavailable note instead of a p-value.

**Tests:**

| Test | Checks |
|---|---|
| `test_regression_alternate_months_are_not_consecutive` | The reviewer's fixture → unavailable (surrogate and Granger) |
| `test_dropped_row_and_nan_month_select_the_same_sample` | A removed row and a NaN month select identical samples and results |
| `test_non_month_start_dates_are_rejected` | Mid-month dates raise |

**Application-path Monte Carlo** (`validation/statistical/mc_application_path.py`):

- Runs through `leadlag.peak_significance` with dated inputs.
- Setup: n = 300, 199 surrogate draws, seed 20261213. Power plants a lag-12 relationship and counts a rejection only when the reported lag is within ±1 of 12.
- 95% Wilson intervals are in `validation/results/mc_application_path.csv`.

| DGP | Calendar | Size (nominal 5%) | Power (lag 12 recovered) |
|---|---|---|---|
| iid | complete | 0.027 | 1.000 |
| iid | one gap | 0.050 | 0.993 |
| AR(0.9) | complete | 0.057 | 1.000 |
| AR(0.9) | one gap | 0.050 | 0.980 |
| y/y of I(1) | complete | 0.053 | 0.960 |
| y/y of I(1) | one gap | 0.033 | 0.887 |
| any | alternate months | unavailable in 50/50 | — |

Power falls with one gap because the test uses only the longer contiguous segment (about 200 months), not because of a size problem.

---

## Evidence pack

| Check | Result |
|---|---|
| Full test suite | 99 passed (`pytest`) |
| Lint / format | `ruff check` and `ruff format --check`: clean |
| Validation gates | `validation/results/gate-report.md` |
| Archive inspection | `scripts/verify_dist.py` against the built ZIP: allowlist, required members, secret and private-content scan, per-file SHA-256 manifest |
| Demo CLI | `augur arena --demo`, `augur report --demo` |
| Dash smoke | App served, HTTP 200, screenshots of all layers |
| Live FRED / ALFRED | **NOT RUN** (host not reachable from the build environment) |

The four v0.2.1 failure cases were re-run against the **unpacked delivered v0.2.2 archive**, not the working tree. Each now behaves as the expected outcomes above require.
