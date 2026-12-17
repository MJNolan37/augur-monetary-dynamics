# Methodology

This is the canonical methodology; the app's Guide → Methodology tab renders the same text from `src/augur/app/methodology.md`.

See also: [data provenance](data-provenance.md) · [architecture](architecture.md) · [ADRs](adr/README.md).

### The four layers
Augur separates kinds of claims, because each kind needs different evidence.

| Layer | Question | Claim type | What it can't tell you |
|---|---|---|---|
| I · Observatory | What is happening? | Measurement, identities | Why it is happening |
| II · Exploration | What relationships appear? | Association, screened for search bias | Whether they forecast, or are causal |
| III · Arena | What would have forecast well, in real time? | Out-of-sample prediction | Causation; the "truth" of a theory |
| IV · Response Lab | What follows a shock? | Conditional response | Causation, unless the shock is identified |

*Observation is not explanation, prediction is not causation, simulation is not evidence.*

### Data
All series come from FRED, as defined in `catalog.py`. For each series the catalog records:

- units and frequency
- monthly aggregation: stocks use the period's **last** value; rates and flows use the **mean**
- the scale factor to USD billions
- the **publication lag**
- whether the series is **materially revised** after release

Quarterly series are forward-filled only within their quarter. M1 has a structural break in May 2020. Divisia M4 and external shock series are user-supplied files (`data/external/`).

### Four dates
- **Observation date:** the period a value describes, dated by its start.
- **Release date:** when the value was first published.
- **Vintage date:** which revision of the value is used.
- **Forecast origin:** a month *m*, meaning the information available at the end of *m*.

Monthly and quarterly series sit on a complete calendar grid, so a missing observation (e.g. October 2025 CPI, never published) is an explicit gap. All period arithmetic is date-based, so a gap never shifts its neighbours. Missing values are not imputed.

Release dates come from three tiers:
1. ALFRED first-release timestamps, when fetched (exact).
2. Documented agency exceptions: shutdown-delayed or cancelled GDP and PCE releases in 2013, 2018–19 and 2025–26, each with its source.
3. Conservative rule-based lags.

The Arena reports **release-date coverage** for every input, for the training slice (observations before the first evaluation origin) and the evaluation slice separately: the share of release dates from ALFRED or documented exceptions (tiers 1–2) versus assumed (tier 3). Release dates and value vintage are reported apart. "Real-time inputs: yes" requires both verified dates and first-release (or never-revised) values. By default neither holds, so Arena results are **pseudo-real-time**. First-release values are never replaced by revised values silently: missing first-release data stops the run unless the fallback is explicitly accepted.

**First-release growth never mixes vintages.** A first-release series stitches each observation from the vintage that first published it, and a comprehensive revision can rebase an index between those vintages. In the September 30, 2022 vintage August 2022 PCEPI reads 123.721; in the September 29, 2023 vintage, after the rebasing, August 2022 reads 116.890 and August 2023 first appears at 120.953. Dividing the two first releases gives −2.24%; the comparable rate is +3.48%. Augur therefore computes first-release 12-month growth against the year-earlier level *as published in the same vintage* (ALFRED real-time periods). Where that level is not available, growth is reported as unavailable, never stitched. First-release values feed only the Arena. The Observatory and Exploration always use one coherent vintage, the latest revised values.

**Month-end cutoff for market data.** Monthly averages of daily rates (FEDFUNDS, TB3MS, GS10, GS2) are published on the first business day of the next month; for example, January 2024 FEDFUNDS first appears in ALFRED on February 1, 2024. They are usable from the next month's origin. Daily series are published the next business day, so the curve feature at origin *m* averages only the month-*m* days published by its end, and the month's last business day is left out. Rule-based timing is never labelled as verified, for market data or anything else.

A value computed from several series at the same observation month (e.g. business plus consumer credit, then its y/y growth) is available only once **all** its inputs, including the year-earlier ones, have been released. Its timing is only as verified as its least-verified input.

