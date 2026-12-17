# Remediation map — v0.2.5

v0.2.5 is a remediation-only release; feature development stays frozen.

Round 3 of independent validation (on v0.2.4) passed GDP release timing, the missing October 2025 CPI and packaging. It found three statistical exceptions:

- an undefined lag statistic that still produced a p-value
- a Granger false-positive rate reported for a different family than the app displays
- unequal scoring samples behind an equal displayed count

It also noted a month-level precision limit in the live verifier and two test fixtures that hard-coded `/tmp`.

All tests named here are in `tests/test_v025_regressions.py`. The v0.2.2–v0.2.4 regressions are kept and pass. The reviewer's replay, answering each evidence request, ships with the review handoff (`evidence.py`), not with the release.

**Live status:** authenticated FRED/ALFRED has **not been run**, so Gate 4 is NOT RUN. Empirical claims and public launch remain gated.

---

## 1. An undefined lag statistic produced p = 0.002 / 0.005

**Reproduced (v0.2.4):**

- **Input:** 300 normal observations paired with −1, +1, then 298 zeros (or a constant series).
- **Why it is undefined:** most lead correlations are undefined, because one side of the lag window is constant. So the peak statistic is undefined.
- **What v0.2.4 returned:** `peak_significance` gave 0.002 (499 draws) and 0.005 (199 draws). The Lead–Lag chart displayed 0.005, and the Link Screen marked significance as passing.

**Root cause:** `nulls.peak_test` compared the missing peak with its null. Every comparison with NaN is False, so p fell to its floor, 1/(B + 1).

**Fix:**

