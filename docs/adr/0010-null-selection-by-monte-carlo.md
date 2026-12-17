# 0010 · Choose inferential methods by measured size and power

**Status:** accepted (v0.2.1)

## Context
The reviewer measured 16% and 19% false-positive rates for the v0.2.0 lag test at a nominal 5%.

Reproduction found 10–31% for stationary series and 47–71% under level shifts. The root cause is overlap, not the significance threshold:
- The null drew *restricted* circular shifts, and neighbouring shifts produce overlapping 31-lag windows. A few hundred draws therefore contained only about (n − 72)/31 independent windows.
- At n = 120 the test effectively asked whether the observed peak beat *every other* alignment, which predicts a rejection rate of roughly 31/(31 + 78) ≈ 28%.
- Persistence adds a second distortion: wrapping a persistent series creates a discontinuity, which breaks the stationarity a circular shift relies on.

The obvious exact fix, ranking among all circular shifts, is valid but powerless. About 31 windows share the observed peak, so p ≥ ~0.10 always.

## Decision
- Inferential methods are chosen by **Monte Carlo size and power**, not by reasoning alone. The grid covers seven data-generating processes (iid, AR(1) at φ = 0.5/0.9/0.97, overlapping y/y sums, t₃-innovation AR, level shifts), three sample sizes and six candidate nulls. All runs are reproducible from fixed seeds, with Wilson intervals.
- **Default: prewhitening plus IAAFT surrogates** (`pw_iaaft`). X and Y are filtered by X's AIC-chosen AR model, then the full lag search is repeated on 499 IAAFT surrogates of the filtered X, which preserve its spectrum and marginal distribution.
- **Pre-registered acceptance criteria** (Gate 3):
  - size ≤ 0.07 in every stationary cell (R = 1000)
  - power ≥ 0.90 at true correlation ≈ 0.4 with n ≥ 300
- Other inferential outputs get the same treatment (`mc_inference_checks.py`): Granger, Diebold–Mariano, and local-projection band coverage. Where these don't meet nominal behaviour, the app labels them descriptive or adjusts them, and the measured rates are documented.

## Consequences
Positive controls (recovering planted effects) are no longer sufficient. Every inferential method needs a negative control. Level shifts remain a documented weakness of every candidate method.

## Amendment (v0.2.2): the calendar comes before the sample
Surrogate and Granger tests select the longest run of consecutive **calendar months**, after placing both series on a complete month-start grid.
- A month whose row was removed and a month present as NaN now behave identically.
- Non-month-start dates are rejected.
- v0.2.1 counted adjacent rows, so every-other-month data looked like 296 consecutive observations.

A separate application-path Monte Carlo (`mc_application_path.py`) exercises the app's entry point with dated inputs, including dropped months.

## Amendment (v0.2.3): unavailable is a state, not a pass
In the Link Screen each check (family-wise significance, split sample, annual non-overlapping sample) is pass, fail or unavailable. Any unavailable check makes the verdict "inconclusive". The annual check now gates the verdict: the hypothesized sign must clear ±1.96/√n. The p-value is shown with the lag and contiguous sample it was computed on, beside the full-sample peak lead.

## Amendment (v0.2.5): no statistic, no p-value
- **Undefined lead correlations.** A lead's correlation is undefined when one side of the lag window is constant. The peak over the family of leads is then undefined too.
- **What v0.2.4 did.** It still compared that missing peak with the null. Every comparison with NaN is False, so it returned the floor p-value 1/(B + 1): 0.002 with 499 draws, 0.005 with 199. The Lead–Lag chart displayed it.
- **What happens now.** `peak_test` returns `available: False`, with the reason, whenever any observed lead correlation or any surrogate statistic is non-finite. The Link Screen marks significance unavailable. The chart shows the reason instead of a p-value.
- **Crash guards.** Series with no defined correlation at any lead previously raised errors in the Link Screen, the split-sample check and the Lead–Lag view. All three now report unavailable.
- **Granger.** The Granger table the app displays (lags 1, 3, 6, 9 and 12, Holm-adjusted across those five) is produced by one function, `leadlag.granger_display`. The Monte Carlo study calls that same function, so its reported false-positive rate is the rate of the displayed table.

## Amendment (v0.2.6): the chart states which family the p-value tests
The Lead–Lag chart shows two different objects. Both are kept, and the chart now says which is which.

- **Descriptive scan:**
  - raw series, every month where both series are present
  - leads up to the user's selection
  - its peak is a description, not a test
- **Search-corrected test:**
  - the longest gap-free run, prewhitened, IAAFT null
  - leads 0..K, where K = min(selected maximum, n/4 of that run)
  - the n/4 cap is retained: it keeps every tested lead estimated on at least three quarters of the sample and bounds the size of the searched family
  - `peak_significance` now returns `max_lag_requested` and `max_lag_tested`

The chart title gives the tested range, the cap when it binds, the gap-free n, and the test's own best lead. A displayed peak beyond K is explicitly "outside the tested range, so this p-value does not evaluate it", and the untested leads are shaded on the chart. When the test's best lead differs from the displayed peak, the title says so. The Link Screen shows the tested range beside each p-value.

The reviewer's planted 30-month lead in 96 months now reads: tested leads 0–24 (selected 0–36), best lead 12, p = 0.925, with the 30-month peak marked as not evaluated. The cap was not removed to make the numbers agree.