### Calculations (Layer I)
- **Growth rates.** Year-over-year = $x_t/x_{t-p}-1$. Daily and weekly series are made monthly first.
- **Equation of exchange.** $V = \text{NGDP}/\bar M$, using quarterly-average M2 (FRED's M2V construction). In log growth, $g_M + g_V = g_P + g_Y$ holds exactly with the implicit GDP deflator. The tests check that the residuals are below $10^{-9}$.
- **Money-growth benchmark.** Trend real growth (trailing 10-year mean) + 2% target. A velocity-adjusted version uses target $+ g_Y - g_V$.
- **Net liquidity.** Fed assets − TGA − ON RRP. This is a market heuristic, not an official aggregate.
- **Credit impulse.** $\Delta_{12}(\Delta_{12} L_t)/\text{NGDP}_t$ (Biggs, Mayer & Pick, 2010).

### Exploration (Layer II)
- **Cross-correlation.** $\rho(k)=\text{corr}(x_{t-k}, y_t)$, with a band based on an effective sample size adjusted for autocorrelation.
- **Search-bias correction.** Choosing the best of 31 leads inflates significance.
  - The family-wise p-value prewhitens both series by $x$'s own AR model (order by AIC, every candidate order scored on the same estimation sample so that the choice does not depend on the data's units; v0.2.8), then repeats the whole lag search on 499 IAAFT surrogates of the filtered $x$. The surrogates preserve its spectrum and marginal distribution. A Fourier coefficient that is zero in exact arithmetic (common for 0/1 indicators, counts and other integer-valued data) has no phase; the surrogate gives it a random phase instead of one set by rounding error, so the test gives the same answer in any units and on any platform (v0.2.9). The p-value counts surrogate peaks at least as large as the observed one, ties included. For integer-valued data a surrogate peak can equal the observed one exactly; in floating point the two then differ by rounding error, so a surrogate peak within 1e-9 below the observed one is counted as a tie (v0.2.10). In exact arithmetic over 205,766 discrete comparisons, true ties differed by at most 2.8e-16 and distinct peaks by at least 9.9e-8. Lags whose statistics tie in the same way count as one peak, and the earliest is reported.
  - Both series are first placed on a complete monthly calendar, and the longest run of consecutive observed months is used. A dropped month and a missing (NaN) month behave identically. Too short a run returns "unavailable".
  - The method was chosen by Monte Carlo: size ≤ 0.07 in every stationary process tested, with high power (docs/validation/statistical-validity.md).
  - v0.2.0's restricted circular-shift null was oversized (10–31%) because overlapping lag windows made its draws dependent.
- **Split-sample check.** The lead is chosen on the first half of the sample and evaluated on the second.
- **Overlap.** Monthly year-over-year rates overlap by 11/12. An annual-sample correlation removes the overlap; the hypothesized sign must clear its ±1.96/√n band.
- **What the lead–lag p-value tests.** The scan's peak is descriptive (raw series, all overlapping months, the leads you select). The search-corrected test uses the longest gap-free run, prewhitened, over leads 0 to K, where K is capped at a quarter of that run. The chart states K, the gap-free n and the test's own best lead, shades the leads it did not test, and says when the displayed peak lies outside the tested range (the p-value then does not evaluate it).
- **Undefined statistics.** If a lead correlation cannot be computed (one series constant over part of the window), the search-corrected test is reported as unavailable, never as a p-value.
- **What "constant" means (v0.2.7).** A window is constant when its spread (max − min) is at most 1e-10 of its largest absolute value. Floating-point arithmetic rarely returns an exact zero spread for decimals: the mean of 300 copies of 0.1 is not exactly 0.1, and the "correlation" of the leftover rounding can be anything up to ±1. One rule (`nulls.is_constant`) now decides this for the descriptive scan, the rolling correlation, the regime check, the split-sample and annual checks, the Link Screen and the search-corrected test. The tolerance is about a million times double-precision rounding and far finer than any published series, so genuine variation is never treated as none.
- **No peak, and why.** When no lead has a correlation, the panel says which of four situations applies: too few overlapping months in either direction; overlap only where Y comes first (X never leads Y in the window, with a suggestion to swap X and Y); X and/or Y constant over every lead (named); or no defined correlation for another reason.
- **Regime buckets with tied boundaries.** When X's 20th and 80th percentiles are equal, the buckets are X below, at and above that value, so every month is in exactly one bucket. The panel says so instead of describing 20–60–20 buckets.
- **Dates are aligned by calendar, never by pandas' index union (v0.2.8).** Wherever two dated series are put side by side, the union of their dates is computed exactly (`augur.align`) and each value is placed on its own date. Some pandas releases drop dates when aligning regular series of different lengths: under pandas 3.0.5, a monthly X inside a longer Y lost every month after X ended, so the lead–lag scan lost the pairs in which X's last values lead Y.
- **Rolling correlation (v0.2.8).** Each 120-month window uses the months in which both x[t−k] and y[t] are observed and needs at least 80 of them. Its correlation is computed in two passes (centre within the window, then multiply), like every other correlation here. pandas' rolling `corr` subtracts products of running means; for series with a large level and small variation that loses almost every significant digit and returned values far outside [−1, 1].
- **Gaps in charts (v0.2.8).** A line never joins two observations across a period without data: missing months (and weeks, for weekly series) are drawn as breaks, a value with no observed neighbour is drawn as a point, and a chart with too few values says so.
- **Link Screen verdicts.** Each of the three checks is pass, fail or **unavailable**. A link with any unavailable check is "inconclusive", never positive. The family-wise p-value is shown with the lag and the contiguous sample it was computed on, which can differ from the full-sample peak lead shown beside it.
- **Event Lab.** Quintiles are **real-time** by default: each reading is ranked only against earlier readings. Every bucket reports its count of independent episodes.

