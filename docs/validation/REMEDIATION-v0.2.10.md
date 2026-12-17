# Remediation report — v0.2.10 (round 8)

**Scope.** Remediation only; the feature freeze holds. Round 8 of independent validation tested v0.2.9 (archive `fa423286…`, source `7ebeb841…`) and recommended HOLD on six findings. This release fixes all six, plus one adjacent defect found while tracing them (R8-07). Nothing has been pushed, published or integrated. Authenticated FRED/ALFRED data remains **unverified**, and Gate 4 is **NOT RUN**: software readiness, empirical readiness and public-release readiness are separate questions, and only the first is addressed here.

**Evidence conventions.** Every finding was reproduced on the unchanged v0.2.9 archive before any change, using the reviewer's probes unmodified. Each before/after comparison runs the same script on both versions. Results are labelled as replayed (the reviewer's inputs), fresh (new seeds), targeted (deliberately selected boundary cases) or archived.

## Summary

| Finding | Severity | v0.2.9 (observed here) | v0.2.10 |
|---|---|---|---|
| R8-01 App fails without an inversion episode | High | `KeyError('inversions')` at 0 and 2 inverted months; HTTP 200 at 3 | Starts in every case; the tab says "None in this sample" |
| R8-02 Unsupported state shown as a zero response | High | 37 zero estimates and a zero-width band for a state with 0 months | The state is not drawn and is named as not estimable, with counts by horizon |
| R8-03 Missing state input falls back to the pooled answer | Medium | "Curve inverted" response identical to "none" | Explicit refusal, the same for an absent and an all-missing input |
| R8-04 Exact ties change p with units | Medium | 0.050 / 0.045 and 0.045 / 0.050 on the reviewer's pairs | 0.050 at both scales, equal to the exact inclusive p |
| R8-05 Byte-order mark hides the first private term | Medium | PASS with the marker present | Detected; undecodable file → exit 2 |
| R8-06 Duplicate names accepted depending on order | Medium | One order passed | Rejected in both orders, along with case-colliding and unsafe names |
| R8-07 Missing or too-short Arena target crashes the dashboard (found here) | Medium | HTTP 500 for the default Arena with CPI absent or cut to 30 months | Explained "unavailable" |

## R8-01 · The dashboard could not start without a qualifying inversion episode

**Expected.** A usable yield curve with no negative run of three months gives an empty episode history, and the rest of the app opens.

**Observed on v0.2.9.** The reviewer's `curve_cache.py`, run unmodified, uses real offline caches and the real constructor. The probit fit succeeded (n = 514). The episode step then raised `KeyError('start')`, and app construction raised `KeyError('inversions')` at 0 and 2 consecutive inverted months. At 3 months and on the untouched history the app started.

**Cause.** Confirmed as the reviewer traced it, in three parts:
- `inversion_episodes` returned a frame with no columns when there were no rows.
- `model.build` stored the probit and then failed on the episodes inside the same `try`, leaving a half-built pair.
- The Credit tab looked up the episode table whenever a probit existed.

**Remediation.**
- The empty table keeps its four columns.
- The probit and the episode table are built in separate steps, each with its own error record.
- The tab shows the probit if present and, independently, either the table or "None in this sample: the curve was never inverted for 3 or more consecutive months".

**Adjacent review (degradation sweep).** I built the app from real caches with each catalog series in turn absent, all-missing, or cut to its last 30 observations (96 variants). For each variant I recorded construction, `/`, `/_dash-layout`, the Response Lab under every state option, and the default Arena. On v0.2.9 the sweep found:
- 2 construction failures: R8-01;
- 2 Arena HTTP 500s: R8-07;
- 24 Response Lab HTTP 500s when a requested series was missing: R8-07;
- 1 silent fallback: R8-03.

On v0.2.10 (final source), the same 96 variants give 0 construction failures, 0 Arena HTTP 500s, 0 Response Lab HTTP 500s and 0 silent fallbacks. Every variant serves `/` and `/_dash-layout`. Where an input is missing, the affected panel says which series is absent instead of failing. Both sweeps use the same scripts, caches and seed (`degradation_v029.json`, `degradation_v0210.json` in the evidence).

A "silent fallback" here means a state request returning the pooled estimate: the answer carries the pooled "n at h=0" note and is identical to the pooled answer. A refusal that names the missing input is not counted. An earlier draft of the metric counted shared explanatory text as a fallback, which inflated both versions (19 and 18). The corrected metric was applied to both versions before these counts were taken.

