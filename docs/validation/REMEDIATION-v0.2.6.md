# Remediation map — v0.2.6

v0.2.6 is a remediation-only release, and feature development stays frozen.

Round 4 of independent validation (on v0.2.5) confirmed that the round-3 fixes and all 166 tests pass. It found three new problems:

- HTTP 500s in the Lead–Lag panel
- a displayed peak outside the lag family its p-value tests
- Granger results that change when a missing month is deleted rather than set to NaN

It also found an inconsistency in the packaging evidence.

Every counterexample below was reproduced against the **unchanged v0.2.5 archive** before any change (package source SHA-256 `06324b21…`). Tests are in `tests/test_v026_regressions.py`: 54 tests, 38 of which fail on v0.2.5. The other 16 are boundary controls that already worked, the seed-24 control and the `.diff(` ratchet. The v0.2.2–v0.2.5 regressions are kept and pass.

**Live status:** authenticated FRED/ALFRED has **not been run**. Gate 4 is NOT RUN, and empirical claims and public launch remain gated.

---

## A. The Lead–Lag panel returned HTTP 500

**Reproduced on v0.2.5 (through the registered Dash callback):**

| Case | Expected | v0.2.5 observed |
|---|---|---|
| X = 298 zeros, +1, −1; Y normal, seeds 3991 / 7 | 200, test unavailable, rest of panel renders | **500**, `LinAlgError` in the regime check |
| Same, seed 24 | 200 | 200 (descriptive peak at lag 0 put the spikes in a varying bucket) |
| External Divisia M4 (Jan 2017 – Jun 2021) vs CPI, start 2020 | 200, scan unavailable with the reason | **500**, `KeyError` (no lag had 24 overlapping months, so the scan had no rows) |
| *Neighbouring boundary, found here:* all-missing X | 200 with the reason | **500**, `KeyError` |
| *Neighbouring boundary, found here:* 23 overlapping months | 200 with the reason | **500**, `KeyError` |

**Root causes:**
1. `threshold_link` fitted a line in a bucket where X is constant.
2. `cross_correlation` returned a frame without columns when no lag qualified, and `peak_lag` indexed it.
3. The callback ran every diagnostic in one block, so any failure failed the whole panel.

**Fix:**
- `src/augur/app/app.py`: a new `lead_lag_panel()` builds the panel. Each part answers on its own:
  - The scan renders whenever any lead is defined.
  - If none is defined, an explanation names the counts: "fewer than 24 overlapping months at every lead (18 X and 80 Y observations, 18 overlapping…)", or "no lead has a defined correlation".
  - The rolling chart, regime check and Granger table each fail independently with their own message.
  - Nothing raises to the server.
- `src/augur/analytics/leadlag.py`:
  - `cross_correlation` always returns its columns.
  - `peak_lag` handles an empty scan.
  - `threshold_link` reports a constant bucket ("X or Y constant in this bucket: no slope") instead of fitting it.
  - `_grid` handles empty inputs.

**Tests:** `test_sparse_leading_series_renders_with_explanation[3991/7/24]`, `test_short_external_window_is_unavailable_not_an_error`, `test_degenerate_and_boundary_inputs_return_200` (9 inputs × max lag 6/48), `test_every_menu_series_at_boundary_selections_returns_200`, `test_regime_check_reports_constant_buckets_instead_of_fitting`, `test_scan_without_any_usable_lag_has_its_columns`.

The test inputs cover:
- constant, all-missing, alternate-month and sparse series
- 23/24 overlapping months and 47/48 gap-free months
- every menu series as X and as Y, at start 2020 with max lag 48 and start 1960 with max lag 6

## B. A displayed peak could lie outside the family its p-value tests

**Reproduced on v0.2.5:**
- **Planted 30-month lead in 96 months, max lag 36.** The title showed "Peak |r| at k = 30 (r = 1.00) … p = 0.925". But the test searched only leads 0–24 (capped at n/4) and its own best lead was 12. The 30-month peak never entered the test.
- **Demo M2 → CPI from 2020, max 18, 36 or 48.** Every setting showed p = 0.155. The tested range was 0–17 (69 gap-free months) and the test's best lead was 6, while the display showed 17.

