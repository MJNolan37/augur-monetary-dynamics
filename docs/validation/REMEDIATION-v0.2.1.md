# Remediation report — v0.2.1

v0.2.0 failed independent validation on four release blockers (P0) and one integration finding (P1). This report maps each finding to:
- the reproduction (run against a frozen copy of v0.2.0)
- the root cause
- the remediation
- the regression tests
- the evidence

The reviewer's full report was not available during remediation. Every finding was re-derived from scratch rather than taken on trust. Features were frozen: every change is a correction or validation infrastructure.

**Gate verdict** (`python scripts/validate.py`, `validation/results/gate-report.md`):
- Gates 1, 2, 3, 5, 6: **PASS**
- Gate 4 (empirical integration): **NOT RUN**
- Remediation release: **PASS**
- Empirical claims / public launch: **BLOCKED** until Gate 4 passes.

---

## P0-1a · Data used before official publication

**Reproduction.** In v0.2.0, real GDP for Q3-2025 was treated as known at the Oct-, Nov- and Dec-2025 origins, and Q4-2025 from Jan 2026. In fact:
- BEA cancelled the Q3 advance estimate and first published Q3 on **2025-12-23** (BEA 25-48).
- Q4's advance estimate moved to **2026-02-20** (BEA 26-11).
- PCE for Sep-2025 through Feb-2026 was similarly delayed.

**Root cause.** Availability was a fixed per-series lag. Release delays and cancellations are invisible to a fixed lag. The deeper cause: v0.2.0 had one notion of "date" where four are needed, and its no-peek test perturbed values "unpublished" by the *same* lag table. A wrong table therefore produced the same wrong answer in the code and in the test.

**Remediation** ([ADR 0008](../adr/0008-temporal-data-model.md)):
- Four distinct dates: observation, release, vintage and forecast origin.
- `release_calendar.py` with three tiers:
  1. ALFRED first-release timestamps (exact, API key)
  2. Sourced exceptions for shutdown-delayed or cancelled GDP and PCE releases (2013, 2018–19, 2025–26)
  3. Rule-based lags, plus a `conservative` robustness mode
- Arena features are computed on observation dates, then made origin-indexed by release date.
- Targets have a fixed calendar definition. Training rows count only once their target was actually released.
- NBER recession labels follow Business Cycle Dating Committee announcement dates. These ranged from 4 to 21 months after the turning point, so a flat 12-month lag was wrong for troughs.

**Regression tests** (`tests/test_temporal.py`):
- `test_regression_gdp_q3_2025_not_known_before_dec_23_2025`
- `test_regression_arena_features_respect_gdp_release`
- `test_pce_shutdown_delays`
- `test_target_resolution_uses_release_calendar`
- `test_alfred_release_dates_override_rules`
- `test_nber_label_knowability` (6 cases)
- `test_documented_exceptions_are_later_than_rule`
- `test_arena_forecasts_do_not_peek_under_release_calendar` (cutoffs 2005-06 and 2025-11)

**Evidence.** Tests pass and are pinned to agency dates. `augur verify-live` cross-checks every documented exception against ALFRED (Gate 4, not yet run).

**Residual.** Release dates outside the documented exceptions remain rule-based until ALFRED dates are fetched. Known unencoded episodes: `UNVERIFIED_GAPS` (1995–96 shutdowns; 2018–19 monthly BEA releases).

## P0-1b · Missing observation distorts year-over-year inflation

**Reproduction.** FRED omits October-2025 CPI (BLS published none). v0.2.0 dropped the row, then shifted 12 *rows*, so November 2025's "y/y" compared with October 2024: a 13-month change (6.35% vs the correct 5.99% in the reproduction).

**Root cause.** Positional period arithmetic (`shift`, `pct_change`, `diff`) applied to series with dropped rows. An inventory found about 30 such sites across transforms, money, credit, lead–lag, events, the Arena and local projections. The synthetic test world had no gaps, so nothing exercised them.

**Remediation:**
- `temporal.py`: complete period grids (gaps are explicit NaN), date-based `calendar_lag`, `pct_change_months` and `diff_months`. All sites converted.
- Quarterly averages require all three months.
- The weekly liquidity series uses a complete 7-day grid.
- No imputation.
- Synthetic data now mirrors the real October-2025 CPI and unemployment gaps.

**Regression tests:**
- `test_regression_missing_cpi_month_does_not_distort_yoy`
- `test_demo_data_mirrors_real_october_2025_gaps`
- `test_calendar_lag_is_date_based`
- `test_gap_invariance_of_research_menu`: deleting one observation may change only values inside its 12-month echo, across every research series
- `test_no_positional_period_arithmetic_in_source`: a ratchet that forbids `.pct_change(` and caps reviewed `.shift(` uses per file

## P0-2 · False positives in the lag test

**Reproduction** (faithful copy of the v0.2.0 algorithm, R = 1000 per cell): rejection of independent pairs at nominal 5% was **0.054–0.319** for stationary processes (worst: small n, high persistence) and **0.45–0.70** with independent level shifts. Consistent with, and broader than, the reviewer's 16% and 19%.

**Root cause.** Not the threshold. The restricted circular-shift null produced heavily overlapping lag windows, leaving only about (n − 72)/31 independent null replicates. The test degenerated toward "peak beats every other alignment", which predicts about 28% at n = 120. Persistence adds wrap-around non-stationarity. An "exact" all-shift rank test fixes validity but has **zero power** (p ≥ ~0.10), from the same mechanism. Derivation: [statistical-validity.md](statistical-validity.md).