**Observed on v0.2.10.** The reviewer's probe gives HTTP 200 at 0, 2 and 3 inverted months and on the baseline. Screenshots show the Credit & Curve tab with the explanation; v0.2.9 has no screenshot because the app could not be constructed, and the evidence records the exception instead.

**Regression coverage.**
- An empty table keeps its columns.
- 2 inverted months are not an episode; 3 are.
- The app starts at 0, 2 and 3 inverted months, built from real caches.
- The app starts with a probit but no episode table.

## R8-02 · A state with no observations was shown as a zero response with a zero-width band

**Expected.** A state with no supporting observations has no estimable effect or interval. It is reported as unavailable, and the other state is reported if estimable.

**Observed on v0.2.9.** Reproduced with the reviewer's 108-month Divisia M4 levels (2012–2020): at h = 0 there were 83 complete months, none of them inverted. The design had rank 27 across 29 columns. The Response Lab returned HTTP 200 and drew "Curve inverted: yes" at 0 at every horizon, with a band of exactly zero width.

**Cause.** Confirmed. `local_projection` checked only the pooled minimum of 60 complete rows. The "on" interaction column was identically zero, and statsmodels' pseudo-inverse returns 0 with standard error 0 for such a column. A rank-deficient design thus produced numbers that look like a precise estimate of no effect.

**Remediation (`causal/localproj.py`).** At every horizon, each state's response is reported only if both of these hold:
1. **Support.** The state has at least `STATE_MIN = 24` complete months at that horizon.
2. **Identification.** Its interaction column is not in the span of the other regressors. The rank test runs on the column-normalized design, so it does not depend on units, and it also catches a shock that does not vary within the state.

When a state fails either test, its columns are dropped and the model is refit, so the other state's estimate never relies on a pseudo-inverse. The result carries `n_on` and `n_off` for every horizon, plus a reason for any state that is not estimable. If neither state is estimable anywhere, the result is "unavailable".

The chart draws a state only where it is estimable, as one band per contiguous stretch with gaps left open. It names unavailable states in an annotation. Its subtitle gives the state-specific coverage instead of the pooled figure.

**Why 24 months.** This is the minimum the project already uses for subgroup statistics: Arena regimes and the Diebold–Mariano test. Fresh simulations under a persistent-outcome null support it (`state_coverage.json`: 300 months, 200 trials per cell, states placed as one block or as scattered months). Nominal-90% bands for a state's response covered the true zero:
- 44–81% of the time with 3–12 months in the state;
- 82–89% with 24–48 months;
- 86–92% with 96 months.

Below 24 months coverage collapses; from 24 it is comparable to that of much larger states. Even supported state-specific bands run somewhat below nominal, and the chart now says so.

**Observed on v0.2.10.**
- **Single-state case.** "Curve inverted: no" is drawn exactly as in v0.2.9. "yes" is not drawn, and the note reads "At h=0, 0 in the state and 83 outside it. Curve inverted: yes — not estimable at any horizon (0 complete months in this state; 24 needed)".
- **Standard demo data.** Pooled and three states, with recursive and raw shocks: all eight configurations give bit-identical results to v0.2.9, and only `n_on`/`n_off` columns are added.

**Regression coverage.**
- An empty state; a 10-month state.
- Support lost at later horizons.
- A shock without variation inside the state.
- Neither state estimable, with ≥ 60 rows.
- Agreement with a separately built OLS when both states are supported.
- The chart's traces.
- The real callback on the single-state history.

## R8-03 · A missing state series silently changed the requested analysis

**Expected.** With T10Y3M absent, "Curve inverted" reports that the state cannot be identified, and "none" still gives the pooled estimate.

**Observed on v0.2.9.** Reproduced: the full Dash response for "Curve inverted" was byte-identical to the response for "none" (753 months, one pooled line).

**Cause.** Confirmed. `regime_flags` created a regime column only when its input existed, and the Response Lab used a state only if its column was present. An absent column therefore meant no state at all.

**Remediation.** Every regime column always exists and is unknown (NaN) when its input is missing. The Response Lab refuses a state with no known month: "State-dependent response unavailable: 'Curve inverted' cannot be identified in this data (T10Y3M … is not loaded or has no observations). Choose 'none' for the pooled response." An absent column and an all-missing column now produce the same message. A partially known state is handled as before (R7-05): unknown months leave the projection. No other callback has a selection that can fall back silently; the other selectors offer only loaded series, and the degradation sweep exercises every state option.

