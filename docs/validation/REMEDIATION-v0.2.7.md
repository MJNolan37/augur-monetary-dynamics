# Remediation map — v0.2.7

v0.2.7 is a remediation-only release, and feature development stays frozen. It answers the two findings from round 5 of independent validation (verdict on v0.2.6: CONDITIONAL PASS) and four adjacent display and calculation defects found while tracing them (items 1a–1c and 3). The statistical method, null, draw counts, lag cap, significance threshold, adjustment family and acceptance criteria are unchanged.

Every counterexample was reproduced against the **unchanged v0.2.6 archive** (package source SHA-256 `a348417a56724349479f3c7626d6e66f6684b2d883538d78011ddea2e92b14d4`) before any change, using the reviewer's probes and CSV fixtures unmodified. Tests are in `tests/test_v027_regressions.py`: **66 tests**. The file uses only interfaces that v0.2.6 also has, so it runs unchanged against both releases:

| Test group | On v0.2.6 | On v0.2.7 |
|---|---|---|
| `fails_on_v026` (39) | 39 fail | 39 pass |
| Boundary and overcorrection controls (23) | 23 pass | 23 pass |
| `v027_interface` (4; helpers new in v0.2.7) | cannot run | 4 pass |

Authenticated FRED/ALFRED validation (Gate 4) remains **NOT RUN**. Nothing here is live evidence, and the empirical-claims restriction stands.

| Item | Severity | Status in v0.2.7 |
|---|---|---|
| 1. Undefined correlations produce a descriptive peak; tied quantiles give overlapping regime buckets | Moderate | Confirmed and fixed |
| 1a. Adjacent: a search-corrected p-value for a constant series | Moderate (found here) | Fixed |
| 1b. Adjacent: ±inf rolling correlations, and an unexplained empty rolling chart | Low (found here) | Fixed |
| 1c. Adjacent: a band from residue autocorrelations | Low (found here; completes the fix for 1) | Fixed |
| 2. Insufficient directional overlap diagnosed as a constant series | Low | Confirmed and fixed |
| 3. Found in screenshots: the scan title's first line was clipped at the top (also on v0.2.6) | Cosmetic | Fixed |
| Granger descriptive-only treatment | — | Assessed: defensible. Note wording 17–19% → 17–20%; no method change |

## Where I agree with the review, and where I qualify it

- **Both findings are confirmed**, with the reviewer's code pointers: `leadlag.py` line 58 (`corr`), lines 67–71 (`peak_lag`) and lines 144–145 (bucket comparisons), and `app.py` lines 385–391.
- **The displayed lead depends on the platform, not just on rounding in the abstract.** The same v0.2.6 source (`a348417a…`) on the reviewer's Windows machine (numpy 2.5.5, pandas 3.1.2) showed lead 24, with 8 of 37 finite leads, for flat_growth vs CPI. Here (Linux, numpy 2.5.3, pandas 3.0.5) it shows lead 3, with 13 of 37. That is independent confirmation that the peak was rounding residue. After the fix, both environments give no peak, with 0 of 37 finite.
- **Qualification: "the significance test withheld p in every case."** That holds for the reviewer's cases, but not in general. With a constant Y of 12.96 and leads 0–30, every lead correlation, every prewhitened correlation and every surrogate statistic of the v0.2.6 test was finite residue. It returned **p = 0.52 at lead 21 from a statistic of 5.6e-17** (item 1a). The finiteness guards added in v0.2.5 catch NaN, not residue.
- **Qualification: "slopes were withheld" in the overlapping-regime case.** That holds when X is constant. When X is constant except for a few months, the overlapping buckets were fitted. X = 0.1 for 298 months, then 0.2 and 0.0, shows this in two runs:
  - the reviewer's `boundaries.py` (case `two_late_decimal`, lag 0): "low" n = 299 (slope −3.24) and "high" n = 299 (slope −2.43), over the same 299 months
  - `round5.py` (another seed, lag 1): a 299-month "high" bucket was fitted (slope 2.8) beside an overlapping 298-month "low" one

---

## Finding 1 — undefined correlations produce a misleading descriptive peak

