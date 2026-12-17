# Changelog

Format follows [Keep a Changelog](https://keepachangelog.com/); versions follow SemVer (0.x = research software; interfaces may change).

## 2026-12-17 · Experimental research preview

- Published the v0.2.10 code under the MIT License with an offline walkthrough and two synthetic examples.
- Documented the Windows archive-name check and the outstanding live-data verification in the [preview notes](docs/preview.md).
- Retained the reviewed application source, tests and statistical results unchanged.

## [0.2.10] - 2026-12-16 — remediation release (feature freeze)
Fixes the six findings from round 8 of independent validation, and one adjacent defect found while tracing them. Details: `docs/validation/REMEDIATION-v0.2.10.md`.

### Fixed
- **The app could not start without an inversion episode (R8-01).** With no 3-month inversion the episode table had no columns. The probit had already been stored when the table failed, and the Credit tab looked up the missing table. Now the table keeps its columns when empty, the two results are built separately, and the tab says "None in this sample".
- **An empty state was shown as a confident zero (R8-02).** A state with no supporting months got the pseudo-inverse's answer: a response of 0 with a zero-width band. A state's response is now reported only where it has at least 24 complete months and an identified interaction. Otherwise the panel names it as not estimable, with the counts, and draws nothing for it. Results with both states supported are unchanged.
- **A missing state input fell back to the pooled answer (R8-03).** Every regime is now always present, unknown when its input is missing, and the Response Lab refuses a state it cannot identify.
- **Exact ties changed the Link Screen p-value with units (R8-04).** For integer-valued data a surrogate peak can equal the observed one exactly; rounding then decided whether it counted. Surrogate peaks within 1e-9 below the observed one now count as ties under the inclusive rule. On both of the reviewer's pairs p = 0.050 at either scale, equal to the exact value. The reported lead follows the same rule: among exactly tied lags, the earliest is reported.
- **A byte-order mark hid the first private term (R8-05).** Terms files may now be UTF-8 (with or without a byte-order mark) or UTF-16. An undecodable file is an error (exit 2), never a pass.
- **Duplicate archive names passed depending on order (R8-06).** Every entry is now checked separately. Duplicates, names that collide on case-insensitive file systems, and unsafe or non-portable paths are rejected.
- **A missing or too-short Arena target crashed the dashboard (R8-07, found in this review).** `run_arena` raised `KeyError` for a missing target and failed on an empty evaluation window when no model had enough history to train, so with CPI absent or cut to 30 months the default Arena returned HTTP 500. Both are now explained as unavailable. The Response Lab likewise explains an unknown series.

### Added (validation only)
- `tests/test_v0210_regressions.py`. The evidence tooling adds a degradation sweep (every catalog series absent, empty or short), a state-support coverage simulation, an exact-arithmetic tie census, and discrete and continuous calibration.

## [0.2.9] - 2026-12-16 — remediation release (feature freeze)
Fixes the four findings from round 7 of independent validation, and one adjacent defect found while tracing them. Details: `docs/validation/REMEDIATION-v0.2.9.md`.

### Fixed
- **Unavailable tests became adjusted zeros (R7-01).** The Diebold–Mariano test needs 24 common origins. Below that its raw p is missing, and the Holm helper turned nine missing values into nine adjusted p-values of 0. In a mixed family, each missing member took the last finite adjusted value. An unavailable test now stays unavailable through the adjustment and is shown as n/a with its reason, in the CLI, the dashboard and the HTML report. Holm keeps it in the family as if p = 1, which leaves every finite adjusted value as before. A constant non-zero loss differential, which gave an infinite statistic and p = 0, and identical errors are now also unavailable.
- **The Arena crashed on short external histories (R7-02).** When no regime reached 24 common origins, the regime panel raised and the whole Arena callback returned HTTP 500: 38 of 156 cases in a sweep of histories, targets and horizons. The panel now explains why the breakdown is unavailable and lists the counts, rows below the minimum are labelled "not scored", and the ranking stays available.
- **The release verifier skipped members (R7-03).** It chose text members by suffix and missed `.env.example` and `MANIFEST.sha256`. It now classifies members by content and fails on unknown types and encodings, scans allowed binaries for private terms, NFKC-normalizes text, requires a complete and well-formed manifest, enforces the release allowlist, and narrows the policy file's exemption to its own pattern definitions. On v0.2.8's verifier, 20 of 248 positive controls passed undetected; on v0.2.9's, none do.
- **Discrete data could change the significance test's answer with its units (R7-04).** IAAFT surrogates took the phase of Fourier coefficients that are zero in exact arithmetic, which integer-valued series produce routinely. The phase then came from rounding error, which depends on scale and platform. Such coefficients now get a random phase, from a separate stream spawned from the test's generator. In a 3,360-comparison sweep, p changed in 401 discrete comparisons on v0.2.8 and in none on v0.2.9. Continuous series get bit-identical surrogates, so the Monte Carlo studies are unchanged.
- **Unknown regimes counted as "off" (R7-05, found in this review).** A regime that could not be identified at a date (before the yield-curve series begins, or before the real-time money terciles have 120 months of history) was treated as "not in regime". It now belongs to neither group. In the Response Lab's state-dependent projections this removes 133 (money) and 264 (curve) months of unknown state from the "off" group; the reported responses change accordingly.

### Changed
- **Documentation.** The level-shift limitation is corrected from "~6%" to the measured 5.6–8.8%, and 9.7% in the reviewer's fresh run, and the Link Screen help now states it. The methodology describes unavailable tests, the regime minimum, unknown regimes and the surrogate phase rule.

### Added (validation only)
- `tests/test_v029_regressions.py`: 126 tests for R7-01 to R7-05. All 64 tests marked `fails_on_v028` fail on the unchanged v0.2.8 archive, the 58 controls pass on both, and 4 tests exercise behaviour new in v0.2.9. No existing test was changed. Gate 6 now also runs the verifier positive controls.
- Evidence tooling: an Arena sweep through the real callbacks, verifier positive controls for every archive member, a unit-transformation sweep, a Fourier-magnitude census, discrete-data calibration, and a Response Lab state comparison.

## [0.2.8] - 2026-12-15 — remediation release (feature freeze)
Fixes the three findings and the publication block from round 6 of independent validation, and one statistical defect found while tracing them. Details: `docs/validation/REMEDIATION-v0.2.8.md`.

### Fixed
- **Calendar alignment lost dates (R6-01).** Under pandas 3.0.5, aligning a regular monthly series with a longer one that contains it (shorter first) dropped every month after the shorter series ends. The lead–lag scan lost the pairs in which X's last values lead Y: on the reviewer's CSV, the peak moved from lead 15 to 17. Every datetime alignment now goes through `augur.align`, which computes the union with numpy. A source ratchet keeps it that way.
- **Impossible rolling correlations (R6-02).** pandas' rolling `corr` (3.0.5 and 2.2.3; 3.1.2 is accurate here) cancels catastrophically for series with a large level and small variation (−63 to +68 for a series against itself). The rolling correlation is now a two-pass Pearson per window; it matches an independent compensated reference to 1e-12 at every scale tested.
- **Lines drawn through missing data (R6-03).** The rolling chart dropped missing windows and joined 1999 to 2011 across 147 months. Every line chart now keeps calendar gaps, and an isolated value is drawn as a point. This covers the same defect in the money-growth benchmark (108 months), the Observatory sparkline and the Arena forecast chart.
- **Unit-dependent significance test (found in remediation).** The prewhitening AR order was chosen by an AIC comparing different sample sizes, so the order, statistic and p-value changed with the units of the data. Multiplying a series by 100 drove the order to its maximum and flipped 3 of 60 5% decisions. Every order is now scored on a common sample. Method, null, draws and criteria are unchanged; the Monte Carlo studies were rerun (see the report for what moved).

### Changed
- **Release policy.** Private identifiers and workspace hosts are no longer listed in the public tree. The maintainer supplies them from a private terms file (`AUGUR_PRIVATE_TERMS`), checked against every archive member with no exemptions. The public policy keeps generic rules (local paths, credentials, key-like literals, e-mail), and exempts only itself. Release tests use invented terms, a reserved `.invalid` domain and run-time-assembled fixtures.

### Added (validation only)
- `tests/test_v028_regressions.py`: 80 tests. All 23 tests marked `fails_on_v027` fail on v0.2.7, the 54 controls pass on both, and 3 exercise helpers new in v0.2.8. `tests/test_release.py` has 3 new negative tests. One v0.2.6 test's incidental demo pin (the test's best lead, 6) now states the corrected outcome (17); its lag-cap assertions are unchanged.
- Evidence tooling: alignment audit (instrumented pandas), union map, served-trace gap audit, rendered before/after charts, cross-environment matrix.

