# Remediation map — v0.2.8

v0.2.8 is a remediation-only release, and feature development stays frozen. It answers the three findings and the publication block from round 6 of independent validation of v0.2.7 (recommendation: HOLD). While tracing them I found one more defect, in the significance test, and corrected it.

**Starting point.** Every finding was reproduced against the unchanged v0.2.7 archive (`5eb2fd7f…`, package source `d0535a4b…`) before any change, using the reviewer's probes unmodified. The original evidence and every prior archive are preserved.

**Tests.** `tests/test_v028_regressions.py` holds 80 tests and uses only interfaces v0.2.7 also has, except where marked, so one file runs against both releases:

| Group | On v0.2.7 (release pins) | On v0.2.8 |
|---|---|---|
| `fails_on_v027` | 23 fail | 23 pass |
| Controls | 54 pass | 54 pass |
| `v028_interface` (helpers new in v0.2.8) | cannot run | 3 pass |

`tests/test_release.py` has three new negative tests.

**Live data.** Authenticated FRED/ALFRED (Gate 4) remains **NOT RUN**. Nothing here is live evidence.

| Item | Severity | Status in v0.2.8 |
|---|---|---|
| R6-01 Calendar alignment loses dates; the selected lead changes | High | Confirmed, fixed throughout |
| R6-02 Impossible rolling correlations | High | Confirmed, fixed; wider than reported |
| R6-03 Lines drawn through missing data | Medium | Confirmed, fixed in the rolling chart and three other charts |
| R6-04 (found here) Significance test depends on the data's units | Moderate | Fixed; Monte Carlo rerun; one ungated limitation moved |
| Publication: private identifiers in policy and test fixtures | Blocking for publication | Fixed; reviewer's guard passes |
| Granger descriptive-only treatment | — | Unchanged; still defensible |

## Where I agree with the review, and where I qualify it

- **All three findings reproduce**, on Linux, with the release pins (pandas 3.0.5, NumPy 2.5.3). The reviewer's code pointers are correct.
- **R6-01 is wider than the lead–lag grid.** An instrumented run of v0.2.7 (every `pd.concat(axis=1)` and `Index.union` compared with the exact set union) found four sites losing dates during its own test suite. They were the lead–lag grid, the significance test's contiguous run, the Event Lab sample and an Event Lab count.
- **R6-01 changed results at only one of those sites.** The pandas defect drops only the dates after the shorter series ends, where that series has no value. The other three sites then drop those rows anyway, so no result changed. The lead–lag grid shifts X forward into those months, so there the loss removed real pairs. That one site feeds the scan, peak, rolling chart, regime table, Link Screen and Granger display.
- **R6-02 also produces plausible wrong values, not only impossible ones.** At scale 1e-7 every v0.2.7 rolling value was inside [−1, 1], yet the values were wrong by up to 0.50: shown 0.00–0.95, where the true values are 0.44–0.57. A range check alone would not have caught it.
- **R6-03 affected three more charts.**
  - the money-growth benchmark: 108 missing months bridged on the reviewer's gap CSV
  - the Observatory Inflation sparkline: across the unpublished October 2025
  - the Arena forecast chart: three traces, across October 2025
- **Platform differences in the counts.** On Linux, v0.2.7's self-comparison had 351 of 461 windows out of range (−63.5 to +67.9). The reviewer's Windows run had 332 (−60.6 to +75.9). Both are rounding residue of the same cancellation.
- **The reviewer's synthetic CSVs regenerate exactly here.** They are byte-identical to the reviewer's probe output on Linux. The reviewer's Windows copies differ in the last bit of 25 of 456 values (platform `exp`), which changes no result.

---

## R6-01 — Calendar alignment loses dates and changes the selected lead

**Expected.** The lead–lag calendar is the union of both series' months, whatever their order, length, overlap or datetime resolution. Every lag pairs each Y month with X from k months earlier whenever both are observed, including after either series ends.

**Observed in v0.2.7.**

*The pandas defect* (`date_minimal.py`; `union_map.py`, 3,024 alignment cases per environment):