**Regression coverage.**
- A regime without its input is unknown, not absent.
- A missing curve gives the refusal, not the pooled answer.
- "none" still works without the curve.

## R8-04 · Exact ties changed the lag decision with units

**Expected.** Expressing a 0/1 series as 0/100 leaves its correlations, and the count of surrogate peaks at least as large as the observed one, unchanged. With 8 strictly greater surrogate peaks and 1 equal, the inclusive p is (1 + 8 + 1)/200 = 0.050.

**Observed on v0.2.9.** Both of the reviewer's pairs reproduced on Linux, unchanged from Windows: p was 0.050 / 0.045 and 0.045 / 0.050. The AR order was 0 and the lead was 6, and the surrogate rows were identical at both scales. The tied surrogate sat 2.2e-16 above the observed peak at one scale and 1.1e-16 below it at the other.

**Cause.** Confirmed, and it is separate from R7-04. With integer-valued inputs and no prewhitening, each lag's squared correlation is a ratio of integers, so a surrogate peak can equal the observed one exactly. The release compared the two floating-point values with `>=`, so rounding error, whose sign depends on the units, decided whether a tie counted.

**Remediation.** One shared rule, `nulls.exceedances`, is now used by all three Monte Carlo tests (`pw_iaaft`, the surrogate variants and the circular test). A null statistic within `TIE_TOL = 1e-9` below the observed one is counted as a tie, which the inclusive rule counts as an exceedance.

The statistics are correlations, so an absolute tolerance on that scale does not depend on units. The tolerance is set from evidence. An exact census used Python integers on fresh discrete trials (binary, ternary, Poisson counts, binary against counts) at 48, 120 and 300 months:
- 205,766 surrogate comparisons;
- 348 exact ties, which differed in floating point by at most 2.8e-16;
- distinct statistics, which differed by at least 9.9e-8.

1e-9 lies about 100 times inside the closest distinct pair and millions of times outside tie-level rounding. Continuous inputs never came within 1e-13.

The rule errs only in the conservative direction: treating two statistics closer than 1e-9 as tied can raise p by one draw, never lower it.

The same mechanism can also choose the reported lead. With integer-valued data, two lags can tie exactly, and `argmax`/`idxmax` then let rounding pick between them. The test's lead (`nulls.best_lag`) and the descriptive peaks (`leadlag.peak_index`) now treat lags tied within 1e-9 as one peak and report the earliest. Without ties nothing changes. No rounding of data or of displayed p-values is involved, and the threshold, the seeds and the draw count are unchanged.

**Observed on v0.2.10.** Both pairs give p = 0.050 at both scales, matching the exact inclusive p. On the reviewer's binary trial runner, under release pins, the unit change altered p in 87 of 300 null trials on v0.2.9 (no decision flipped among them; 9 rejections at both scales), and a targeted search found a flipped decision after 603 trials. On v0.2.10 the same runner reports 0 of 300 altered p-values (9 rejections at both scales) and 0 altered p-values in a 958-trial targeted search. The other environments are in the cross-environment section.

**Calibration and power.** Fresh trials, 300 per cell, same seeds on both versions. The inputs were binary (independent and persistent), Poisson counts, quantized AR(0.5), and continuous AR(0.5) as a control, at 48 and 120 months, for both size and power. All 20 cells give identical rejection counts on v0.2.9 and v0.2.10, so the rule changes no decision in these designs. The project's own Monte Carlo studies, rerun on the final source, are reported below; the inference and application-path tables are identical to v0.2.9 apart from run times.

**Regression coverage.**
- Both reviewer pairs, inline, giving 0.050 at both scales.
- 40 fresh binary pairs that must be unit-free.
- The tolerance tested against ties (rounding level) and against genuinely distinct values at 9.9e-8 and 1e-7.
- Continuous p-values remain multiples of 1/200.

**Remaining limitation.** A Monte Carlo p-value of 0.050 against a strict p < 0.05 rule is, by construction, a boundary result. The rule now gives the same answer in every unit, but the decision at that boundary still rests on one draw out of 200.

## R8-05 · A byte-order mark hid the first private term

