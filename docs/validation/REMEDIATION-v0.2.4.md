# Remediation map — v0.2.4

v0.2.4 is a remediation-only release, and feature development stays frozen. The independent review of v0.2.3 confirmed that the three v0.2.2 blockers were fixed. It found three new ones:

- first-release growth that mixes vintages
- monthly fed funds used before publication
- a Gate 4 that accepted contradictory evidence

All tests named below are in `tests/test_v024_regressions.py` unless another file is given. The v0.2.2 and v0.2.3 regressions (`tests/test_v022_regressions.py`, `tests/test_v023_regressions.py`) are kept and pass.

**Live status:** authenticated FRED/ALFRED has **not been run**, because the build environment cannot reach FRED. Gate 4 is NOT RUN, and empirical claims and public launch remain gated.

---

## Finding 1 — First-release PCE could reverse the sign of inflation

**Reproduced (v0.2.3):**

- **Fixture:** the reviewer's public ALFRED facts, through the production parser and cache with only HTTP stubbed.
  - August 2022 PCEPI first published 123.721 (vintage Sept 30, 2022).
  - August 2023 first published 120.953 (vintage Sept 29, 2023).
  - In that same vintage, August 2022 reads 116.890.
- **Result:** the August 2023 target (origin 2022-09, h = 12) and the September 2023-origin `pi_pce` feature were both **−2.2373%**. The comparable rate is **+3.4759%**, consistent with BEA's reported +3.5%.

**Root cause:**

- First-release mode stitches each observation from the vintage that first published it, and the 2023 comprehensive update rebased the index between those vintages.
- Every 12-month growth rate divided levels from different vintages: targets, Arena features, and the Observatory and Exploration views.

**Fix:**

- `src/augur/data/fred.py`:
  - `FredClient.fetch_vintage_history` fetches every real-time period (ALFRED output_type=1, paged at 100,000 rows). It rejects responses without real-time periods.
  - `same_vintage_base` returns, for each observation t first released on r_t, the level of t−12 months whose real-time period contains r_t. A rebased level published the same day is the one selected.
  - `refresh_first_release` stores it as `base12` beside each first release. If the history is unavailable it keeps the first releases and says so in the status.
  - `DataStore` exposes the bases for the series it serves as first releases.
- `src/augur/release_calendar.py`: `VintageContext`, carried by `ReleaseCalendar.vintages`.
  - `growth12` divides by the same-vintage base. Revised series keep ordinary y/y growth.
  - `growth12_sum` handles same-month sums component by component.
  - With no comparable base, growth is NaN, never stitched.
- `src/augur/arena/models.py`: every 12-month growth in `build_features` and `target_series` goes through `growth12`/`growth12_sum`. That covers the inflation targets and features, M2, credit, real estate credit and GDP trend growth.
- `src/augur/model.py`:
  - In first-release mode, first-release values feed **only the Arena** (`Bundle.arena_inputs`).
  - The Observatory, Exploration and Response Lab use the latest revised values: one coherent vintage, with `Bundle.display_calendar`, which carries no first-release bases.
  - The banner states the split.
- **Unavailable is explained.**
  - The Arena adds a note per affected series (e.g. "First-release growth unavailable for 1 observation(s) of PCEPI: …").
  - The coverage table gains a **growth basis** column (same vintage (ALFRED) / latest vintage / unavailable with reason).
  - An Arena whose target has no comparable growth raises `ArenaUnavailable` with the reason. The CLI stops with it and the app shows it.

**Tests:**

| Test | Checks |
|---|---|
| `test_same_vintage_base_reads_the_level_current_when_t_was_first_published` | The rebased level published the same day is the base (116.890, not 123.721) |
| `test_reviewer_counterexample_august_2023_target_and_september_feature` | End to end (refresh → cache → build → Arena): the stitched value is −2.2373%; the target at origin 2022-09 (obs 2023-08, resolved 2023-09) is +3.4759%; the September 2023 feature is +3.4759%; the naive forecast is scored against +3.4759%; growth basis "same vintage (ALFRED)" |
| `test_missing_same_vintage_level_is_unavailable_and_explained` | Without the September 2023 vintage of August 2022, the target is unavailable (not −2.24%), the feature falls back to July's comparable rate, and the note names the gap |
| `test_first_release_cache_without_bases_cannot_score_and_says_why` | A v0.2.3-style values-only cache raises `ArenaUnavailable` with the reason |
| `test_observatory_and_exploration_use_one_coherent_vintage_in_first_mode` | Display data and research series are latest revised; the provenance states it |

## Finding 2 — The policy-rate model used monthly fed funds before publication

**Reproduced (v0.2.3):**

- ALFRED shows January 2024 `FEDFUNDS`, and the January 31 daily rate, first published on February 1, 2024. Augur gave monthly `FEDFUNDS` a zero-month lag and labelled it known at month end.
- Adding 1 pp to the withheld month moved the policy-stance forecast at that month's origin, for both January 2024 and November 2025.
- On the synthetic fixture, the PCE target moved 3.7619% → 3.6111% (January 2024) and 4.5472% → 4.4037% (November 2025). The reviewer's figures on captured FRED data were 3.4989% → 3.5629%.

**Root cause:**

- Monthly averages of daily rates are published the first business day of the next month, but they were timed as known at the end of their own month.
- Daily series were timed as known on their own date. Their monthly mean, used by the curve feature and the recession backtest, therefore included the month's last business day, which is published the next month.

**Fix:**

- `src/augur/catalog.py`: `FEDFUNDS`, `TB3MS`, `GS10` and `GS2` have publication lag 1.
- `src/augur/release_calendar.py`:
  - Daily observations are timed by the next business day and weekly ones by a week.
  - `monthly_mean_known` averages only the days published by the month-end cutoff.