| Environment | Shorter-first nested union | Failing cases |
|---|---|---|
| pandas 3.0.5 | 300 of 312 months (all of 2020 lost) | 18. Only `concat(axis=1, sort=True)` and `union(sort=False)`, only for nested shorter-first regular monthly or quarterly indexes that carry a `freq` and share a resolution |
| pandas 2.2.3 | 312 months | 90. A different pandas defect: unions of daily microsecond-unit indexes collapse to 4 rows |
| pandas 3.1.2 | 312 months | 0 |

Indexes without a `freq` were correct in every case.

*Effect on Augur* (`grid6.py`; release pins):

| Case | Incorrect leads (of 37) | Peak | Calendar end |
|---|---|---|---|
| Planted pair, equal resolution | 36 | — | — |
| Reviewer CSV, equal resolution | 36 | lead 17, r = 0.205821 (reference: lead 15, r = 0.222364) | Dec 2025 (reference: Sep 2026) |
| Mixed resolution | 0 | — | — |

Rolling windows at lead 17 also fell short: 297 where the reference has 306.

*Alignment audit.* Four sites lost dates: `leadlag._grid`, `nulls.contiguous_pair`, `events.conditional_outcomes` and `app.py`'s Event Lab count. Only the first changed a result (see above).

**Root cause.**
- pandas' freq-aware fast path for index unions returns too few dates when the first index is a strict subset of the second (pandas 3.0.5).
- Augur aligned dated series with `pd.concat(..., axis=1, sort=True)`, which takes that path, then reindexed to the span it returned, so the lost months never came back.

**Remediation.**
- `augur.align`:
  - `union` computes the sorted union of all inputs with numpy on integer nanosecond timestamps, with no pandas index fast path.
  - `outer` places each series on that union by exact-date `reindex` and builds the frame from arrays, so the constructor does no further alignment.
- Every column-wise `pd.concat` and every `Index.union` on dates in the package now goes through it: 26 call sites in 14 modules, including the Arena backtest, local projections, release calendar, transforms and credit.
- Two kinds of site are left alone:
  - `DataFrame({...})` constructions whose inputs already share one index (nothing to unite);
  - Series arithmetic, which is correct in every case of the union map.
- A source ratchet fails on any new direct alignment.
- A dependency change was considered and rejected. pandas 3.1.2 shows neither defect, but pandas 2.2.3 has its own, and a pin would protect only the versions tested. `augur.align` is correct in all five environments tested, whatever pandas does.

**Observed in v0.2.8.**

| Check | Result |
|---|---|
| `align` against exact set unions | 640 of 640 cases correct on every environment tested (8 shapes × 4 frequencies × 5 resolution pairs × with/without `freq` × both orders) |
| `grid6.py` | 0 incorrect leads in all 8 cases; the reviewer's CSV gives lead 15, r = 0.222364; the calendar ends Sep 2026 |
| Planted pair, every lag from −36 to +36 | count and correlation equal a direct year-month lookup (to 1e-12) |
| Alignment audit | no site loses a date in the suite, the callback sweep or the reviewer's rolling probe |

**Forecast scoring is unaffected.** The reviewer's `scoring_retest.py` produces byte-identical outputs on v0.2.7 and v0.2.8 (143 model rows, scoring dates, exclusions, plateau ledger). Its ranks, counts, first and last dates and all three origin hashes equal the reviewer's results in both Windows environments; scores agree to within 2e-13.

**Regression coverage.**
- `test_grid_keeps_months_after_a_shorter_first_series_ends` (fails on v0.2.7)
- `test_grid_keeps_the_whole_calendar_for_every_shape` (46 controls: nested, same start, same end, partial, disjoint and equal shapes × 4 resolution pairs × both orders)
- `test_every_lag_matches_a_month_key_reference` (positive, negative and zero lags)
- `test_reviewer_csv_recovers_lead_15`
- `test_contemporaneous_sites_lose_no_jointly_observed_month` (control)
- `test_no_direct_datetime_alignment_left_in_source`
- `test_align_*` (interface)