## [0.2.7] - 2026-12-14 — remediation release (feature freeze)
Fixes the two findings from round 5 of independent validation, and four adjacent defects found while tracing them. Details: `docs/validation/REMEDIATION-v0.2.7.md`.

### Fixed
- **Descriptive peaks from undefined correlations.** Constant decimal inputs (0.1 repeated, or exactly constant annual growth) produced floating-point residue instead of NaN, so the Lead–Lag scan displayed peaks such as "r = 1.00" for two constants. One rule for "constant" (`nulls.is_constant`: spread ≤ 1e-10 of magnitude) now governs every correlation in the lead–lag and Link Screen paths.
- **Adjacent: a p-value for a constant series.** For a constant Y of 12.96, the search-corrected test returned p = 0.52 from residue (all of its finiteness guards were passed). `nulls.lag_corrs` applies the same rule.
- **Adjacent: infinite rolling correlations** for constant decimal windows (pandas returns ±inf). They are now gaps, and when fewer than two windows qualify, the rolling chart says so instead of rendering empty.
- **Overlapping regime buckets.** When X's 20th and 80th percentiles tied, "low" and "high" both held every month. Tied boundaries now give below / at / above buckets that partition the sample, and the panel says so.
- **Clipped scan title** (also on v0.2.6, found in screenshots). The title is anchored to the container's top edge with padding.
- **Insufficient directional overlap diagnosed as a constant series.** The panel and the Link Screen now distinguish no overlap, overlap only with Y first (named, with the lag range, both spans and a suggestion to swap X and Y), a constant X and/or Y (named), and other undefined cases.