**Remediation** ([ADR 0010](../adr/0010-null-selection-by-monte-carlo.md)):
- Seven null methods evaluated across 7 processes × 3 sample sizes.
- New default: **prewhitening plus IAAFT surrogates** (independent replicates, full lag search each).
- Pre-registered criteria: size ≤ 0.07 in every stationary cell; power ≥ 0.90 at correlation ≈ 0.4, n ≥ 300.
- Measured: size **0.032–0.063**; power **≥ 0.99**.

**Expanded adversarial validation** (beyond the review):
- **Granger tests** are oversized on overlapping y/y data (0.17; 0.11 after Holm). They are now Holm-adjusted and labeled descriptive.
- **Diebold–Mariano** is mildly oversized (0.067–0.076). It is now Holm-adjusted, with the measured size stated in the app.
- **Local-projection bands** under-covered under v0.2.0's HAC bands (miss 0.13–0.19 vs 0.10). Replaced with lag-augmented LP and robust errors: miss 0.104–0.124.

**Regression tests** (`tests/test_statistical.py`):
- `test_regression_v020_null_was_oversized`
- `test_default_null_controls_false_positives` (iid, AR(0.9), y/y, t₃)
- `test_default_null_has_power`
- `test_default_method_is_the_validated_one`
- `test_peak_test_refuses_short_or_gappy_samples`
- `test_holm_adjustment`

Full Monte Carlo: `validation/statistical/`.

**Residual.** Independent level shifts still give about 6–7% size, for every method tested. Granger tests remain descriptive.

## P0-3 · Arena ranked models on different evaluation periods

**Reproduction.** In v0.2.0, "Policy stance & curve" and the ensemble were scored from 1992-12; the other models from 1985. All rows were sorted together. Each row's RMSE-vs-naive ratio was paired on that model's own origins. The *ranking across rows* was the unfair part.

**Remediation** ([ADR 0009](../adr/0009-common-sample-comparisons.md)):
- Rankings use one head-to-head sample: identical origins, target definition and horizon.
- Under-covering models are excluded from the ranking and listed with the reason.
- Maximum-history results move to a separate, non-ranking diagnostic table.
- Regimes, rolling ratios, weights and the ensemble all use the common sample.
- DM p-values are Holm-adjusted.
- The default window is `auto`, the period in which every model can be ranked.

**Regression tests** (`tests/test_arena_comparability.py`):
- `test_ranked_models_share_identical_origins_targets_and_horizon`
- `test_regression_v020_mixed_sample_ranking_is_now_excluded`
- `test_auto_window_ranks_every_available_model`
- `test_individual_table_is_separate_and_labeled`
- `test_ensemble_only_uses_common_sample`
- `test_multiple_comparison_adjustment_present`
- `test_regimes_and_rolling_use_common_sample`

## P0-4 · Private files in the distributable

**Reproduction.** The v0.2.0 ZIP contained four private collaboration files. The new artifact inspector flags them, and it also flags the **v0.1.0** archive: its README and two root-level documents contain private collaboration references. Both archives are preserved unchanged as historical records and must not be distributed.

**Root cause.** Archives were made by zipping the working tree, relying on `.gitignore`. Git rules describe a repository, not an archive, and nothing inspected the shipped artifact.

**Remediation** ([ADR 0011](../adr/0011-release-allowlist.md)):
- Private records moved out of the project tree into a separate private archive.
- `scripts/build_dist.py` builds from `release/allowlist.txt` only, with a per-file SHA-256 manifest and reproducible bytes.
- `scripts/verify_dist.py` inspects the **built archive** against `release/policy.toml`: forbidden paths and content, required members, version folder, checksums.
- A failed check deletes the archive.
- CI builds and verifies.

**Regression tests** (`tests/test_release.py`):
- `test_built_archive_passes_policy`
- `test_archive_contains_no_private_or_data_files`
- `test_regression_planted_private_file_is_caught`: a private file is planted *and* allowlisted; verification must still fail
- `test_regression_secret_in_source_is_caught`
- `test_allowlist_excludes_files_gitignore_would_also_exclude`
- `test_build_is_reproducible`

## P1 · Authenticated FRED and live ALFRED unverified

**Status:** still unverified. FRED hosts are blocked from the remediation environment. Nothing in this release claims live integration.

**Remediation.** `augur verify-live` records live-only evidence, with no mocks:
- fetches every series
- confirms October-2025 CPI is absent
- with an API key, compares catalog units and frequencies with FRED metadata, fetches ALFRED first releases, and checks every documented release exception against ALFRED's first-vintage dates

Gate 4 passes only on fresh live evidence. In this environment it records **NOT RUN** for all 34 checks.

---

## Why validation missed these (double loop)
Every v0.2.0 check validated the system against its own assumptions:
- lag tables tested by the same lag tables
- methods tested only on effects that existed
- a synthetic world without gaps
- comparisons never required to share a sample
- packaging tested through `.gitignore` instead of the artifact

v0.2.1 adds evidence from outside the system: agency calendars, negative controls with known truth, and inspection of the shipped archive. These are organized as six gates ([ADR 0012](../adr/0012-validation-gates.md), [validation architecture](README.md)).

## Test and lint results (this release)
- 84 tests pass under both pandas 3.0.5 and pandas 2.2.3 (Python 3.13).
- ruff check and format: clean.
- Monte Carlo: `validation/results/mc_summary.md`. Gate report: `validation/results/gate-report.md`.