**Reproduction.**
```
python3 date_minimal.py <out>                                   # reviewer, pandas only
PYTHONPATH=<root>/src python3 grid6.py <out>                    # reviewer (needs rolling_gap.csv in <out>)
python3 -I scripts/union_map.py <out.json>                      # which pandas operations lose dates
python3 -I scripts/align_check.py <root>/src <out.json>         # augur.align against exact unions
PYTHONPATH=<root>/src:scripts python3 -m pytest -p alignment_audit   # with AUGUR_ALIGN_AUDIT=<out.json>
```

**Remaining limitations.**
- Series arithmetic and same-index `DataFrame` constructions still use pandas alignment. Both are correct in every tested case, but pandas defects elsewhere cannot be ruled out in general.
- The suite now asserts calendar completeness at the alignment helper and in the lead–lag grid.

## R6-02 — Rolling correlations outside [−1, 1], and wrong values inside it

**Expected.**
- Every rolling correlation lies in [−1, 1]. A varying series against itself gives +1.
- Values agree with an independently centred calculation. Negatively related series give negative values.
- Exact constants stay unavailable.
- Each 120-month window needs at least 80 jointly observed months.

**Observed in v0.2.7** (`rolling6.py`, `grid6.py`; release pins):

| Case | Result |
|---|---|
| Near-steady 5% growth against itself | 351 of 461 windows outside [−1, 1], from −63.53 to +67.90; all 461 off by more than 0.01 |
| Distinct series, scale 1e-5 | error up to 4.8e-5 |
| Distinct series, scale 1e-7 | every value inside [−1, 1] but wrong by up to 0.50 (shown 0.00–0.95; true 0.44–0.57) |
| Distinct series, scale 1e-8 | 127 of 209 outside, from −50.67 to +61.71 |
| Distinct series, scale 1e-9 | 143 outside, from −4,645.7 to +4,964.5 |

pandas 2.2.3 gives the same values. pandas 3.1.2 does not: its rolling correlation is accurate on these cases (as the reviewer also found), so v0.2.7 was right or wrong depending on the installed pandas. Ordinary-scale data were accurate (error 5e-15).

**Root cause.** pandas' rolling `corr` computes cov/(sd·sd) from running sums: E[xy] − E[x]E[y]. When the level is large relative to the variation, that difference cancels nearly every significant digit. pandas 3.0.5 and 2.2.3 compute it this way; pandas 3.1.2 evidently does not. v0.2.8 no longer depends on which.

**Remediation.**
- `rolling_link_strength` computes each window directly. It takes the months in (t−120, t] where both x[t−k] and y[t] are observed, requires at least 80, and applies the module's two-pass `nulls.pearson` (centre within the window, then multiply).
- The constant-window rule and the minimum-window rule are unchanged.
- No clipping, no threshold change, no suppression.

Adjacent calculations were measured on the same near-constant data:

| Calculation | Error | Status |
|---|---|---|
| pandas rolling std (Welford) | ≤ 2e-6 relative at scale 1e-9 | no change needed |
| `Series.autocorr` | ≤ 1e-13 | no change needed |
| Lag correlations and the significance test | at scale 1e-9: cross-correlations stable to 4e-8, test statistic (after R6-04) to 7e-9 | no change needed for precision |
| Backtest rolling sums and means | accurate | no change needed |

The last of these checks exposed R6-04 below.

**Observed in v0.2.8.**

| Case | Result |
|---|---|
| Self-comparison | all 461 windows equal 1.0 |
| Distinct series, scales 1 to 1e-9 | agree with the reviewer's compensated reference to ≤ 9.6e-13; no windows missing |
| Reviewer gap CSV | lead 15, 308 eligible windows, all shown; maximum error 3.3e-16 |
| Ordinary scale | equal to pandas within 1e-12 (control) |

**Regression coverage.**
- `test_rolling_self_correlation_is_one`
- `test_rolling_matches_centred_reference_at_small_scales` (8 cases, both signs)
- `test_rolling_matches_centred_reference_at_ordinary_scale`
- `test_rolling_is_bounded_and_unchanged_at_ordinary_scale`
- `test_rolling_window_rules_are_unchanged` (80-month minimum, missing months, constants)