### Arena (Layer III)
- **Information sets.**
  - Signals are computed on observation dates, then made origin-indexed with the release calendar: at origin $m$ a feature holds the newest observation released by the end of $m$.
  - The target has a fixed calendar definition, the observation month $\tau(t)=t-L+h$.
  - A training row is used only once its target observation had actually been released.
  - Tests pin this to real agency release dates and corrupt every unreleased value to confirm no earlier forecast changes.
- **Three dates per forecast.** Each forecast records its origin, the month its outcome describes, and the month that outcome was published. Charts plot outcomes at the month they describe. Rolling scores and combination weights update only when outcomes are published.
- **Fair comparison.** Rankings use one head-to-head sample: identical origins, target and horizon for every ranked model, each with a finite point and probability score. An origin where any model's forecast distribution is degenerate (zero spread, so its CRPS and log score are undefined) is dropped for every model, and the Arena says so. Models that don't cover the window are listed separately. Each model's own maximum-history results are shown only as non-ranking diagnostics.
- **Models.** Direct $h$-step OLS, refit annually on an expanding window. Every theory model includes current inflation, so it is judged on what it adds beyond inflation persistence. The model roster was fixed before any results were viewed.
- **Scores.**
  - RMSE relative to the naive forecast
  - CRPS and log score of a Gaussian predictive density (residual s.d. from the training window)
  - 80% interval coverage and PIT histograms
  - Diebold–Mariano tests with HAC variance ($h-1$ lags) and the Harvey–Leybourne–Newbold correction, also Holm-adjusted across the ranked models. A test needs 24 common origins and a loss differential that varies; otherwise it is unavailable, and both its raw and Holm p-values read n/a with the reason. Holm keeps an unavailable test in the family as if its p-value were 1, so the remaining adjusted values are conservative and an unavailable test never becomes a significance claim (v0.2.9).
- **Regimes.** High inflation, top-tercile money growth and an inverted curve are each defined using only information available at the forecast origin. A month whose regime cannot be identified from the data available then (for example before the yield-curve series begins, or before the real-time money terciles have 120 months of history) belongs to neither group, here and in the Response Lab's state-dependent projections (v0.2.9; earlier versions counted it as outside the regime). A regime is scored only with at least 24 common origins; when none qualifies, the panel says the breakdown is unavailable and lists the counts.
- **Weights.** Rolling predictive-likelihood weights from resolved forecasts, tempered by $1/h$ because overlapping forecasts repeat evidence. A weight is not the probability that a theory is true.
- **Recession calibration.** The probit is re-estimated on an expanding window, using only recession labels knowable at each origin: at least 12 months old, and covered by an NBER announcement made by then (announcement dates from the Business Cycle Dating Committee). It is scored with the Brier skill score against the base rate known at the time, plus a reliability table.

### Response Lab (Layer IV)
Local projections (Jordà, 2005): $y_{t+h}-y_{t-1}=\alpha_h+\beta_h s_t+\text{controls}+e$, with lag augmentation (the level of $y_{t-1}$ as a control) and heteroskedasticity-robust bands (Montiel Olea & Plagborg-Møller, 2021). Monte Carlo coverage of nominal 90% bands under a persistent-outcome null: 88–90% at horizons 0–24 (v0.2.0 HAC bands: 80–87%). Each result is labeled with its identification level:

- **Associational:** the shock is the raw change in X.
- **Recursive:** the shock is X's innovation. This assumes $y$ cannot move $x$ within the month.
- **External:** a user-supplied, externally identified shock.