### Changed
- The Granger note says "roughly 17–20%" (was 17–19%); the reviewer's round-5 fresh run measured 19.7%. Method, threshold and family are unchanged.

### Added (validation only)
- `tests/test_v027_regressions.py`: 66 tests. All 39 tests marked `fails_on_v026` fail on v0.2.6. The 23 boundary and overcorrection controls pass on both releases, and 4 tests exercise helpers new in v0.2.7.
- `constant_sweep.py` (evidence pack): the adjacent constant-input paths (test p-values, rolling ±inf, band), before and after.
- Evidence pack `round5.py`: every reviewer case and every requested boundary class through the real callback, before and after.
- All three Monte Carlo studies rerun because their hashed sources changed: 0 of 430 result rows differ from v0.2.6, apart from wall-clock time.

## [0.2.6] - 2026-12-14 — remediation release (feature freeze)
Fixes the three findings from round 4 of independent validation. Details: `docs/validation/REMEDIATION-v0.2.6.md`.

### Fixed
- **Lead–Lag panel HTTP 500s.** A sparse leading series made the regime check fit a line to a constant bucket (`LinAlgError`). A short window left the scan without rows (`KeyError`). A neighbouring boundary sweep found two more: an all-missing X, and 23 overlapping months. The panel is now built by `lead_lag_panel`, where every part answers on its own with an explanation, and nothing raises to the server.
- **Displayed peak vs tested family.** The chart states the search-corrected test's tested leads (capped at n/4 of the gap-free run, cap retained), the gap-free n and the test's own best lead. It shades the untested leads, says when the displayed peak lies outside the tested range, and puts each sentence on its own line, since Plotly titles do not wrap. The Link Screen shows the tested range.
- **Granger with a missing month.** Differences are taken on a complete monthly calendar, so a deleted row and an explicit NaN give identical tables (reviewer's seed 16: 0.052598 for both). The same defect class was fixed in `velocity_demand` (quarterly).

- **Event Lab and Response Lab HTTP 500s**, found by a sweep of every registered callback. A short-history signal (including the stock S&P 500 series) in the Event Lab's real-time mode, and a short series in the Response Lab, now explain what is unavailable.

### Changed
- The Granger note leads with the rate that applies to the menu's y/y series (roughly 17–19% at nominal 5%). Method, threshold and family are unchanged; redesign options are documented as proposed in ADR 0013.

### Added (validation only)
- `tests/test_v026_regressions.py`: 54 tests, 38 of which fail on v0.2.5. The other 16 are boundary controls that already worked, the seed-24 control and the `.diff(` ratchet.
- `callback_sweep.py` (evidence pack): every option of every registered callback over HTTP.
- A `.diff(` ratchet.
- Archive-comparison evidence generated against the final delivered archives.

## [0.2.5] - 2026-12-14 — remediation release (feature freeze)
Fixes the three statistical exceptions from round 3 of independent validation. Details: `docs/validation/REMEDIATION-v0.2.5.md`.

### Fixed
- **An undefined lag statistic yielded p = 0.002 / 0.005.** It now returns unavailable, with the reason, for any non-finite lead correlation or surrogate statistic. The Link Screen, the split-sample check and the Lead–Lag view no longer crash on series with no defined correlation.
- **The Granger study measured a different Holm family than the app displays.** One function (`granger_display`) now serves both. The measured rate of the displayed table on overlapping y/y differences is 17.0% (v0.2.4 reported 11.2%), and the app states it.
- **Unequal scoring samples.** A ranked origin now requires a finite, non-degenerate forecast from every ranked model; others are dropped for everyone and reported. RMSE, CRPS and log score share the displayed n.
- **Live verifier precision.** Release exceptions are compared to the day.
- **Portability.** No test fixture hard-codes `/tmp`.

### Changed (validation only)
- All three Monte Carlo studies were rerun because the analytics source changed. Lag-screen and application-path results are unchanged; only the Granger Holm row changed.
- New: `tests/test_v025_regressions.py` (19 tests).

## [0.2.4] - 2026-12-14 — remediation release (feature freeze)
Fixes the three blockers from the independent v0.2.3 review. Details: `docs/validation/REMEDIATION-v0.2.4.md`.

### Fixed
- **First-release growth could reverse sign.** Growth divided first releases from different vintages, across the 2023 rebasing. It now uses the year-earlier level from the same ALFRED vintage; where none exists, growth is unavailable and explained. The reviewer's PCEPI case moves from −2.2373% to +3.4759% for both the August 2023 target and the September 2023 feature. First-release values now feed only the Arena; the Observatory and Exploration use the latest revised values.
- **The policy-rate model used monthly fed funds before publication.** Monthly averages of daily rates now have publication lag 1, daily series are timed by the next business day, and the curve feature and recession backtest average only the days published by month end. Rule-only inputs are never labelled real-time.
- **Gate 4 accepted contradictory evidence.** The verdict is now derived from the required named checks, authenticated transport, HTTP provenance, evidence age and the release identity. `augur verify-live` records the HTTP provenance and the release it ran against.

### Added (validation only)
- `tests/test_v024_regressions.py` (26 tests), including negative Gate 4 tests (missing, malformed, contradictory, keyless, stale, future-dated, wrong-release, fixture-only, incomplete, failed) and one complete authenticated fixture.

## [0.2.3] - 2026-12-13 — remediation release (feature freeze)
Fixes the three blockers and two medium findings from the independent v0.2.2 review. Details: `docs/validation/REMEDIATION-v0.2.3.md`.

### Fixed
- **Dash could not start after a successful vintage refresh.** First-release manifest entries had no dates and the banner compared `None` with strings. There is now one manifest schema, with older entries normalized, and the banner and Data Ledger describe the vintage in use.
- **The authenticated `verify-live` rejected valid ALFRED responses.** It still read release dates from `Series.attrs`. It now checks documented exceptions through the production path (ALFRED → refresh → cache → fresh store) and reports missing date evidence as FAIL. It exits 0 PASS / 1 FAIL / 2 NOT RUN.
- **The credit-for-GDP feature could use consumer credit before its release.** Observation-level composites are now timed by the latest release among all components and lags.
- **The release-date coverage table overstated verification.** It now reports training and evaluation slices separately and separates dates from values; the Arena text says results are pseudo-real-time by default.
- **The Link Screen could show a positive verdict with an unavailable p-value.** Checks are now pass/fail/unavailable, the annual check gates the verdict, and the p-value is labelled with its lag and sample.

### Changed (validation only)
- Gate 1 runs the whole test suite, including entry-point tests.
- Gate 3 requires Monte Carlo provenance (source hashes, environment) and the app's runtime configuration.
- All three Monte Carlo studies were rerun; the application-path study now uses the app's 499 null draws.
- New: `tests/test_v023_regressions.py` (22 tests).

## [0.2.2] - 2026-12-12 — remediation release (feature freeze)
Fixes the four cases from the independent v0.2.1 review. Details: `docs/validation/REMEDIATION-v0.2.2.md`.

### Fixed
- **First-release refresh failed** at the parquet write (`Object of type Series is not JSON serializable`): release dates were stored in `Series.attrs`, which pandas serializes into parquet metadata. They now travel as data and round-trip through the cache. Missing first-release data raises `FirstReleaseMissing` (all affected series listed) unless revised fallback is explicitly allowed (`--allow-revised-fallback`).
- **December 2018 PCE admitted two months early.** The 2018–19 shutdown delays for Dec 2018, Jan 2019 and Feb 2019 PCE are now encoded from BEA notices. The Arena shows each input's point-in-time verification: ALFRED, documented exception or rule-based.
- **Arena scores and weights updated before delayed outcomes resolved.** Forecast rows now carry origin, observation month and resolution month. Scores and weights update only on publication, and charts plot outcomes at their observation month.
- **The surrogate lag test treated absent months as consecutive.** Run selection now uses a complete monthly calendar; Granger uses the same rule. Data with no consecutive months returns an explicit "unavailable".

### Added (validation only)
- `tests/test_v022_regressions.py` (14 tests), including an end-to-end vintage-cache fixture (stubbed HTTP only).
- `validation/statistical/mc_application_path.py`, reported in Gate 3.

## [0.2.1] - 2026-12-11 — remediation release (feature freeze)
Fixes the four release blockers from the independent v0.2.0 validation. No new features.
Details: `docs/validation/REMEDIATION-v0.2.1.md`.

### Fixed
- **Temporal integrity (P0).**
  - GDP was treated as known before publication. A fixed 3-month lag missed the cancelled Q3-2025 advance estimate (first published 2025-12-23) and the delayed Q4-2025 release (2026-02-20).
  - A missing CPI observation corrupted y/y inflation. FRED omits October 2025 CPI; dropping the row and shifting by 12 rows produced a 13-month change.
  - New: four-date data model, calendar-exact arithmetic (`temporal.py`), and a three-tier release calendar (`release_calendar.py`): ALFRED first-release dates, documented agency exceptions, then rule-based lags.
  - NBER labels now follow announcement dates rather than a flat lag.
- **False-positive control (P0).** The v0.2.0 lag test rejected 10–31% of independent stationary pairs at nominal 5% (and up to 71% under level shifts). Root cause: overlapping windows in a restricted circular-shift null. It is replaced by prewhitening plus IAAFT surrogates, selected by Monte Carlo across 7 processes × 3 sample sizes × 7 methods, with Wilson intervals. Granger tables now show Holm-adjusted p-values and are labeled descriptive.
- **Arena comparability (P0).** Rankings now use one common sample (identical origins, target definition and horizon). Under-covering models are excluded and listed; maximum-history diagnostics sit in a separate, non-ranking table. DM p-values are Holm-adjusted.
- **Repository privacy (P0).** v0.2.0's ZIP shipped four private files. Private records now live outside the project. Distributables are built from `release/allowlist.txt` and the built archive is inspected (`scripts/verify_dist.py`): paths, content, checksums. Builds are reproducible.

### Added (validation infrastructure only)
- Six validation gates (`scripts/validate.py`, ADR 0012), `augur verify-live` (Gate 4, live-only evidence) and Monte Carlo suites in `validation/statistical/`.
- ADRs 0008–0012.
- Synthetic data now mirrors the real October-2025 CPI and unemployment gaps.
- Tests: 42 → 84 (pass under pandas 3.0.5 and 2.2.3). Includes regression tests reproducing each defect and negative tests for planted leaks.

### Changed
- `peak_significance` default method: `pw_iaaft` (was restricted circular shift).
- Local projections: lag-augmented with robust errors (Montiel Olea & Plagborg-Møller, 2021). Measured coverage of nominal 90% bands under a persistent-outcome null: 88–90% (v0.2.0 HAC bands: 81–87%).
- Granger tables are Holm-adjusted and labeled descriptive (measured size 0.17 on overlapping y/y data). DM tests are Holm-adjusted (measured size 0.067–0.076).
- Arena default evaluation window: `auto` (all models rankable); CLI and app show the head-to-head sample.
- Data Ledger shows which release-date tier each series uses.

### Known limitations
- Release dates outside the documented exceptions are rule-based until ALFRED dates are fetched (API key). See `UNVERIFIED_GAPS`.
- The lag test remains mildly oversized (~6%) under independent level shifts.
- Live FRED with an API key and ALFRED vintages remain unverified (Gate 4 NOT RUN).

## [0.2.0] - 2026-12-11
### Added
- **Epistemic layers:** I Observatory · II Exploration · III Arena · IV Response Lab, each with a claim-type badge (ADR 0001).
- **Arena (Layer III):** rolling-origin, out-of-sample competition of nine models from different theories against a naive benchmark. Includes:
  - RMSE ratios, CRPS, log score, 80% coverage, PIT histograms
  - Diebold–Mariano (HLN-corrected) tests
  - regime-conditional rankings with real-time regimes
  - rolling relative accuracy
  - overlap-tempered predictive-likelihood weights
  - an equal-weight ensemble
- **Recession calibration:** expanding-window probit with a 12-month NBER dating lag, Brier skill and reliability table.
- **Response Lab (Layer IV):** local projections with HAC bands, state dependence and identification labels (associational / recursive / external shock).
- **Integrity checks in the Link Screen:**
  - family-wise p-values for the peak lead (max-statistic circular-shift null)
  - split-sample lag validation
  - annual-sample (non-overlapping) correlations
- Real-time (expanding-window) quintiles in the Event Lab, with a hindsight toggle for comparison.
- Publication lags and revisability in the catalog; `arena/information.py` aligns features to what was published.
- **ALFRED first-release vintages:** `augur refresh --vintages`, `--vintage first`.
- New series: REALLN, CONSUMER (credit-allocation split), GFDEGDQ188S (fiscal state), GDPDEF, PCEPI; Divisia M4 via user file.
- **Data Ledger** tab with provenance of every series.
- **Watermarking:** every synthetic figure is stamped.
- `augur arena` CLI; the static report includes the arena scoreboard.
- **Repo hygiene:**
  - src layout, ruff, GitHub Actions CI, constraints file
  - ADRs, AGENTS.md/CLAUDE.md, LICENSING.md, SECURITY.md
  - data folder policy
- 42 tests, including a no-peek leakage test, an end-to-end cache-mode pipeline test, search-bias placebo tests and scoring-rule checks.
### Known issues
- Dash 4 deprecates `dash_table.DataTable`; migrate the tables to dash-ag-grid before Dash 5.
- Live FRED/ALFRED integration has not yet been run end to end (verified with mocked responses and a cache-mode pipeline test).
### Changed
- Link verdicts now require the family-wise and split-sample checks; the v0.1 band-only verdicts were too permissive.
- Public naming is neutral (ADR 0007).
- Python ≥ 3.11.

## [0.1.0] - 2026-12-11
### Added
- First prototype: transmission-chain Instrument Panel, Money & Velocity, Fed Plumbing, Credit & Curve, Lead–Lag Lab, Event Lab, research questions, methodology.
- FRED client (API or keyless CSV) with parquet cache, demo mode, static HTML report, 26 tests.