**Reproduction.**
```
PYTHONPATH=<root>/src python3 rolling6.py <out>
PYTHONPATH=<root>/src python3 grid6.py <out>
```

**Remaining limitations.**
- Variation below about 1e-10 of the level is treated as constant (the v0.2.7 rule).
- Between that point and about 1e-9, precision is limited by the data's own representation, not by the method.

## R6-03 — Lines drawn through periods without data

**Expected.**
- A line never joins two observations across missing periods.
- An isolated value is visible, at its own date.
- Hover shows only real values.
- A chart with no usable values says why.

**Observed in v0.2.7.**
- **Rolling chart, reviewer's gap CSV.** One SVG path joins July 1999 to November 2011 (`render_gap.py`) across 147 months; rendered here, Sep 1999 to Jan 2012 under the pins.
- **Served-trace audit** (`trace_gaps.py`: every line in the initial layout and in every callback response, for every option): 22 traces bridged 421 missing periods in four charts:

| Chart | Bridged |
|---|---|
| Rolling correlation | 147 months |
| Money-growth benchmark | 108 months (Divisia) |
| Observatory Inflation sparkline | Sep → Nov 2025 |
| Arena forecast chart | 3 traces × 6 responses, Sep → Nov 2025 |

**Root cause.**
- `rolling_fig` and the lending-chain panel called `dropna()` before drawing.
- Elsewhere, a missing period is simply an absent row, which Plotly joins.
- The Arena chart is keyed by observation month, and its band was drawn as one polygon.

**Remediation.**
- `views.with_breaks` reinserts every missing period of a series' own regular calendar (monthly, quarterly or annual month-starts; 7-day weeks) as an empty value. Daily trading-day series are left as they are.
- `line()` and `sparkline()` use it with `connectgaps=False`, and `line()` draws isolated values as markers.
- `rolling_fig` and the lending chain no longer drop values. The rolling chart trims only empty windows at either end.
- The Arena forecast chart puts rows on the complete monthly calendar and draws one band polygon per uninterrupted run.
- The Arena rolling-ratio chart was inspected and left unchanged: it is forward-filled by design, and its `dropna` removes only leading values.

**Observed in v0.2.8.**
- Served-trace audit: 0 of 276 traces bridge a missing period.
- Rolling chart rendered from the release's own function: 2 SVG subpaths with the break visible (v0.2.7: 1 subpath).
- Hover appears only on real values, and an isolated value is a marker at its own date.
- When fewer than two windows qualify, the panel says so (v0.2.7 behaviour, kept).
- Before and after screenshots and traces are in the evidence pack.