State-dependent versions interact the shock with a real-time state. A state's response is reported at a horizon only if that state has at least 24 complete months there and its interaction is identified, meaning the shock varies within the state independently of the other regressors. Otherwise the panel names the state as not estimable, with the counts, and draws nothing for it: a state with no data has no estimate, and it is never shown as a zero response with a zero-width band. A state whose input series is not loaded cannot be selected. The 24-month minimum comes from a Monte Carlo study. With fewer months, a state's nominal-90% band covered the true zero in 44–81% of trials; with 24 to 48 months, in 82–89%; with 96 months, in 86–92%. These state-specific bands therefore run somewhat below nominal even when the state is supported (v0.2.10).

### Revisions
By default Augur uses today's revised data, which flatters historical signals. `augur refresh --vintages` downloads ALFRED first-release values, their release dates and each series' vintage history for revisable series (an API key is required), and `--vintage first` uses them in the Arena. This approximates a full real-time dataset but is not identical to one.

### Validation
The synthetic data plants a known structure:

- an 18-month money→inflation lag
- a known velocity semi-elasticity
- probit-generated recessions
- an unrelated "placebo" credit series

The tests require the analytics to recover what was planted and to reject the placebo. Synthetic figures are watermarked, and demo mode is the only mode that loads synthetic data.

### Known limitations
- **Release dates.** Outside the documented exceptions, release dates are rule-based approximations until ALFRED first-release dates are fetched (API key). Known unencoded episodes are listed in `release_calendar.UNVERIFIED_GAPS`.
- **Level shifts.** The lag test is oversized when both series contain independent level shifts: 5.6–8.8% at nominal 5% in the project's Monte Carlo (8.8% [7.2–10.7] for 120-month samples), and 9.7% [6.8–13.5] in the reviewer's fresh 300-pair run. Every candidate null tested shares this; growth-rate inputs reduce the risk. The stationary acceptance criterion (≤ 7%) does not cover this case, and the Link Screen states the caveat. (Corrected in v0.2.9: earlier text said ~6%.)
- **Revised data by default.** First-release mode needs an API key and covers revisable series only. It is an approximation of real-time data, not a full real-time vintage matrix.
- **Gaussian predictive densities.** CRPS and log scores assume normal errors with constant variance over the training window. Inflation errors are fat-tailed and heteroskedastic, so coverage should be read alongside the PIT histogram.
- **Small numbers of independent episodes.** Roughly a dozen recessions and a handful of inflation regimes since 1960. Regime-conditional rankings rest on few independent events.
- **Model choice is itself a degree of freedom.** The roster was fixed before results were viewed. Further additions should be logged in the CHANGELOG, with the date and a note on whether results had been seen.
- **Publication lags are conservative approximations,** not historical release calendars.
- **Recursive identification is weak for policy variables,** which respond to news within the month.

### References
- Biggs, M., Mayer, T., & Pick, A. (2010). Credit and economic recovery: Demystifying phoenix miracles. *SSRN Working Paper*.
- Diebold, F. X., & Mariano, R. S. (1995). Comparing predictive accuracy. *Journal of Business & Economic Statistics*, 13(3).
- Estrella, A., & Mishkin, F. S. (1998). Predicting U.S. recessions: Financial variables as leading indicators. *Review of Economics and Statistics*, 80(1).
- Gneiting, T., & Raftery, A. E. (2007). Strictly proper scoring rules, prediction, and estimation. *JASA*, 102(477).
- Harvey, D., Leybourne, S., & Newbold, P. (1997). Testing the equality of prediction mean squared errors. *International Journal of Forecasting*, 13(2).
- Jordà, Ò. (2005). Estimation and inference of impulse responses by local projections. *American Economic Review*, 95(1).
- Ebisuzaki, W. (1997). A method to estimate the statistical significance of a correlation when the data are serially correlated. *Journal of Climate*, 10(9).
- Holm, S. (1979). A simple sequentially rejective multiple test procedure. *Scandinavian Journal of Statistics*, 6(2).
- Schreiber, T., & Schmitz, A. (1996). Improved surrogate data for nonlinearity tests. *Physical Review Letters*, 77(4).
- Theiler, J., et al. (1992). Testing for nonlinearity in time series: the method of surrogate data. *Physica D*, 58.
- Montiel Olea, J. L., & Plagborg-Møller, M. (2021). Local projection inference is simpler and more robust than you think. *Econometrica*, 89(4).
- Haugh, L. D. (1976). Checking the independence of two covariance-stationary time series: a univariate residual cross-correlation approach. *JASA*, 71(354).
- Croushore, D., & Stark, T. (2001). A real-time data set for macroeconomists. *Journal of Econometrics*, 105(1).

*Citations are from the author's knowledge; verify details before formal publication.*