- `src/augur/arena/models.py`: the curve feature uses `monthly_mean_known`.
- `src/augur/arena/backtest.py`: `recession_backtest` uses `monthly_mean_known`.
- **Labels.** The "market data: known at month end" status, which marked rule-only inputs as real-time, is removed. Rule-only timing is "assumed (rule-based)" and "real-time inputs: no: assumed release dates".
- `scripts/gen_catalog_doc.py` and `docs/data-provenance.md` are regenerated.

**Tests:**

| Test | Checks |
|---|---|
| `test_withheld_monthly_fed_funds_cannot_move_that_months_forecast[2024-01 / 2025-11]` | +1 pp on the withheld month: `real_ff` and every policy-stance forecast through that origin are unchanged; the next origin uses it |
| `test_last_business_day_spread_is_not_known_at_that_month_end[2024-01-31 / 2025-11-28]` | The month-end day cannot move the curve feature or any recession forecast; the previous business day can |
| `test_monthly_market_averages_are_published_the_next_month` | Lags pinned; January 2024 → February origin (ALFRED fact) |
| `test_rule_only_inputs_are_never_labelled_real_time` | FEDFUNDS and T10Y3M are "assumed (rule-based)", not real-time |

## Finding 3 — Gate 4 accepted contradictory evidence

**Reproduced (v0.2.3):** in an isolated copy, an evidence file with `transport: "fredgraph-csv"`, top-level `gate: "PASS"` and one ALFRED check marked NOT RUN made `gate_empirical()` return `True`.

**Root cause:** the gate trusted the file's own top-level verdict.

**Fix:** a new module, `src/augur/live_evidence.py`. `assess()` derives the verdict and never reads it from the file.

- **FAIL** for:
  - malformed evidence
  - contradictory evidence (a top-level verdict that disagrees with the checks, or one check recorded with different statuses)
  - future-dated evidence
  - any failed check
- **NOT RUN** unless all of the following hold:
  - the transport is the authenticated FRED API
  - every required named check passed; `required_checks()` is derived from the code (31 catalog fetches, the October 2025 CPI absence, catalog units, and every documented release exception)
  - the HTTP responses came from `api.stlouisfed.org`, with status 200 and server dates within the run
  - the evidence is ≤ 30 days old
  - the release identity matches: version plus a SHA-256 over the package source

Supporting changes:

- `src/augur/data/fred.py`: `FredClient` logs the host, status and server `Date` of every real HTTP response.
- `src/augur/cli.py`: `augur verify-live` records `release`, an `http` summary and its own `assessment`.
- `scripts/validate.py`: `gate_empirical(path=None)` uses `assess`.

**Tests:**

| Test | Checks |
|---|---|
| `test_complete_authenticated_evidence_passes` | Positive: complete authenticated evidence → PASS |
| `test_reviewer_contradictory_keyless_evidence_fails` | The reviewer's file → FAIL (contradictory) |
| `test_gate4_rejects_bad_evidence[…]` | Missing → NOT RUN; malformed → FAIL; keyless → NOT RUN; stale → NOT RUN; future-dated → FAIL; wrong release → NOT RUN; fixture without HTTP evidence → NOT RUN; incomplete → NOT RUN; failed check → FAIL; conflicting duplicates → FAIL |
| `test_gate4_script_rejects_the_reviewer_file` | `scripts/validate.py` on that file → not True |
| `test_fixture_run_of_verify_live_works_but_cannot_pass_gate4` | `augur verify-live` through its CLI on a complete fixture: every check passes and exits 0, yet Gate 4 is NOT RUN (no HTTP evidence) |
| `test_http_provenance_is_recorded_from_real_responses` | The client records host, status and server date |

## Reproducing the three counterexamples

`repro_v023_findings.py`, supplied with the private record, replays all three against an unpacked release tree.

| Counterexample | v0.2.3 | v0.2.4 |
|---|---|---|
| Aug 2023 PCE target | −2.2373% | +3.4759% |
| Sep 2023-origin PCE feature | −2.2373% | +3.4759% |
| Jan 2024 policy-stance forecast, FEDFUNDS +1 pp | moves | unchanged |
| Nov 2025 policy-stance forecast, FEDFUNDS +1 pp | moves | unchanged |
| Gate 4 on contradictory keyless evidence | `True` | `False` |

## Still open (carried forward, not in this release's scope)

- First-release mode on real data:
  - Observations older than ALFRED's archive carry the first *archived* vintage date, which delays them. This has to be measured in the first credentialed run.
  - Monthly averages of daily market rates are timed by rule only, so they are never "real-time: yes" until their ALFRED dates are fetched.
- FRED catalog unit drift (BOGMBASE, INDPRO).
- The Granger view's Holm family, and Granger's oversize on y/y data.
- Degenerate forecast distributions.
- Recession labels.

## Evidence pack

| Check | Result |
|---|---|
| Full test suite | 147 passed |
| Lint / format | clean |
| Validation gates | `validation/results/gate-report.md`; Monte Carlo provenance current (no exercised source changed) |
| Archive inspection | `scripts/verify_dist.py` on the built ZIP |
| v0.2.3 counterexamples | 0/5 cleared on v0.2.3; 5/5 cleared on the delivered v0.2.4 archive |
| v0.2.2 blockers, v0.2.1 cases | Still cleared on the delivered archive |
| Demo CLI, Dash smoke | Demo app, plus a non-demo app served from a refreshed first-release cache |
| Live FRED / ALFRED (authenticated) | **NOT RUN** |
| Source control | Not yet in Git: no commit SHA or CI run to cite. The archive carries a per-file SHA-256 manifest, and live evidence records a SHA-256 over the package source |