**Observed on v0.2.9.** Reproduced: with the terms file saved as UTF-8 with a byte-order mark, the verifier reported one term scanned and PASS while the marker was present. A leading comment restored detection but was counted as a second term.

**Cause.** The file was decoded as plain UTF-8, so the byte-order mark became part of the first term.

**Remediation.**
- A UTF-8 byte-order mark is removed, and UTF-16 files are decoded.
- Comments, blank lines and CRLF line endings are handled, and each term is NFKC-normalized and case-folded.
- A file that cannot be decoded raises, and the command line exits 2 with a message. It is never a pass.
- A missing file still reports NOT RUN.

**Observed on v0.2.10.** The reviewer's `release_controls.py` and `packaging_cli.py` give the expected outcome in 136 of 136 controls, and every command-line control gives its expected exit code (the BOM case now FAIL, exit 1). The term count is 1 with or without a leading comment.

**Regression coverage.** Plain UTF-8, UTF-8 with a byte-order mark, a byte-order mark after a comment with CRLF, UTF-16, an undecodable file, and the command-line exit code.

## R8-06 · Duplicate archive names were accepted depending on order

**Observed on v0.2.9.** Reproduced: an earlier README draft followed by the verified README passed (125 entries, 124 names), and the reverse order failed.

**Cause.** Entries were collected into a dictionary by name, and contents were read by name. Of two same-named entries, only one was ever checked.

**Remediation.** Every entry is now read by its own record. An exact duplicate fails in either order. The verifier also rejects:
- names that collide on case-insensitive or Unicode-normalizing file systems (Windows, macOS);
- absolute paths, `..` segments, backslashes, drive letters and control characters;
- Windows device names (CON, PRN, AUX, NUL, COM1–9, LPT1–9);
- a segment ending in a dot or a space.

The private-term scan also reads every entry by its record.

**Regression coverage.**
- The reviewer's order control, both orders.
- The duplicate named in both orders.
- A case collision, a parent segment, a backslash, a Windows device name and a trailing dot.
- A clean archive passes.

## R8-07 · A missing Arena target crashed the dashboard (found in this review)

**Observed on v0.2.9.** In the degradation sweep, with CPIAUCSL absent or cut to 30 months, the default Arena request (CPI inflation, 12 months) returned HTTP 500. The cause was `run_arena` raising a bare `KeyError("CPIAUCSL unavailable")` instead of the `ArenaUnavailable` that the dashboard, the CLI and the report explain. The Response Lab likewise failed with HTTP 500 when a requested series was not loaded.

A second path failed the same way. With CPI cut to its last 30 months, no model had the 120 months of resolved history it needs to train, and the evaluation window took `max()` of an empty set (`ValueError`, also HTTP 500).

**Remediation.**
- `run_arena` raises `ArenaUnavailable("CPI inflation cannot be scored: CPIAUCSL is not loaded or has no observations.")` for a missing target series.
- A target too short to train on raises `ArenaUnavailable("… no model has 120 months of resolved target history to train on.")`.
- An existing, all-missing target keeps its more specific explanation; a v0.2.4 regression test pins that wording.
- The Response Lab explains an unknown series.

**Regression coverage.** A missing target series, a target too short to train on, and an unknown Response Lab series.

## Regression tests, all findings

`tests/test_v0210_regressions.py` holds 42 tests:
- 29 marked `fails_on_v029`, each reproducing one reported or adjacent failure;
- 4 marked `v0210_interface`, which call functions or arguments added in this release and so cannot run on v0.2.9: the chart's handling of unavailable states (`irf_fig` with `LPResult.unavailable`), the tie rule's boundary (`nulls.exceedances` at 2.2e-16, 9.9e-8 and 1e-7), the earliest-lag rule (`nulls.best_lag`, `leadlag.peak_index`), and the CLI's exit code 2 for an unreadable terms file;
- 9 controls that must pass on both versions (standard inputs, distinct nearby statistics, clean archives, normal terms files).

Run against an unpacked v0.2.9 with this file added, all 29 marked tests fail, the 4 interface tests fail on import or attribute, and the 9 controls pass. The record is in the evidence (`regression/v0210_tests_on_v029.txt`). On v0.2.10 all 42 pass. No existing test file was changed: the test directory differs from v0.2.9 only by this new file, so nothing was removed, skipped or loosened. The v0.2.4 test of the all-missing CPI message still passes unchanged.

## Monte Carlo studies

