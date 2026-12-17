# 0008 · Four dates, a release calendar, and calendar-exact arithmetic

**Status:** accepted (v0.2.1). Supersedes the information-set mechanism of ADR 0003 (its principles stand).

## Context
The independent v0.2.0 review found two temporal defects:
- GDP was used before its official publication date.
- A missing CPI observation corrupted year-over-year inflation.

Reproduction confirmed both. v0.2.0 shifted every series by a fixed per-series lag, so it could not see that BEA cancelled the Q3-2025 advance estimate, which was first published 2025-12-23 rather than late October. And it dropped FRED's missing October-2025 CPI row and then shifted by 12 *rows*, turning November's 12-month change into a 13-month change.

The deeper cause was that v0.2.0 had one notion of "date" where four are needed. Its no-peek test defined "unpublished" with the same lag table the code used, so a wrong lag could never fail it.

## Decision
1. **Four dates, named everywhere.**
   - *Observation date:* the period a value describes, dated by its start.
   - *Release date:* first publication.
   - *Vintage date:* which revision is used.
   - *Forecast origin:* a month m, meaning the information available at the end of m.
2. **Calendar-exact arithmetic (`temporal.py`).**
   - Monthly and quarterly series are loaded onto a complete period grid, so missing periods are explicit NaN rows.
   - All period-to-period operations are date-based (`calendar_lag`, `pct_change_months`, …). A gap stays a gap.
   - A ratchet test forbids `.pct_change(` and caps reviewed `.shift(` uses.
   - Missing observations are never imputed.
3. **Release calendar (`release_calendar.py`), three tiers:**
   1. ALFRED `realtime_start` of the first vintage. Exact, needs an API key.
   2. Documented, sourced exceptions: shutdown-delayed or cancelled GDP and PCE releases (2013, 2018–19, 2025–26).
   3. Rule-based lags, with `mode="conservative"` adding a month as a robustness check.
4. **Transform, then release.** Signals are computed on observation dates, then made origin-indexed. At origin m a feature holds the newest observation released by m.
5. **Targets have a fixed calendar definition.** The target observation is τ(t) = t − L + h. Training rows are usable only once τ(s) was actually released (per the calendar).
6. **NBER dating** uses the Business Cycle Dating Committee's announcement dates, not a flat lag. Trough announcements took up to 21 months.
7. **Tests pin external facts:** the BEA/BLS dates, NBER announcements, and gap invariance under deleted observations. They do not pin Augur's own lag table.

## Consequences
Forecasts become staler around delayed releases, which is what a real forecaster saw. Release dates not in tiers 1–2 remain rule-based approximations. Known unencoded episodes are listed in `UNVERIFIED_GAPS`. With an API key, `augur verify-live` cross-checks every documented exception against ALFRED.

## Amendment (v0.2.2)
- **Release timing is independent of the value vintage.** Cached ALFRED release dates feed the calendar in revised mode as well.
- **First-release data is never replaced silently.** If any revisable series lacks first-release data, `build(vintage="first")` raises `FirstReleaseMissing` listing every affected series. Revised values are used only with an explicit `allow_revised_fallback=True` (CLI `--allow-revised-fallback`), and the Data Ledger shows the fallback.
- **Release dates travel as data.** `FetchResult.release_dates` carries them, never `Series.attrs`. pandas writes attrs into parquet metadata, and v0.2.1's attrs-held Series made every first-release write fail.
- **2018–19 PCE delays encoded** (Dec 2018 → 2019-03-01; Jan 2019 → 2019-03-29; Feb 2019 → 2019-04-29; BEA 19-06/19-14/19-18).
- **Arena shows point-in-time verification.** For each input it reports the share of observations whose release dates come from ALFRED, from documented exceptions or from rules.

## Amendment (v0.2.3)
- **A value built from several series is available only when its latest input is.**
  - Observation-level composites are listed in `COMPOSITE_FEATURES` (series and month lags): currently `credit_gdp_g` = y/y of BUSLOANS + CONSUMER, using t and t−12.
  - They are timed by `ReleaseCalendar.origins_multi`, which takes the latest origin across all components and lags and the weakest verification tier.
  - Features combined at the forecast origin (`excess`, `real_ff`) need no entry: each part there is already the newest value published by that origin.
  - v0.2.2 timed the credit sum by BUSLOANS alone. A fixture with consumer credit released six weeks later let a withheld value move the June feature.
- **One manifest schema.** Every cache entry, revised or first-release, records series, vintage, source, fetch time, first and last observation, and count. Older entries are normalized on load, with missing fields left empty rather than invented. Provenance shown in the app is taken from the vintage actually in use.
- **Release-date coverage, not "verification".**
  - The Arena reports training and evaluation slices separately.
  - It keeps release-date status and value vintage apart.
  - It says "real-time inputs: yes" only when both the dates and the values are those an analyst could have had.

## Amendment (v0.2.4)
- **First-release growth uses same-vintage bases.**
  - `augur refresh --vintages` also fetches each revisable series' ALFRED vintage history (output_type=1, paged). It stores `base12`, the level of t−12 months in the vintage that first published t.
  - `VintageContext.growth12` divides by that base, so a rebasing between vintages cannot reverse a sign. The reviewer's case: August 2023 PCEPI over August 2022 is −2.24% stitched and +3.48% in one vintage.
  - With no same-vintage base, growth is NaN. The Arena says how many observations are affected and why, and an Arena whose target has none stops with an explanation.
- **First-release values feed the Arena only** (`Bundle.arena_inputs`). The Observatory and Exploration use the latest revised values (one vintage), with `Bundle.display_calendar`, which carries no first-release bases.
- **Market data and the month-end cutoff.**
  - Monthly averages of daily rates have publication lag 1.
  - Daily series are timed by the next business day, and weekly series by a week.
  - `ReleaseCalendar.monthly_mean_known` averages only the days published by the month's end; the curve feature and the recession backtest use it.
  - Rule-only timing is never reported as verified (the "market data: known at month end" label is gone).