## Amendment (v0.2.7): one rule for "constant"
A correlation is undefined when one side of its window is constant. v0.2.5 relied on the arithmetic returning NaN in that case. It does so for exact zeros and integers, but not for most decimals: centring 300 copies of 0.1 leaves rounding residue of about 1e-17, and the correlation of that residue can be anything up to ±1.

- **Descriptive scan.** pandas' `corr` returned such residue. v0.2.6 displayed peaks such as "lead k = 1, r = 1.00" for X = 0.1 and Y = 0.2 throughout, and "lead k = 24, r = −0.00" for a series with exactly 5% annual growth.
- **Search-corrected test.** The finiteness guards of v0.2.5 caught most cases, but not all. For a constant Y of 12.96 (300 months, leads 0–30), every lead correlation, prewhitened correlation and surrogate statistic was finite residue, and v0.2.6 returned p = 0.52 at lead 21 from a statistic of 5.6e-17.
- **Rolling correlation.** pandas returned ±inf for constant decimal windows.

**Rule.** A window is constant when max − min ≤ 1e-10 × max |value| (`nulls.is_constant`; exact zeros included). `nulls.lag_corrs`, the descriptive scan, the rolling, regime, split-sample and annual correlations, and the Link Screen all apply it.

**Why 1e-10.** It is about six orders of magnitude above double-precision rounding (about 2e-16 per operation) and far finer than the precision of any published economic series (seven significant digits at most).

**Unchanged:** the method, null, draws, lag cap, threshold and acceptance criteria. All three Monte Carlo studies were rerun because their hashed sources changed. Their inputs are never constant, so the rule cannot change their results; the rerun confirms they are identical (docs/validation/REMEDIATION-v0.2.7.md).

## Amendment (v0.2.8): the prewhitening order no longer depends on units
`fit_ar` chooses the AR order of x's prewhitening filter by AIC. Up to v0.2.7 it scored order 0 on all n observations and order p on its own n − p residuals. Rescaling the data by s then moved the comparison between orders p and 0 by 2·p·log(s). The chosen order, and with it the prewhitened statistic and the p-value, depended on the units of the data:

- multiplying a series by 100 drove the order to its maximum (24) for every one of 60 AR(0.9) null pairs tested;
- p-values moved by up to 0.65;
- 3 of 60 decisions at the 5% level flipped.

Every candidate is now scored on the same estimation sample (observations pmax..n−1), as AIC comparisons require. The order, statistic and p-value are then identical under any change of units or level (60 of 60 pairs, five unit and level changes; `tests/test_v028_regressions.py`).

The method, null (pw_iaaft), draws, lag cap, threshold and acceptance criteria are unchanged. The three Monte Carlo studies were rerun on the corrected source; the results and their differences from v0.2.7 are in docs/validation/REMEDIATION-v0.2.8.md.

## Amendment (v0.2.9): undefined phases and unavailable tests
**Surrogates.** Each IAAFT iteration keeps the current iterate's Fourier phases and imposes x's amplitudes. A coefficient that is zero in exact arithmetic has no phase. `np.angle` then returns the direction of its rounding error, and the full target amplitude at that frequency is injected along it. Integer-valued series (0/1 indicators, counts, quantized data) produce such zeros routinely. In v0.2.8, multiplying such a series by 100, or moving it to another platform, could change the surrogates and the p-value: 401 of 2,400 discrete comparisons in the v0.2.9 sweep changed p, and one decision flipped at 5%.

A coefficient below 1e-9 of its spectrum's norm now gets a uniformly random phase. That is the method's own treatment of a coefficient without phase information. Rounding-level zeros measure at most 7.4e-17 of the norm, and genuine coefficients at least 3.6e-5, across 49 million inspected. The draws come from a stream spawned from the test's generator, so a series without such zeros gets bit-identical v0.2.8 surrogates. That covers every continuous series tested, including all Monte Carlo inputs. Results: 0 of 3,360 unit comparisons change, and the method, null, draws, lag cap, threshold and acceptance criteria are unchanged.

**Multiplicity.** An unavailable test stays unavailable after the Holm adjustment. The family is fixed before the data are seen, so an unavailable member still counts in m and is treated as p = 1. That is valid whatever made the test unavailable, and it leaves every finite adjusted value exactly as v0.2.8 computed it. Before, NaN entered the running maximum: an all-unavailable family returned adjusted zeros, and a mixed family gave each missing member the last finite value. The Diebold–Mariano test is unavailable below 24 origins and also when the loss differential does not vary. A constant non-zero differential previously gave an infinite statistic and p = 0.

## Amendment (v0.2.10): ties in the exceedance count
The Monte Carlo p-value counts surrogate statistics at least as large as the observed one, ties included. With integer-valued inputs and no prewhitening, the observed peak and a surrogate peak can be exactly equal: both are square roots of ratios of integers. In floating point they differ by rounding error, whose sign depends on the input's units. v0.2.9 therefore counted a tie in one unit and missed it in another (review finding R8-04).

Null statistics within 1e-9 below the observed one are now counted as ties. The statistics are correlations, so this absolute tolerance does not depend on units. Evidence comes from an exact integer census of 205,766 surrogate comparisons over 48-, 120- and 300-month discrete trials:
- true ties differ by at most 2.8e-16 in floating point;
- distinct statistics differ by at least 9.9e-8.

The rule can only raise p, by one draw, and only for two statistics closer than 1e-9. Continuous inputs never come that close: no such case appeared in the census or the studies, and the study outputs are unchanged.
