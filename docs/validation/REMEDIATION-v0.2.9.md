# Remediation report — v0.2.9 (round 7)

**Scope.** Remediation only; the feature freeze holds. Round 7 of independent validation tested v0.2.8 (archive SHA-256 `7a3d6ad5…`, package source `dcdb5ace…`) and recommended HOLD on four findings. This release fixes all four, and one adjacent defect found while tracing them (R7-05). It also corrects one stale limitation statement. Nothing has been pushed, published or integrated.

**How to read the evidence.** Each finding below follows the same structure: expected, observed on v0.2.8, cause, remediation, observed on v0.2.9, regression coverage, evidence, and remaining limitations. The evidence pack separates four kinds of result:
- *replayed* inputs (the reviewer's seeds and files);
- *fresh* trials (new seeds, generated here);
- *targeted* adversarial cases (selected near a boundary, so they show possibility, not prevalence);
- *archived* results (earlier releases' study outputs).

All before/after comparisons run the same script on the unchanged v0.2.8 archive and on v0.2.9.

## Summary

| Finding | Severity | v0.2.8 (observed here) | v0.2.9 |
|---|---|---|---|
| R7-01 Unavailable tests became adjusted zeros | High | 9 of 9 adjusted zeros at 10, 22, 23 origins; 342 unavailable→number values in 38 of 156 sweep cases; mixed families inherited the last finite value; constant loss differential gave p = 0 | 0; every unavailable test reads n/a with its reason; agreement with an independent reference in every case |
| R7-02 Arena failed with short external histories | High | HTTP 500 in 38 of 156 callback cases (all three targets; h = 6, 12, 24) | 0 of 180 (the same 156 plus 24 interrupted-history cases); every panel renders or explains itself |
| R7-03 Verifier skipped members | Moderate | 20 of 248 positive controls undetected | 0 of 248 |
| R7-04 Discrete data: p-value depended on units | Moderate | p changed in 401 of 2,400 discrete comparisons, 1 decision flip; reviewer's case differs by platform | 0 of 3,360 comparisons change |
| R7-05 Unknown regimes counted as "off" (found here) | Moderate | 133 / 264 months of unknown state in the Response Lab's "off" group | unknown months in neither group |

## R7-01 · Unavailable statistical tests became adjusted zeros

**Expected.** A test that cannot be performed has no p-value, raw or adjusted. No missing statistic may become a significance claim.

**Observed on v0.2.8.** The reviewer's case reproduced exactly: 156 monthly Divisia M4 levels (Jan 2013–Dec 2025) with `augur arena --demo` give 10 common origins. All nine raw DM p-values are missing, and all nine Holm values print `0.0`. The reviewer's boundary sweep (`dm_boundary.py`) reproduced at 10, 22 and 23 origins: 9 adjusted zeros each, none at 24, 33 or 45. My Arena sweep (156 cases: 13 external histories × 3 targets × 3 horizons, plus start options) found 342 unavailable tests turned into numbers, in 38 cases.

Two adjacent defects in the same path:
- **Mixed families.** A NaN sorts last, and Python's `max(running, nan)` returns `running`, so each unavailable member inherited the last finite member's adjusted value. That is a number for a test that never ran.
- **Degenerate DM.** A constant non-zero loss differential has zero long-run variance. The statistic was infinite and the p-value exactly 0, a "perfect" rejection from a degenerate distribution. Identical errors gave 0/0 = NaN, which then fell into the defect above.

**Cause.** Two components were each reasonable alone. The DM test correctly returned NaN below 24 origins. The Holm helper assumed finite input, and its running maximum started at 0 and ignored NaN comparisons.

**Remediation.**
- `leadlag.holm` keeps NaN as NaN. It rejects values outside [0, 1].
- **Family policy.** The family is fixed before the data are seen: every model against naive, and the five displayed Granger lags. An unavailable member therefore stays in the family and is entered as p = 1. A p-value of 1 is valid (super-uniform), so family-wise error control holds whatever made a test unavailable, and a test's failure can never make the others look stronger. This is also exactly what v0.2.8 computed for the finite members, because NaN sorted last; every finite adjusted value is unchanged. The alternative, dropping unavailable members from m, would be less conservative and would make the correction depend on which tests happened to fail. I chose not to use it.
- `scoring.diebold_mariano` returns a reason with every unavailable result. A long-run variance at or below 1e-12 of mean(d²), a scale-free rule, makes the test unavailable, and so do an undefined HLN correction and a non-finite statistic.
- The Arena summary gains a per-model `DM status`. The notes explain unavailability, both when every test is unavailable and when some are. The CLI, the dashboard and the HTML report print `n/a` instead of `NaN`, a blank or `0.0`. A genuine p-value below 0.0005 prints `<0.001` instead of a rounded `0.0`. The Granger table and the report's Link table also print `n/a` for a missing statistic.

**Audit of every caller and related adjustment.** `holm` has three callers: `granger`, `granger_display` and the Arena summary. No other multiplicity adjustment exists in the package; the Link Screen's family-wise p is a max-statistic permutation test and never passes through `holm`.
- Granger's degenerate inputs were probed. A constant or linear X raises statsmodels' `InfeasibleTestError`, which the app already reports as unavailable. X = Y gives F = 0 and p = 1, a correct "no incremental content", never a claim.
- Zero long-run variance, identical errors, fewer than 24 origins, non-finite statistics and an undefined HLN correction are all covered.

**Observed on v0.2.9.** On the reviewer's CLI case, all nine raw and Holm values read `n/a`. The notes say "Diebold–Mariano tests unavailable for all 9 models (only 10 common forecast origins; the test needs 24) … The ranking itself is descriptive." Across the Arena sweep's 180 cases, every result agrees with an independent Holm reference (statsmodels, with unavailable tests entered as p = 1), and no unavailable test becomes a number. In the 156 cases both versions share, all 1,958 finite raw and Holm values are identical to v0.2.8's, and the 342 previously numbered unavailable values are now n/a.

The reviewer's `dm_boundary.py` gives the same picture in all five environments: 9 unavailable raw and 9 unavailable adjusted values at 10, 22 and 23 origins, none at 24, 33 or 45, and 0 unavailable-to-zero. Its `cli_short.py` prints n/a in both p columns.

**Regression coverage.** `tests/test_v029_regressions.py`:
- all-unavailable families (m = 1, 2, 9);
- 20 random mixed families against statsmodels with unavailable entered as p = 1;
- 30 finite families checking equality with statsmodels, adjusted ≥ raw, ≤ 1 and order preserved;
- DM availability at 10, 23, 24 and 40 origins;
- identical errors, and a constant differential at three scales;
- the scoreboard at 10/22/23 and 24/33/45 origins, and a mixed scoreboard;
- the notes, and CLI output.

**Remaining limitations.** The DM test itself is unchanged. It still rejects about 7% of equally accurate pairs at nominal 5% with overlapping 12-month errors (the dashboard says so), which is why claims should rest on the Holm column. Below 24 common origins the ranking is descriptive only.

## R7-02 · The Arena failed when every regime group was small

**Expected.** A valid short external history must not crash the Arena. The ranking stays available when it can be computed, and an unavailable breakdown explains itself.

**Observed on v0.2.8.** Reproduced: with the reviewer's 156-level input, CPI inflation, h = 12 and automatic start, the callback returned HTTP 500 (`ValueError: cannot call vectorize on size 0 inputs`). The regime counts were 10, 0, 9, 1, 0, 10, so no regime reached 24, and the regime table had only its count column. The sweep shows the failure is broader than the reported case: 38 of 156 cases failed, across all three targets and horizons 6, 12 and 24. At h = 24 the failure occurs even with Divisia data from 2010.

**Cause.** `views_arena.regime_heatmap` formatted cell text with `np.vectorize`, which cannot infer an output type from an empty array. The callback renders every panel in one response, so one panel's exception took down the scoreboard as well.

**Remediation.**
- The regime panel returns an explanatory panel when no regime has a finite ratio. The panel names the 24-origin minimum and lists the counts.
- Rows below the minimum are labelled "(n=…; < 24, not scored)".
- Cell text is built without `np.vectorize`.
- The minimum is one named constant (`REGIME_MIN`), shared by the table, the panel and the notes.
- The Arena notes state when the breakdown is unavailable, or how many rows are not scored.

**Other panels checked.**
- The rolling-ratio chart, weights and the forecast and PIT figures were checked under the same short histories through the detail callback. None failed; the sweep records every detail response.
- A wholly unavailable ranking (no common origin) still raises `ArenaUnavailable`, and the callback shows its message.

**Observed on v0.2.9.** Across 180 callback cases (15 external histories, including 2 interrupted ones, × 3 targets × 3 horizons, plus 3 start options), there are 0 HTTP 500s in the scoreboard callback and 0 in the detail callback:
- 136 regime panels are drawn as heatmaps, 37 of them with some rows below the minimum and labelled "not scored";
- 44 panels explain that the breakdown is unavailable;
- in 44 cases every DM test is unavailable and the notes say so.

The reviewer's `arena_boundary.py` returns HTTP 200 on the short history, with 10 ranked models, in all five environments. Screenshots before and after are in the evidence pack (v0.2.8: no scoreboard and a blank panel; v0.2.9: the scoreboard with n/a and the explanation).

**Regression coverage.**
- The regime panel with only a count column, and with all-NaN ratios.
- Mixed rows.
- The real Dash callbacks (scoreboard and detail) at 10, 23 and 24 common origins, built from a short external history. Each passes only if the scoreboard is served, has the right size, and shows `n/a` below the minimum.

**Remaining limitations.** Regime-conditional rankings rest on few independent episodes (methodology, Known limitations).

## R7-03 · The release verifier skipped two kinds of text member

**Expected.** Every distributed member receives the intended checks, and a declared exclusion term is found wherever it appears.

**Observed on v0.2.8.** Reproduced: a fictional term in `.env.example` and in `MANIFEST.sha256` passed. The verifier read a member as text only if its suffix was on a fixed list. My positive-control harness plants a fictional marker in each of the 122 members in turn, plus format, encoding, path, manifest and allowlist controls: 248 controls in all, 20 of which v0.2.8's verifier missed:
- the 2 the reviewer found;
- a term in any of the 8 PNG files;
- an e-mail address in the policy file (whole-file exemption);
- a term in the manifest;
- a UTF-16 text file;
- an unknown binary type;
- a fullwidth spelling;
- a missing, empty or malformed manifest, or one listing an absent member, all of which passed. A missing manifest switched checksum verification off entirely;
- a member outside the allowlist. The allowlist's own header claimed the verifier checked it.

**Cause.** The verifier chose members by name, not content. It also treated the manifest as optional and never consulted the allowlist.

**Remediation (`scripts/verify_dist.py`, `release/policy.toml`).**
- **Content-based classification.** A member is UTF-8 text (strict decoding, no NUL) or one of the binary types in `[content] binary`, currently PNG. Anything else fails as unreadable, so a future extension, an extensionless file or another encoding cannot be skipped silently.
- **Text members** get the pattern scan and the private-term scan; **allowed binaries** get the private-term scan on their raw bytes. **Member paths** get both.
- **Term matching** is NFKC-normalized and case-folded.
- **Manifest.** It must be present, well-formed and complete, with no entry for an absent member and no duplicates.
- **Allowlist.** Every member must match `release/allowlist.txt` under the build's own rule.
- **Policy exemption.** It now covers only the policy's pattern literals; the rest of the file is scanned.
- **Missing terms file.** The private-term check still reports NOT RUN without the maintainer's file, never a pass.
- **Documentation.** `SECURITY.md` and ADR 0011 now describe what is actually checked.

**Observed on v0.2.9.** 248 of 248 controls are caught, and the clean rebuilt copy passes. The development build passes all 252 controls: 124 members plus format controls. The final archive's controls are listed in the brief. The final archive passes the verifier with and without the maintainer's terms file, and it passes the reviewer's repository guard, imported unmodified, under the generic, reviewer-derived and maintainer term sets.

**Regression coverage.**
- A planted term in each shipped member type (`.env.example`, `.png`, `.gitignore`, `.yml`, `.css`, `.md`, `.py`, `.toml`, `.csv`) and in the manifest.
- The generic scan of the environment template.
- Nine no-silent-gap controls.
- A clean copy.

Gate 6 runs these positive controls.

**Remaining limitations.** The private-term check finds literal terms, normalized. It does not find paraphrases, images of text, or terms split across a line break. The maintainer's list remains the source of truth and is kept outside the repository. Gitleaks has not been run in this workspace (see Known limitations).

## R7-04 · Discrete data: the significance test could change with units

**Expected.** Equivalent representations of a series give the same conclusion.

**Observed on v0.2.8.**
- **The reviewer's fixed 48-month case does not reproduce on Linux.** Both scales give p = 0.045 here; the reviewer's Windows run gave 0.045 and 0.050. The reviewer's search script, run here, found its own Linux case: p = 0.050 at ×1 and 0.045 at ×100, with 12 of 199 surrogates changed. So the effect is real, but which inputs it hits depends on the platform's floating-point behaviour. That is itself a symptom of the cause.
- **A prespecified sweep** covered 7 series kinds × 2 lengths × 40 seeds × 6 unit and level changes, 3,360 comparisons. p changed in 401 of 2,400 discrete comparisons (largest change 0.050) with 1 decision flip at 5%, and in none of the 960 continuous comparisons.

**Cause (differs from the review's hypothesis).** The review asked whether ties in rank ordering were responsible. They are not. I traced every diverging surrogate to the first point where the ×1 and ×100 runs differ. In every case it was a Fourier coefficient of the IAAFT iterate that is zero in exact arithmetic: its magnitude was at most 1.6e-16 of the largest, which is rounding error. Integer-valued sequences produce such zeros routinely; here they appeared at frequencies 4, 8 and 16 of 48. The algorithm keeps each coefficient's phase, and `np.angle` of a rounding-level number points wherever the rounding error happens to point. The full target amplitude at that frequency, about half the largest, was then injected along that arbitrary direction. Scale and platform change the rounding error, hence the surrogate. The rank differences the review saw follow from this; they are not near-ties (the swapped values were about 4e-4 of the spread apart).

**Remediation (`nulls.iaaft_surrogates`).** A coefficient whose magnitude is at most 1e-9 of its spectrum's norm has no defined phase. It now gets a uniformly random phase, the method's own treatment of a coefficient without phase information. The Nyquist term of an even-length series gets 0 or π, because it must stay real.
- **Threshold.** A census of 49 million coefficients met inside the iterations (7 series kinds, lengths 48/120/300, both scales) found rounding-level zeros at most 7.4e-17, genuine coefficients at least 3.6e-5, and nothing between 1e-13 and 1e-5. The threshold sits roughly eight orders of magnitude from both. It is relative, so it does not depend on units.
- **Random draws.** They come from a stream spawned from the test's generator, which leaves that generator's own sequence untouched. Any series without an undefined phase, which in practice means every continuous series, gets bit-identical surrogates. A test compares against v0.2.8's algorithm verbatim.
- **What did not change.** No rounding of data, no threshold change, no seed selection, no observations removed.

**Observed on v0.2.9.**
- Both boundary cases give identical lead, statistic and p at either scale.
- The 3,360-comparison sweep: 0 p-values change, 0 decisions flip, 0 surrogate rows differ.
- **Fresh discrete calibration.** 300 trials per cell; 4 discrete kinds × n = 48/120 × size and power; same seeds on both versions. Size is identical in all 8 cells and stays at or below 17/300 (5.7%). Power differs by one rejection in one cell (248 vs 247/300). The fix removes the unit and platform dependence without moving the null's operating characteristics.
- **Planted relationships and constant series.** A planted binary lead is still detected (p < 0.01 at n = 120), and the constant-series protections still apply (tests).

**Regression coverage.**
- The reviewer-style case: surrogates and p.
- Four discrete kinds × three scales, requiring unit-free surrogates.
- Continuous series (white noise and AR(0.7), three lengths), bit-identical to v0.2.8.
- The exact marginal is preserved.
- A constant series stays unavailable.
- A planted binary lead is detected.

**Remaining limitations.** The test's Monte Carlo resolution with 199 draws (the app's interactive setting) is 0.005, and its Monte Carlo standard error near p = 0.05 is about 0.015. A p-value that close to the threshold is not a robust decision under any implementation; a different seed moves it as much as the old unit effect did. Exact bit-for-bit invariance under arbitrary floating-point rescaling is not claimed. The claim is that undefined steps are now resolved without reference to rounding error, and that no unit change in the sweep alters any surrogate.

## R7-05 · Unknown regimes counted as "off" (found in this review)

**Expected.** A month whose regime could not be identified with the data available then belongs to neither group.

**Observed on v0.2.8.** `regime_flags` compared inputs directly (`curve < 0`, `bucket == 2`, `inflation > 3`). A missing input compares False, so a month with unknown state was "not in regime".
- **Arena.** In every standard configuration (3 targets × 3 horizons, demo data) no head-to-head origin is affected, because the inputs exist throughout the evaluation window.
- **Response Lab.** Its state-dependent local projections start in 1960. Their "off" group therefore included 133 months before the real-time money terciles have 120 months of history, and 264 months before the yield-curve series begins in 1982. The Response Lab added `fillna(False)` as well.

**Remediation.**
- Flags are 1, 0 or NaN.
- The regime table matches 1 and 0 explicitly.
- The Response Lab passes NaN through, and `local_projection` already drops incomplete rows.

**Observed on v0.2.9.** The projection's sample at h = 0 falls from 753 to 656 months (money state) and 525 (curve state), with recursive identification. The responses change accordingly. For example, the money-tercile "on" response at 12 months moves from 0.40 to 0.20. The high-inflation state's 13 unknowable months were already outside the sample, so its results are unchanged (`lp_states_v0.2.8.json` / `_v0.2.9.json`).

**Regression coverage.** Unknown flags are NaN; the regime table leaves unknown months out of both rows; known regimes are unchanged.

## Regression tests, all findings

`tests/test_v029_regressions.py` holds 126 tests. Run against the unchanged v0.2.8 archive, all 64 tests marked `fails_on_v028` fail, all 58 controls pass, and the 4 `v029_interface` tests fail because the behaviour they test is new. No existing test was changed: the 369 v0.2.8 tests are byte-identical.

## Structural breaks (requested evaluation)

The methodology's Known limitations said "~6%". The project's own v0.2.8 study measured 5.6–8.8% (8.8% [7.2–10.7] at n = 120), and the reviewer's fresh run gave 9.7% [6.8–13.5]. The statement was understated and is corrected. The Link Screen help, which is where users read the family-wise p, now gives the caveat.

The stationary acceptance criterion (≤ 7%) is unchanged and is not broadened to cover this case. A diagnostic for level shifts, or a break-robust null, would be a methodological change. That calls for its own decision record after the freeze. I recommend opening one rather than adjusting the current test.

## Monte Carlo studies

`nulls.py`, `leadlag.py` and `scoring.py` are hashed inputs of the studies, so all three were rerun as new executions with the same seeds. All 430 result rows are identical to v0.2.8's: 399 in the lag screen, 15 in the application path and 16 in the inference checks. Only the lag screen's wall-clock column differs. This is what the analysis predicts. Every study input is continuous, so no undefined phase occurs, and the surrogates are bit-identical. The Holm change leaves every finite adjusted value unchanged, and no study meets a degenerate DM case.

The gated figures therefore stand as in v0.2.8:
- stationary size 0.034–0.062;
- application-path y/y complete-sample size 21/300 = 0.070, exactly at the ceiling;
- Granger 85/500, descriptive only.

The ungated level-shift size is 0.056–0.088. Fresh discrete-data trials are reported under R7-04 and in statistical-validity.md.

## Cross-environment results

Five Linux environments on Python 3.13.18: pandas 3.0.5 / NumPy 2.5.3 (release pins), 3.1.2 / 2.5.5, 3.0.5 / 2.5.5, 2.2.3 / 2.5.5 and 2.2.3 / 2.2.6. In each, the reviewer's probes ran unmodified against both releases. The results are identical across the five environments for each release.

| Measure | v0.2.8 | v0.2.9 |
|---|---|---|
| CSV calendar end / selected lead | 2026-09 / 15 | 2026-09 / 15 |
| Incorrect leads (grid audit) | 0 | 0 |
| Rolling correlations outside [−1, 1] / bridged gaps | 0 / 0 | 0 / 0 |
| Forecast scoring-date digest (143 model rows) | `e4bfb6de…` | `e4bfb6de…` |
| Adjusted p from unavailable DM (10, 22, 23 origins) | 9 zeros each | 9 n/a each |
| CLI Holm column, short history | 9 × `0.0` | n/a |
| Dashboard, short history, auto start | HTTP 500 | HTTP 200, 10 ranked |
| Fixed binary case, ×1 / ×100 | 0.045 / 0.045 | 0.045 / 0.045 |
| Unit sweep (5 seeds, 420 comparisons): p changed / flips | 53 / 1 | 0 / 0 |

The reviewer's fixed binary case gives 0.045 at both scales on Linux in both releases. The ×100 value of 0.050 occurs on the reviewer's Windows build. Windows and Python 3.12 are unverified here.

## Preserved behaviour

- **Round-6 corrections.** The calendar keeps all 312 months, and the CSV gives lead 15 (r = 0.222364). All 461 self-comparisons equal +1. The rolling chart breaks across the 147-month gap. These hold in every environment, through the reviewer's `grid6.py` and `rolling6.py`.
- **Forecast scoring.** The reviewer's `scoring_retest.py` ranks, counts, dates and origin hashes give the same digest as v0.2.8 and Round 6.
- **Monte Carlo studies.** All three are identical to v0.2.8's, apart from wall-clock time.
- **Arena values.** On the long demo history, every finite DM and Holm value is unchanged. The changes are confined to unavailable tests, empty panels, the verifier, discrete-data surrogates, and unknown-state months in the regime table and the Response Lab.
- **Test suite.** All of v0.2.8's 369 tests still pass, unmodified.

## Known limitations and open items

- **Gate 4: NOT RUN; authenticated FRED/ALFRED data: UNVERIFIED.** This workspace cannot reach FRED: its proxy refuses the host with 403. No key was supplied. The outstanding items are vintage history, same-vintage growth, first-release coverage, and the BOGMBASE and INDPRO unit concerns. Offline fixtures and synthetic data establish software behaviour only.
- **Windows and Python 3.12** were not available here and are unverified by me. The reviewer's Windows runs are the only evidence on that platform.
- **Gitleaks** was not run here. Downloading its binary was refused by this workspace's safety controls in the previous round and was not retried. Coverage comes from the verifier, the reviewer's repository guard (run unmodified) and the positive controls. The reviewer's Gitleaks run on v0.2.8 found nothing.
- **Granger** remains descriptive only. Its counts are unchanged.
- **Display rounding.** Every p-value column (Arena raw and Holm DM; Granger raw and Holm) now goes through one formatter. An unavailable value reads `n/a`, and a value below 0.0005 reads `<0.001`: v0.2.8 rounded such a genuine but tiny p-value to `0.0`, which reads as p = 0. Other values are still rounded to three decimals, so a continuous Holm value of 0.0496 displays as 0.05. Readers should apply p < 0.05 to the value, not to the rounded digit. Changing rounding semantics is left to a post-freeze display review.