**Expected.** A lead whose X or Y window is constant has no correlation. With no defined lead correlation, the panel shows no peak, no p-value and no regime table, and says which series is constant. Regime buckets never count a month twice. Zero, integer and decimal constants behave the same, on every platform.

**Observed before (v0.2.6, unchanged archive).** `round5.py` and the reviewer's `external.py`, `boundaries.py` and `extra.py`:

| Case (max lag, start) | Finite leads | Descriptive peak shown | p | Regime months (aligned) |
|---|---|---|---|---|
| flat_growth Divisia vs CPI (36, 1960) | 13 of 37 | lead 3, r = −0.00 (reviewer's machine: lead 24) | none | low 92 + high 92 (92): double-counted |
| flat_growth Divisia vs itself | 13 of 37 | lead 0, r = 1.00 | none | low 96 + high 96 (96): double-counted |
| X = 0.1, Y = 0.2, 300 months (48) | 39 of 49 | lead 1, r = 1.00 | none | low 299 + high 299 (299): double-counted |
| X = 0.1, Y varying | 39 of 49 | lead 26, r = −0.00 | none | 274 + 274 (274): double-counted |
| X = 5.000000000000004 (constant growth) | 16 of 49 | lead 26, r = 0.00 | none | 274 + 274 (274): double-counted |
| X = 0.1 ×298, then 0.2, 0.0 | 39 of 49 | lead 1, r = 0.02 | none | 298 + 299 (299): double-counted; "high" fitted (slope 2.8) |
| X = 0 or 3 (controls) | 0 of 49 | none (correct) | none | — |
| `extra.py` flat sweep (36 comparisons) | — | 24 of 36 show a finite peak | 0 | — |

In 7 of the `round5.py` cases, the rolling-correlation series contained ±inf, from 10 to 139 windows each.

**Root cause.**
- **Correlation of rounding residue.** `cross_correlation` used `Series.corr`, which centres each window by its computed mean. For 0.1 repeated, that mean is not exactly 0.1, so the centred values are about ±1e-17 rather than 0. Pearson's ratio of such residue is defined and arbitrary: anything up to ±1, or ±inf in pandas' rolling implementation. Exact zeros and integers centre exactly, so they gave NaN, which is why the reviewer's controls behaved.
- **Peak selection.** `peak_lag` then took the largest finite |r|, which is residue.
- **Regime buckets.** `threshold_link` used `x <= q20` for low and `x >= q80` for high. When q20 = q80, those select the same months, so the buckets overlapped.
- **The rest of the path agreed with the defect.** The bucket check counted distinct values (`nunique`). The split-sample, annual and recent-window checks used `Series.corr` too.

**Changes made and justification.**
1. **One rule for "constant".** `nulls.is_constant`: a window is constant when max − min ≤ 1e-10 × max |value|, which includes exact zeros. `nulls.pearson` and `leadlag.corr` return NaN for such windows. The rule now governs:
   - `cross_correlation`
   - `rolling_link_strength` (constant windows masked; non-finite values removed)
   - `threshold_link` (the bucket "varies" check and the bucket correlation)
   - `split_sample_check`, `nonoverlapping_corr` and the Link Screen's recent-window correlation
   - `nulls.lag_corrs` (item 1a)

   **Why 1e-10.** It is about six orders of magnitude above double-precision rounding (about 2e-16 per operation) and far below the precision of any published series. It is relative, so it does not depend on units. The overcorrection tests show that series varying at a relative spread of 1e-9 keep their correlations and their planted 12-month lead.
2. **Tied regime boundaries.** When q20 and q80 coincide (by the same rule), the buckets are X below, at and above the tied value. That is a partition: every month is in exactly one bucket. The panel caption says so, instead of describing 20–60–20 buckets. I chose a partition rather than withholding the regime check, because a v0.2.6 test (`test_regime_check_reports_constant_buckets_instead_of_fitting`) validated showing a constant bucket as "no slope". The partition keeps that behaviour and removes the double counting; the v0.2.6 test is unchanged and passes. Untied buckets are unchanged.
3. **No correlation, no band.** See item 1c.

**Observed after (v0.2.7).**

| Case | Finite leads | Panel |
|---|---|---|
| flat_growth vs CPI | 0 of 37 | "Lead–lag scan unavailable: X is constant over every lead with 24+ overlapping months (37 leads), so no correlation is defined." |
| flat_growth vs itself | 0 of 37 | "…X and Y are constant…" |
| 0.1 / 0.2, 0.1 / varying, constant growth, 0, 3, 12.96 | 0 of 49 | named constant series; no p; no regime table |
| 0.1 ×298, then 0.2, 0.0 | 2 of 49 (leads 0–1 genuinely vary) | weak lead 1 shown; regime: "at 0.1" bucket of 298 months, no slope; caption explains below/at/above |
| `extra.py` flat sweep | — | 0 of 36 show a peak |

Rolling ±inf: 0 in every case.

Every legitimate case keeps exactly the same lead, r and p as on v0.2.6. These are: a planted 12-month lead, a near-constant varying X (5 + 1e-6·z), identical series, alternate months, a missing month, a half-constant X, integer ties, positive-only overlap, and length 24 (`round5_diff.json` in the evidence pack).

**Exact reproduction.** From the evidence pack, with `<root>` an unpacked release:

```
python3 -I scripts/round5.py <root> --out out                  # every case above, through the real callback
PYTHONPATH=<root>/src python3 reviewer/external.py out-ext     # reviewer's CSV probe, unmodified
PYTHONPATH=<root>/src python3 reviewer/boundaries.py out-bnd   # reviewer's boundary probe, unmodified
PYTHONPATH=<root>/src python3 reviewer/extra.py out-extra      # reviewer's flat sweep, unmodified
```

**Regression evidence.** Tests in `tests/test_v027_regressions.py`:
- `test_flat_growth_csv_shows_no_descriptive_peak` (through the app, with the reviewer's integer-block CSV)
- `test_constant_decimal_has_no_correlation_at_any_lag` (8 constants × X/Y)
- `test_both_decimal_constants_via_callback`
- `test_rolling_correlation_*`
- `test_tied_quantile_buckets_partition_the_sample` (4 tie patterns)
- `test_tied_buckets_via_callback_are_described`
- `test_split_sample_and_annual_checks_*`
- `test_link_screen_is_inconclusive_for_a_constant_decimal_series`

These fail on v0.2.6 and pass on v0.2.7. Controls that pass on both:
- `test_constant_zero_and_integer_controls_stay_undefined`
- `test_untied_buckets_are_a_partition`
- `test_legitimate_correlations_are_unchanged` (equal to pandas within 1e-12)
- `test_near_constant_but_varying_series_keep_their_planted_lead` (relative spreads 2e-7, 1e-8 and 1e-9)
- `test_identical_series_keep_r_one_at_lag_zero`
- `test_sparse_and_gapped_inputs_still_scan`
- `test_demo_planted_pair_still_renders`

**Remaining limitations.**
- A series whose genuine variation is below 1e-10 of its magnitude is treated as constant. No published economic series is recorded at that precision.
- A window can be constant except for a few months. Its correlation is then defined, and it rests on those few months; the "two late decimals" case shows r = 0.02 at lead 1 from two varying values. That is arithmetically correct, but fragile. The pointwise band and the search-corrected test (unavailable here: 47 of 49 lead correlations are undefined) are the guard. No minimum-variation rule was added, because it would be a new statistical criterion.
- The Event Lab ranks ties at the top of the real-time quantiles, so a constant signal falls in the top bucket. Its buckets are a partition and never overlap, so this is a convention, not this defect. It is unchanged.

## Item 1a (adjacent, found in remediation) — a p-value for a constant series

**Expected.** The search-corrected test is unavailable whenever a lead correlation is undefined.
**Observed before.** `leadlag.peak_significance(z, Y = 12.96 × 300 months, max_lag = 30, n_perm = 49)` returned `p_familywise = 0.52`, `lag = 21`, `stat = 5.6e-17`, `null_95 = 7.9e-17`. A sweep of `nulls.peak_test` over 58 constants, each as X and as Y (116 runs, 49 null draws, leads 0–30), gave 1 finite p (Y = 12.96). The other 115 were unavailable, for reasons that depended on rounding: 23 because the prewhitened correlations were undefined, the rest because 1 to 31 of the 31 lead correlations were undefined.
**Root cause.** `nulls.lag_corrs` (numpy) computes the same residue ratio. v0.2.5's guards reject non-finite values only.
**Change.** `lag_corrs` sets a lag to NaN when its X window (per surrogate row) or Y window is constant by the shared rule. The existing guards then return unavailable. Nothing else in `peak_test` changed.
**Observed after.** Every run in the same sweep, and all 112 runs of the regression test (56 constants × X/Y), are unavailable for one stated reason: "31 of 31 lag correlations are undefined". A near-constant varying input (5 + 1e-6 noise) keeps its p.
**Reproduction.** `python3 -I scripts/constant_sweep.py <root> --out out` (the 116-run sweep and the wrapper call); `tests/test_v027_regressions.py::test_constant_y_never_gets_a_search_corrected_p_value` and `::test_significance_test_is_undefined_for_every_constant_decimal`.
**Remaining limitations.** None known for constant inputs. Because `nulls.py` is hashed by all three Monte Carlo studies, all three were rerun (below).

## Item 1b (adjacent) — infinite rolling correlations

**Observed before.** `rolling_link_strength` returned ±inf for windows of a constant 0.1, 1.1 or 12.96, and also of a constant 3.0: unlike the pairwise path, pandas' rolling arithmetic does not centre integers exactly. In the `round5.py` panel cases, 7 rolling series contained infinite windows, from 10 to 139 each. Directly, a 300-month constant gave 121 (0.1), 155 (1.1), 143 (3.0) and 167 (12.96) infinite 120-month windows; 0.0 gave none. On v0.2.7 every count is 0 (`constant_sweep.json`).
**Change.** Windows where X or Y is constant by the shared rule are masked, and any remaining non-finite value is removed. Values elsewhere are pandas' own: they are equal to the unmasked rolling correlation, which is tested.

The screenshots then showed a second, related defect. When fewer than two windows have a correlation, the chart is empty: on v0.2.6 because ±inf is not drawn, on v0.2.7 because a line needs two points. Neither release explained why. When fewer than two windows qualify, the panel now says so, with the count, as every other part of the panel does: "Rolling correlation unavailable at lag 0m: 1 of the 120-month windows have 80+ overlapping months in which both X and Y vary (a line needs at least 2)".
**Reproduction.** `test_rolling_correlation_is_never_infinite`, `test_rolling_correlation_masks_only_constant_windows`, `test_empty_rolling_chart_is_explained`; the `round5.py` column "rolling ±inf"; `screenshots/leadlag_tied_v0.2.*.png`.

## Item 1c (adjacent) — a band from residue autocorrelations

**Observed before.** For a constant decimal, pandas reports autocorrelations of exactly 1.0 (residue), and `effective_n` multiplies them. On v0.2.6 this band accompanied the residue correlations of Finding 1: for X = 0.1, Y = 0.2 at max lag 12, all 25 lags (−12 to +12) had a residue r *and* a band computed from residue. Once Finding 1 makes those correlations NaN, the band would have remained at leads with no correlation. This is not a separately visible v0.2.6 defect; it is the part of the same path that the fix had to cover.
**Change.** A lead with no correlation has no n_eff and no band (NaN). Bands for leads with a correlation are computed exactly as before (tested).
**Observed after.** X = 0.1, Y = 0.2: 25 of 25 lags have neither a correlation nor a band (`constant_sweep.json`).
**Reproduction.** `test_no_correlation_means_no_band`; `python3 -I scripts/constant_sweep.py <root> --out out`.

---

## Finding 2 — insufficient directional overlap diagnosed as a constant series

**Expected.** When no lead can be scanned, the panel says why, and distinguishes four cases:
- too few overlapping months in either direction
- overlap only where Y comes first, so X never leads Y in this window
- a constant X and/or Y, named
- any other undefined case

The Link Screen verdict does the same, in short form.

**Observed before (v0.2.6).** With `old_history.csv` as Divisia, X = S&P 500 growth, Y = Divisia growth, start 1960, max lag 36:
- each series has 107 distinct values
- Y ends 2017-11; X starts 2017-12
- 13 lags (−24 to −36) have 24+ overlapping months; there are no usable leads
- the panel said "no lead has a defined correlation (a series is constant over the window)"

Reversed, the scan renders 13 leads (peak lead 25, r = −0.59). The same misdiagnosis appeared for the synthetic negative-only overlap: 25 lags, 40 and 32 distinct values.

**Root cause.** `lead_lag_panel` chose between two messages on whether the whole cross-correlation table was empty. `peak_lag` searches only k ≥ 0, so a table with only negative lags fell through to the "constant" message. `evaluate_links` had the same single message.

**Changes made and justification.** `leadlag.no_lead_diagnosis(x, y, ccf, max_lag)` classifies the four cases:

| Case | How it is detected |
|---|---|
| `no_overlap` | no lag in either direction has 24 overlapping months |
| `y_first_only` | leads have no rows; negative lags do |
| `constant` | X and/or Y is constant by the shared rule over every lead with 24+ months |
| `undefined` | any other case |

The panel shows the full text, with counts, the lag range and both spans. It suggests swapping X and Y for `y_first_only`, and choosing another start or series otherwise. The Link Screen verdict uses the short form, for example "inconclusive: X never leads Y in this window". The too-short message keeps v0.2.6's wording ("fewer than 24 overlapping months at every lead") and adds "and lag (−m to +m; …)". The v0.2.6 test asserting that wording is unchanged and passes.

**Observed after.**
- **old_history S&P→Divisia:** "Lead–lag scan unavailable: X never leads Y with 24+ overlapping months in this window. Only 13 lags (−24 to −36) overlap, all with Y first: X covers 2017-12 to 2026-10, Y covers 2009-01 to 2017-11. Swap X and Y to scan Y leading X."
- **Reversed:** unchanged (13 leads, lead 25, r = −0.59). The search-corrected test is unavailable there, with "longest run of consecutive observed months is 0 (< 48)". The two series never share a month, and the test aligns months before lagging. This is unchanged and correct.
- **Constant inputs:** the series is named.
- **Lengths 0, 1 and 23, and all-missing:** the too-few-months message, never "constant".

**Exact reproduction.** `round5.py` (cases "F2 …", "negative-only overlap", "positive-only overlap", "length …"); `PYTHONPATH=<root>/src python3 reviewer/external.py out` (rows 3–4).

**Regression evidence.** These fail on v0.2.6:
- `test_y_first_overlap_is_not_called_a_constant_series`
- `test_negative_only_overlap_via_callback`
- `test_link_screen_names_y_first_overlap`

These controls pass on both:
- `test_reversed_selection_scans_the_thirteen_leads`
- `test_positive_only_overlap_still_scans`
- `test_too_short_is_reported_as_too_short`

These test new interfaces:
- `test_diagnosis_names_the_constant_series` (X, Y, both)

**Remaining limitations.** The diagnosis reports why no lead exists. It does not run the reversed scan for the user: swapping X and Y is a different question, and the user should ask it deliberately.

## Item 3 (found in screenshots) — clipped scan title

**Observed before.** The bold first line of the scan title ("Cross-correlation scan") lost its top few pixels. This is visible in the v0.2.6 evidence pack (`leadlag_planted30.png`) and in this round's screenshots of both releases. v0.2.6 fixed the subtitle wrapping; the anchor (`y = 0.985`, top-anchored) still let the first line cross the top edge.
**Change.** The title is anchored to the container's top edge with 12 px of padding, and the top margin grows by 8 px. The text and line breaks are unchanged.
**Observed after.** `screenshots/leadlag_*_v0.2.7.png`, taken from the delivered archive.

---

## Granger: is the descriptive-only treatment still defensible?

**Yes, for this release.** I assessed it independently; no newly demonstrated defect requires a redesign.

**Evidence.**

| Run | Rate | Wilson 95% |
|---|---|---|
| Shipped study | 85/500 = 17.0% | 14.0–20.5% |
| Reviewer's fresh run, round 4 | 58/300 = 19.3% | 15.3–24.2% |
| Reviewer's fresh run, round 5 | 59/300 = 19.7% | 15.6–24.5% |
| The two fresh runs pooled | 117/600 = 19.5% | 16.5–22.9% |
| All three pooled | 202/1100 = 18.4% | 16.2–20.8% |

All intervals overlap. Nothing suggests the rate has changed. The rerun inference study (below) reproduces 85/500 exactly, because the Granger path is untouched.

**Why it remains defensible.**
- The table is labelled descriptive, and its error rate is stated at the point of use.
- It feeds no verdict, ranking, Arena score or gate.
- The Holm family the app displays is the family the study measures (since v0.2.5).
- Calendar handling is invariant (since v0.2.6).

**One wording correction.** The note said "roughly 17–19%", and the round-5 point estimate (19.7%) exceeds that. It now says "roughly 17–20%". This is a disclosure correction, not a change of method, threshold or family.

**Where it would stop being defensible.** If Granger results were promoted into any verdict, ranking or headline claim. The redesign options and pre-registered acceptance criteria stay in ADR 0013, which remains *Proposed*.

## Monte Carlo studies

`nulls.py` and `leadlag.py` changed, so the provenance check requires fresh runs of all three studies (lag screen, application path, inference checks). The settings are unchanged: seeds, replications, 499 draws, pw_iaaft, and the size ≤ 0.07 / power ≥ 0.85 criteria. Their simulated inputs are never constant, so the rule cannot apply to them.

All three studies were rerun with unchanged settings on the final `nulls.py` (`209383d1…`) and `leadlag.py` (`3ead92ef…`), and compared with the v0.2.6 results row by row:

| Study | Rows | Rows that differ (all columns except wall-clock seconds) | Recorded source hashes |
|---|---|---|---|
| `mc_lag_screen` (method selection; 1,000 size and 300 power replications per cell) | 399 | **0** | nulls.py: current |
| `mc_application_path` (app entry point, dated inputs incl. a dropped month) | 15 | **0** | nulls.py, leadlag.py: current |
| `mc_inference_checks` (Granger, Diebold–Mariano, local projections) | 16 | **0** | nulls.py, leadlag.py, scoring.py, localproj.py: current |

Every rejection count, rate and interval is therefore the v0.2.6 value. That includes default-method size (maximum 0.063), application-path size and power (all criteria met), and the Granger rate on overlapping y/y (85/500 = 0.170). Only the `seconds` column of the lag screen differs, because it ran beside other work. This is the expected result: the shared rule changes only constant windows, and no simulated series is constant.

## Live data (Gate 4)

**UNVERIFIED.** No authenticated FRED/ALFRED request was made. No synthetic fixture, public revised observation, mocked transport or unauthenticated request is presented as live validation. `augur verify-live` reports NOT RUN (exit code 2) for this release's fingerprint.

These expectations stay documented, unchanged since v0.2.3:
- **Unit drift.** A unit-drift failure on BOGMBASE and INDPRO is expected on the first credentialed run. The catalog records "Millions of Dollars" and "Index 2017=100" (`docs/data-provenance.md`). The cause will be established from that run, not assumed here.
- **Vintage limitation.** Observations older than ALFRED's archive carry the first *archived* vintage date, which delays them. The size of that delay has to be measured in the first credentialed run.

The empirical-claims restriction stands.

## What changed in the code

| File | Change |
|---|---|
| `analytics/nulls.py` | `CONSTANT_RTOL`, `is_constant`, `pearson`; `lag_corrs` masks constant windows |
| `analytics/leadlag.py` | `corr` (shared rule), used for the scan, regime, split-sample and annual correlations; `rolling_link_strength` masks constant windows and non-finite values; `threshold_link` partitions tied buckets and reports `tied_at`; no band without a correlation; `no_lead_diagnosis`; `_lagged` (one grid shift, so the `.shift(` ratchet allowance is unchanged) |
| `model.py` | Link Screen verdict uses the diagnosis; recent-window correlation uses the shared rule |
| `views.py` | scan title anchored to the container's top edge with 12 px padding (its first line was clipped on v0.2.6 and v0.2.7 drafts) |
| `app/app.py` | panel uses the diagnosis; regime caption describes the buckets actually formed; the rolling chart explains when fewer than two windows qualify; Granger note says 17–20% |
| docs | this report, CHANGELOG, ADR 0010/0012/0013, methodology (both copies), statistical validity, README |
| validation | `tests/test_v027_regressions.py`; Gate 2 list; release policy lists this report |

No test, threshold or gate was weakened. The `.shift(` and `.diff(` ratchet allowances are unchanged.