All three project studies were rerun on the final source, because the release edits two modules they exercise (`analytics/nulls.py` and `analytics/leadlag.py`):
- inference checks (16 rows);
- the application path (15 rows);
- the lag screen (399 rows, 1,000 size and 300 power replications per cell, 199 null draws).

Compared with v0.2.9, 0 of 430 result rows differ. Only run times changed. The rendered summary (`validation/results/mc_summary.md`) is unchanged apart from run times and source digests. Gate 3 confirms that each study's recorded source digests match the shipped modules.

This is the expected result. The tie rule changes a count only when a null statistic lies within 1e-9 of the observed one. In the continuous and rounded pairs of the tie census (Gaussian, values rounded to 0.1), no null statistic came within 1e-13, and the closest distinct value was 4.4e-7 away. The studies' designs are continuous, and none of their result rows changed. Where the rule does change a p-value, as in the reviewer's discrete pairs, it makes the result invariant to units and equal to the exact count.

## Cross-environment results

Both releases were run with the reviewer's probes in five environments:

| Environment | Python | pandas | NumPy |
|---|---|---|---|
| release pins | 3.13 | 3.0.5 | 2.5.3 |
| p312-n255 | 3.13 | 3.1.2 | 2.5.5 |
| p305-n255 | 3.13 | 3.0.5 | 2.5.5 |
| p223-n255 | 3.13 | 2.2.3 | 2.5.5 |
| p223-n226 | 3.13 | 2.2.3 | 2.2.6 |

Results agree across all five:
- **v0.2.9.** Startup KeyError at 0 and 2 inverted months, a drawn zero response for the unsupported state, both tied pairs at 0.050/0.045, 87 of 300 binary null trials with unit-dependent p, and a targeted flip after 603 trials.
- **v0.2.10.** None of these occur: 0 of 300 and 0 of 958.
- **Unchanged outputs.** The 23 outputs listed under Preserved behaviour are byte-identical between releases in every environment.

One v0.2.9 cell (release pins, the 5-seed scale sweep) failed the first time because a tooling file had not yet been copied. It was rerun alone, and the result is byte-identical to the other environments (see `env_matrix/RERUN-NOTE.txt`). Windows and macOS were not tested.

## Preserved behaviour

The reviewer's probe suite was run on v0.2.9 and v0.2.10 in each environment, and the outputs were compared byte for byte. Only four outputs differ, and each is an intended change:
- `curve_cache.json` (R8-01, R8-03): the startup failures and the pooled-answer fallback are gone;
- `states.json` (R8-02, R8-03): unsupported states are not drawn and missing inputs are refused;
- `fixed.json` and `binary_trials.csv` (R8-04): p no longer depends on units.

The other 23 outputs are byte-identical between releases. They cover the forecast-date and scoring retests (`ranking_models.csv`, `ranking_dates.csv`, `ranking_cases.csv`), the rolling-window gap study, the DM boundary, the evaluation grid, the Arena and CLI boundaries, the regime reference and the units panel.

Elsewhere:
- **Response Lab.** The standard Response Lab estimates are bit-identical for the 8 reference configurations. The new support columns `n_on` and `n_off` are additions and change no existing value.
- **Calibration.** Rejection counts for binary, integer, quantized and continuous inputs are identical in all 20 cells.
- **Monte Carlo.** The inference and application-path studies reproduce v0.2.9 exactly apart from run time. The lag-screen study is covered in the Monte Carlo section.
- **Unchanged.** The 7% stationary criterion, the structural-break limitations and the Granger qualifications are unchanged. No acceptance threshold, simulation design or regression case was altered.

## Known limitations and open items

- **Gate 4: NOT RUN; authenticated FRED/ALFRED data: UNVERIFIED.** This workspace cannot reach FRED (the proxy refuses the host), and no key was supplied. Synthetic data, offline fixtures and keyless downloads establish software behaviour only.
- **Windows and Python 3.12** were not available here and are unverified by me. Gitleaks was not run here.
- **State-specific bands** run below nominal (82–92% at 24+ months).
- **Boundary p-values.** A Monte Carlo p-value of exactly 0.050 is a boundary result under the strict rule (R8-04).
- **Level shifts and Granger** are unchanged and disclosed:
  - the level-shift false-positive rate (5.6–9.7%) is outside the stationary criterion and is not gated;
  - Granger is descriptive only (17% on overlapping annual growth).