- `src/augur/analytics/nulls.py`: `peak_test` returns `available: False`, with the reason, whenever an observed lead correlation (raw or prewhitened) or a surrogate statistic is non-finite. This covers every method.
- **Related crash guards.** On the reviewer's "two late changes" input, v0.2.4's Link Screen raised `ValueError` (reviewer's `lag_controls.csv`). Three changes fix it:
  - `leadlag.peak_lag` returns `(None, nan)` when no lead is defined.
  - `split_sample_check` handles an undefined first half.
  - `model.evaluate_links` and the Lead–Lag callback report unavailable instead of raising.

**Tests:**

| Test | Checks |
|---|---|
| `test_undefined_peak_statistic_is_unavailable_not_significant` [3 inputs × 2 settings] | p, statistic and lag are missing, with an explanatory note, under both the Link Screen (0–30, +1, 499) and Lead–Lag (0–36, two-sided, 199) settings |
| `test_lead_lag_chart_shows_unavailable_instead_of_a_p_value` | The chart text says unavailable; no 0.005 or 0.002 |
| `test_link_screen_marks_undefined_significance_unavailable` | Significance unavailable; verdict not positive |
| `test_link_screen_and_lead_lag_survive_series_with_no_defined_correlation` | No crash; never positive |
| `test_defined_statistics_still_detect_a_planted_lead` | A planted 12-month lead is still found (p < 0.05, lag 12) |

## 2. The Granger rate reported was not the rate of what the app displays

**Reproduced (v0.2.4):** on the same 500 independent overlapping-growth pairs, the two Holm families rejected at different rates:

| Holm family | Rejections | Rate |
|---|---|---|
| The app's: Holm across lags 1, 3, 6, 9, 12 | 85/500 | 17.0% |
| The shipped study's: Holm across all 12 lags, then those five | 56/500 | 11.2% |

**Root cause:** the app and the study built the table separately.

**Fix:**

- `src/augur/analytics/leadlag.py`: `granger_display(x, y)` is the one function for the displayed table: F-tests at the displayed lags on monthly changes, Holm across exactly those five.
- `src/augur/app/app.py` and `validation/statistical/mc_inference_checks.py` both call it.
- The app's Granger note now states the measured rates.

**Measured rates of the displayed table** (study rerun on the same stream, nominal 5%):

| Process | Rate |
|---|---|
| iid | 0.036 (18/500) |
| AR(0.5) | 0.044 (22/500) |
| overlapping y/y | **0.170 (85/500)**, identical to the reviewer's count for the app's family |

Granger stays labeled descriptive.

**Tests:** `test_app_and_study_use_the_same_granger_table`, `test_granger_display_adjusts_across_exactly_the_displayed_lags`.

## 3. Unequal scoring samples behind an equal displayed count

**Reproduced (v0.2.4):**

- **Setup:** simulated CPI held flat from 1997 through 2010.
- **Effect:** the naive benchmark's rolling error scale fell to zero on 26 origins (Dec 2008 – Jan 2011). Its CRPS and log score were undefined there.
- **The defect:** the table showed n = 394 for every model and averaged the naive model's probability scores over 368 dates, while every rival used 394. On the 368 shared dates the naive model ranks 9th, not 5th.

**Root cause:** eligibility and the head-to-head sample required only a point forecast, and `_summary` skipped missing scores when averaging.

**Fix (`src/augur/arena/backtest.py`):**

- A ranked origin requires a scoreable forecast (finite mean; finite, positive sd) from every ranked model.
- Origins that fail leave the ranking for **every** model, and the Arena notes how many were dropped and which model caused it.
- RMSE, CRPS, log score, coverage and DM all use the displayed n.
- A non-finite score on the common sample raises an error instead of being skipped.
- An empty common sample raises `ArenaUnavailable`.

**Result on the reviewer's plateau case:**

- n = 368 for all nine models, with one origin set.
- Ranks: M2 1, credit 2, ensemble 3, fiscal 4, excess 5, Phillips 6, rates 7, AR 8, naive 9.
- CRPS means match the reviewer's recomputation on the shared dates to the last digit (e.g. naive 3.920841, M2 2.109596).

The ordinary demo ranking is unchanged: 394 origins, no exclusions.

**Tests:**

| Test | Checks |
|---|---|
| `test_every_ranked_model_scores_the_same_finite_origins` | One origin set; finite RMSE, CRPS and log score; sd > 0; displayed n equals the set |
| `test_degenerate_forecasts_are_excluded_for_everyone_and_explained` | The 26 zero-sd origins are absent for all models, and the note names the model |
| `test_scores_in_the_table_are_means_over_the_displayed_n` | Table CRPS and log score are means over exactly n |
| `test_ordinary_ranking_is_unchanged` | Default CPI ranking: 394 origins, no exclusions |

## Also addressed

- **Live verifier precision.** `augur verify-live` compares documented release exceptions with ALFRED's first vintage to the day (reported as ±days). A Q3 2025 GDP date of December 1 now fails (−22 days), where v0.2.4 accepted it. Test: `test_release_date_check_compares_exact_days`.
- **Portability.** The two module fixtures that wrote under a hard-coded `/tmp` use `tmp_path_factory`. Test: `test_no_test_hard_codes_a_tmp_directory`.

## Answers to the reviewer's evidence requests

`evidence.py` (handoff only) runs offline against an unpacked release. For each request it records the expected result, the observed result, the command, the release hash and replayable files:

| Request | Answered by |
|---|---|
| GDP: quarter used by each month-end; GDPC1 perturbations before and after | `gdp_quarters.csv`, `gdp_shocks.csv` |
| CPI: dot vs absent row; cache round trip; denominators and target dates; both October gaps | `cpi_missing_october.csv` |
| Lag search: undefined peak (statistic, displayed text, seeds, draws); both Holm families on identical inputs | `lag_undefined.csv`, `granger_families.csv` |
| Forecast scoring: per-model origin sets, sd, score counts, recomputed ranks on the plateau | `plateau_models.csv`, `plateau_ledger.csv`, `plateau_degenerate_naive.csv` |
| Packaging: intentionally shared documents, manifest verification, overlap with private records | `packaging.json`, `release_policy.toml` |
| ALFRED | `live_assessment.json` (NOT RUN; no authenticated evidence exists yet) |

## Still open (carried forward)

- **Authenticated FRED/ALFRED.** An expected unit-drift failure (BOGMBASE, INDPRO) is likely on the first credentialed run.
- **First-release history older than ALFRED's archive.**
- **Granger's oversize** on overlapping y/y differences (descriptive only).
- **Degenerate forecast distributions** themselves. They are now excluded from rankings for everyone, but the naive model's error-scale rule is unchanged.
- **Recession labels.**

## Evidence pack

| Check | Result |
|---|---|
| Full test suite | 166 passed |
| Lint / format | clean |
| Validation gates | `validation/results/gate-report.md`; all three Monte Carlo studies rerun (analytics source changed); provenance current |
| Archive inspection | `scripts/verify_dist.py` on the built ZIP |
| Round-3 counterexamples | Reproduced on v0.2.4; cleared on the delivered v0.2.5 archive |
| Earlier counterexamples | v0.2.3 findings, v0.2.2 blockers and v0.2.1 cases still cleared on the delivered archive |
| Demo CLI, Dash smoke | Demo, plus a non-demo first-release fixture app |
| Live FRED / ALFRED (authenticated) | **NOT RUN** |