**Methodological decision:**
- The two statistics are different objects, and both are kept:
  - **Descriptive scan:** raw series, all overlapping months, the selected leads.
  - **Search-corrected test:** longest gap-free run, prewhitened, IAAFT null, leads 0..K with K = min(selected, n/4).
- The n/4 cap is retained. It keeps every tested lead estimated on at least three quarters of the sample and bounds the searched family. It was not removed to make the displayed numbers agree.

**Fix:**
- `leadlag.peak_significance` returns `max_lag_requested` and `max_lag_tested`. This is done in the wrapper, so `nulls.py` and its Monte Carlo provenance are unchanged.
- `views.lag_test_text` and `ccf_fig` give the chart title:
  - the descriptive peak
  - the tested range, with "you selected 0–S; capped at n/4 of the n gap-free months" when the cap binds
  - the gap-free n
  - the test's best lead and p
  - "The displayed peak at k = … is outside the tested range, so this p-value does not evaluate it" when it is, or a note when the test's best lead differs from the displayed peak
- Untested leads are shaded on the chart ("not in the search-corrected test").
- **Each sentence is on its own line.** A screenshot of the delivered build showed that Plotly titles do not wrap, so a single-line subtitle clipped the key sentence at the chart edge. The title is now anchored to the top, with room for every line.
- The Link Screen shows "(leads 0–K tested)" beside each p-value.

**Planted-30 title on v0.2.6:** "Descriptive peak (raw series, all overlapping months): lead k = 30, r = 1.00. Search-corrected test (pw_iaaft, prewhitened, gap-free n = 96) over leads 0–24 (you selected 0–36; capped at n/4 of the 96 gap-free months): its best lead is k = 12, family-wise p = 0.925. The displayed peak at k = 30 is outside the tested range, so this p-value does not evaluate it."

**Tests:** `test_planted_30_month_lead_is_marked_outside_the_tested_family`, `test_demo_recent_window_states_the_effective_cap[18/36/48]`, `test_peak_significance_reports_requested_and_tested_range`, `test_link_screen_shows_the_tested_range`.

## C. Granger changed with the representation of a missing month

**Reproduced on v0.2.5:**
- **Reviewer's case.** Seed 16, 180 months from January 2000, January 2005 missing in both series:
  - explicit NaN: 118 changes, minimum Holm p **0.052598**
  - deleted rows: 119 changes, **0.041663** (rejects)
- **Our sweep.** Over seeds 0–20, the two representations gave identical tables in only **12 of 21**.

**Root cause:**
- `granger_display` differenced each series *before* putting the pair on the calendar.
- With the row deleted, the December 2004 → February 2005 change was treated as a one-month change.

**Fix:**
- `granger_display` puts both series on a complete monthly grid first, then differences.
- The changes for January and February 2005 are then missing in both representations.

**Assessment of scope:**
- **Menu path.** The dashboard regularizes monthly menu series before this point, so a deleted row in a menu series was already an explicit NaN there.
- **Public function.** The defect was real for direct callers of the public function.

**Adjacent code:**
- **Same defect class.** `money.velocity_demand` dropped rows before differencing quarterly data. It now differences on a complete quarterly grid.
- **Already safe.** The weekly net-liquidity changes and the local projections were already on complete grids.
- **Guard.** A `.diff(` ratchet now fails any new positional differencing.

**Tests:**
- `test_deleted_row_and_explicit_nan_give_identical_granger_tables[16, 0–15]`. Identical frames; seed 16 = 0.052598.
- `test_velocity_demand_differences_on_a_complete_quarterly_grid`. Compares against calendar differences: 117 changes with one quarter missing.
- `test_no_new_positional_differencing_in_source`.