**Regression coverage.**
- `test_rolling_chart_breaks_across_missing_windows` (gaps of 1 and 147)
- `test_isolated_rolling_value_keeps_its_date`
- `test_rolling_chart_from_the_reviewer_csv_breaks`
- `test_arena_forecast_chart_breaks_at_a_missing_month`
- `test_every_served_line_keeps_its_gaps` (decodes Plotly's typed arrays; an earlier draft silently skipped them, and that draft passed on v0.2.7)
- `test_with_breaks_monthly_weekly_daily`

**Reproduction.**
```
python3 -I scripts/trace_gaps.py <root>/src rolling_gap.csv <out.json>
python3 -I scripts/render_rolling.py <root>/src <out-dir> <tag>
```

**Remaining limitations.**
- Daily series are drawn on their own observation dates. A multi-day outage in a daily series is joined, as is conventional for trading-day data.

## R6-04 (found in remediation) — The significance test depended on the data's units

**Expected.** Correlation is unchanged by a change of units or level. So must be the search-corrected test built on it: the same prewhitening order, statistic and p-value.

**Observed in v0.2.7.** 60 independent AR(0.9) null pairs (n = 300), each tested again after rescaling the data:

| Change of units | AR order changed | Largest p-value change | 5% decisions flipped |
|---|---|---|---|
| ×100 | 60 of 60 (all to the maximum, 24) | 0.65 | 3 |
| ×0.01 | 17 of 60 | 0.35 | 0 |
| Level offset | none (the data are centred first) | — | — |

On the demo data one Link Screen link moved: SLOOS → loan growth, p 0.374 → 0.320, with the tested lead moving from 27 to 2. All seven verdicts are unchanged.

**Root cause.** `fit_ar` chose the prewhitening order by AIC. It scored order 0 on all n observations and order p on its own n − p residuals. Rescaling the data by s adds 2·log(s) to every log variance, multiplied by a different sample size per candidate. The comparison between orders p and 0 therefore shifts by 2·p·log(s).

**Remediation.**
- Every candidate order is scored on the same estimation sample (observations pmax..n−1), the standard requirement for comparing information criteria.
- The method (pw_iaaft), null, draws, lag cap, threshold and acceptance criteria are unchanged.

**Observed in v0.2.8.** In 60 of 60 pairs, the order and p-value are identical across ×1, ×100, ×0.01, +1000 and ×1e-6 + 5. For AR(0.9) data the chosen order is now mostly 1, the true order.

**Monte Carlo studies** (all three rerun: newly generated trials, same seeds and settings as v0.2.7):

*Lag screen:* 160 of 399 rows changed, all in the AR-based methods (sieve 45, pw_iaaft 40, pw_phase 38, prewhiten 37). The phase, circular and legacy rows are identical.

| Measure (pw_iaaft) | v0.2.7 | v0.2.8 | Criterion |
|---|---|---|---|
| Gated size, max over 18 stationary cells | 0.063 | 0.062 | ≤ 0.07 |
| Gated power, min (corr ≈ 0.4, n ≥ 300) | 0.993 | 0.993 | ≥ 0.90 |
| Level-shift size (ungated, documented limitation) | 0.056–0.070 | 0.056–0.088 | — |

At n = 120 the level-shift size is now 0.088 [0.072–0.107]. A likely reason is that the unit-dependent order selection had over-fitted high AR orders, which partly absorbed the shift. It is reported in statistical-validity.md, not hidden.

*Application path:* 5 of 15 rows changed. Overlapping-y/y size with complete data went from 18/300 to **21/300 = 0.070** [0.046–0.105]. That is exactly at the pre-registered ceiling: the criterion (≤ 0.07) is met, with no margin. Power is ≥ 0.89 in every cell, against ≥ 0.85.

*Inference checks:* 0 of 16 rows changed. Granger, Diebold–Mariano and local projections do not use `fit_ar`, and Granger stays at 85/500.

**Regression coverage.**
- `test_significance_test_does_not_depend_on_units` (×100 from scale 1; ×0.01 and ×1e-6 from percent scale)
- `test_significance_test_does_not_depend_on_level` (control)

**Other change in prior tests.** One v0.2.6 test pinned an incidental demo outcome: that the test's best lead (6) differed from the displayed peak (17). After the correction the test's best lead on that window is 17. Its assertions on the lag cap are unchanged. The pin now states the corrected outcome, and the title's 'differs' sentence has its own test (`test_title_says_when_the_tests_best_lead_differs`).

**Remaining limitations.**
- The application-path size for overlapping y/y sits at the 0.07 ceiling. A p-value near 0.05 on overlapping year-over-year rates is weak evidence.
- The ungated level-shift case is somewhat more oversized at n = 120 than v0.2.7 reported.

## Publication — private identifiers in public policy and test fixtures

**Expected.**
- No private identifiers or workspace links in the public tree, including policy definitions and test fixtures.
- Effective negative tests, meaningful secret scanning, and no broad exemptions.

**Observed in v0.2.7.** The reviewer's `repository_guard.py` blocked two files:
- `release/policy.toml`: it named the private terms in order to forbid them;
- `tests/test_release.py`: a sample private-workspace URL and an internal alias.

Both files were exempt from the release verifier. Gitleaks flagged a deliberate dummy key literal at `tests/test_release.py:54`.

**Remediation.**
- `release/policy.toml` now holds only generic rules: home-directory paths on Linux, macOS and Windows, the sandbox mount, credential assignments, 32-hex literals and e-mail addresses. It is the only member exempt from that pattern scan, because it contains the patterns.
- The private identifiers and workspace hosts live in a maintainer-held terms file outside the repository (`AUGUR_PRIVATE_TERMS`; kept in the private Council record). `verify_dist.py`, `build_dist.py` and Gate 6 check every member path and text member against every term, with no exemptions. Matches are reported by term number only.
- Without the file, the check reports **NOT RUN**, never passed.
- The negative tests use an invented firm name and a workspace URL on the reserved `.invalid` domain. The dummy key and the local paths are assembled at run time, so the source holds no key- or path-shaped literal. They still prove detection: a planted note is caught by path, generic pattern and both private terms; terms are caught in the policy file itself and in member names; and the generic checks run without the terms file.
- `SECURITY.md` documents both mechanisms.

**Observed in v0.2.8.** The reviewer's `repository_guard.py`, imported unmodified, was run over the candidate archive with three term sets: generic only, the three terms the reviewer derived from the v0.2.7 policy, and the maintainer's full list. All three: PASS, no member flagged. The same runs on v0.2.7: BLOCKED, as reported. The release verifier with the maintainer's terms: PASS.

**Not rerun: Gitleaks.** Downloading the Gitleaks binary into this workspace was refused by an automated safety check, so the secret scan was not repeated. The literal it flagged no longer exists in the source. Please rerun Gitleaks 8.30.1 on the candidate.

## Granger

The descriptive-only treatment stands. The inference study is unchanged row for row (overlapping y/y, Holm across the displayed lags: 85/500 = 0.170). The table feeds no verdict, ranking, Arena score or gate. Its oversize (17–20% in the shipped and independent runs) is stated at the point of use, and ADR 0013 remains *Proposed*.

## Live data (Gate 4)

**UNVERIFIED.** No credential was available and no authenticated request was made. The workspace cannot reach FRED; its proxy refuses the host. `augur verify-live` reports NOT RUN (exit 2) for this release's fingerprint. Offline fixtures and the synthetic demo are not live evidence. The documented expectations are unchanged:
- a BOGMBASE/INDPRO unit-drift failure on the first credentialed run;
- first-release history older than ALFRED's archive.

## Cross-environment coverage

All of the following run on Linux with Python 3.13.18:

| pandas | NumPy | Note |
|---|---|---|
| 3.0.5 | 2.5.3 | release pins |
| 3.1.2 | 2.5.5 | |
| 3.0.5 | 2.5.5 | |
| 2.2.3 | 2.5.5 | |
| 2.2.3 | 2.2.6 | |

The reviewer's Windows/Python 3.12 platform was not available here and is **unverified**. The matrix (calendar lengths, selected leads, rolling ranges, bridged windows, scoring-date digests, test suites) is in the evidence pack.

## What changed in the code

| File | Change |
|---|---|
| `align.py` (new) | exact datetime union and outer alignment |
| 14 modules | every date alignment through `align` |
| `analytics/leadlag.py` | two-pass rolling correlation |
| `analytics/nulls.py` | AR order on a common sample |
| `views.py` | `with_breaks`, `isolated`; `line` and `sparkline` keep gaps; rolling and lending charts no longer drop values |
| `views_arena.py` | forecast chart on the monthly calendar |
| `scripts/verify_dist.py`, `scripts/build_dist.py`, `scripts/validate.py` | private-term check |
| `release/policy.toml` | generic rules only |
| `validation/statistical/provenance.py` | `align.py` added to the hashed sources of all three studies |
| `tests/test_release.py` | synthetic fixtures |
| `tests/test_v028_regressions.py` | new |
| docs | this report, CHANGELOG, ADR 0010 and 0012, methodology (both copies), statistical validity, SECURITY, README |

No test, threshold, acceptance criterion or gate was weakened. The `.shift(` and `.diff(` ratchet allowances are unchanged.