**The error-rate limitation is kept separate from this display check.** The displayed table's measured false-positive rate on unrelated overlapping y/y pairs is 85/500 = 17.0% [14.0–20.5%] in the shipped study. The reviewer's fresh run gave 58/300 = 19.3% [15.3–24.2%]. The two intervals overlap.

The method, threshold and family are unchanged. The note now leads with the rate that applies, because most menu series are y/y rates. Our assessment is that the treatment is adequate for a research instrument: the rate is stated at the point of use, and Granger feeds no verdict, ranking or gate. It would not be adequate if Granger were promoted to a verdict. Redesign options and their pre-registered acceptance criteria are recorded as **proposed** in ADR 0013, not implemented.

## D. Same failure mode in two neighbouring panels (found here, not in the review)

**How they were found:** a sweep of **every registered Dash callback**, through the app's own HTTP endpoint.

- Every option of every control was tried, one control at a time, with the others at their defaults.
- The short external Divisia series was included in the menus.
- The sweep script ships with the evidence (`callback_sweep.py`).

**Result on v0.2.5:** 4 of 266 calls returned **HTTP 500**.

| Panel | Selection | v0.2.5 | Cause |
|---|---|---|---|
| Event Lab | Signal = **S&P 500 (yoy %)** (stock demo menu) or Divisia M4, real-time quintiles | 500, `IndexError` | Fewer than 120 months of history: no real-time quintile can be formed, and the empty table was indexed |
| Response Lab | Divisia M4 as X or as Y | 500, `KeyError: 'h'` | No horizon has the 60 complete months a local projection needs, and an empty response table was indexed |

**Fix:**
- **Event Lab.** The callback explains instead ("…ranks each reading only against at least 120 earlier months, so none can be formed. Try 'full-sample (hindsight)' or a longer series").
- **Response Lab.** `local_projection` raises a clear `ValueError` ("no horizon has the 60 complete months a local projection needs"), and the Response Lab shows it together with the overlapping-month count.
- **Lead–Lag max lag** is coerced to an integer.

**Result on v0.2.6:** 0 of 266 calls are non-200.

**Tests:**
- `test_event_lab_with_short_history_explains_instead_of_failing[S&P 500, Divisia M4]`
- `test_response_lab_with_short_history_explains_instead_of_failing[Divisia as X, as Y]`

`localproj.py` changed, so the inference Monte Carlo study was rerun for provenance. Its results are identical.

## E. Packaging evidence discrepancy (reconciled)

**What the reviewer found:** the v0.2.5 `packaging.json` reported 26 private files, while the delivered private ZIP had 28 entries and 27 unique contents.

**Cause:** the evidence had been generated against an intermediate private archive, built before the brief was added. That archive had 27 entries and 26 unique contents.

**Two further faults:**
- The script reported unique contents under the label "files".
- The recorded command left out the private-archive argument.

The duplicate is real: two uploaded copies of the same round-3 review.

**Now:**
- Both archives are finalized first, and the comparison evidence is generated against those exact files.
- `packaging.json` records, for each archive, its SHA-256, entries, unique contents and duplicate groups.
- It also records the intentional overlaps and the full command.
- The delivered files are hash-checked against that evidence.

## Retained from round 4 (all passing on the delivered archive)
- GDP quarter selection (20/20)
- Exact-day release checks
- October 2025 CPI (2.696444%)
- Undefined-statistic handling
- Lag-search size
- Granger reporting family
- Identical finite forecast samples at h = 6, 12, 24 (plateau 374 / 368 / 356)
- Private-record exclusion

## Still unverified or open
- **Authenticated FRED/ALFRED (Gate 4 NOT RUN).** A unit-drift failure on BOGMBASE and INDPRO is expected on the first credentialed run.
- **First-release history older than ALFRED's archive.**
- **Granger's oversize on overlapping y/y rates** (descriptive; ADR 0013 proposed).
- **Degenerate naive forecast distributions** (excluded for everyone, not redesigned).
- **Recession labels.**
