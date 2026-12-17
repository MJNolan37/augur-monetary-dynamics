# ADR 0013 — Granger tests on overlapping rates: redesign proposal

**Status:** Proposed. Not accepted, not implemented. The feature freeze holds.

## Context
The Lead–Lag panel shows Granger F-tests at lags 1, 3, 6, 9 and 12 on monthly changes, Holm-adjusted across those five lags.

On unrelated pairs of overlapping 12-month rates, the smallest Holm p falls below 0.05 in:
- 85/500 = **17.0%** of pairs [14.0–20.5%] in the shipped study
- 58/300 = **19.3%** [15.3–24.2%] in the reviewer's fresh run (round 4)
- 59/300 = **19.7%** [15.6–24.5%] in the reviewer's second fresh run (round 5); the two independent runs pooled: 117/600 = 19.5% [16.5–22.9%]

On white noise and AR(0.5) the rate is 3.6% and 4.4%.

The cause is the test, not the adjustment. Differences of overlapping y/y rates carry an MA(11) structure that the F-test's homoskedastic, serially uncorrelated errors do not model. Most menu series are y/y rates, so the oversized case is the typical case.

## Current treatment (v0.2.6; note wording v0.2.7)
The table is labelled descriptive. Its note leads with the rate that applies to y/y series: "roughly 17–20%" since v0.2.7 (v0.2.6 said 17–19%, which the round-5 point estimate of 19.7% exceeded). It does not feed the Link Screen verdicts, the Arena or any gate.

Our assessment is that this is an adequate disclosure for a research instrument, because:
- the numbers are shown with their measured error rate at the point of use
- they cannot change any verdict

It would not be adequate if Granger results were promoted to a verdict, a ranking or a headline claim.

## Options for a redesign (each to be justified by Monte Carlo before adoption)
1. **Test on the right transformation.**
   - Run Granger on month-over-month log changes of the underlying levels instead of differences of y/y rates.
   - This removes the induced MA(11) structure at the source.
   - It changes the hypothesis (short-run predictability), so it needs its own label.
2. **Robust inference.** Replace the F-test with a Wald test using HAC errors (bandwidth ≥ 12) or the lag-augmented approach already used for local projections.
3. **A surrogate null.** Like the lead–lag test: prewhiten X, then build IAAFT surrogates of X and use the same five-lag Holm statistic.
   - Calibrated by construction for stationary inputs.
   - Slower.

## Acceptance criteria to pre-register before any implementation
- Size of the displayed statistic ≤ 0.07 (point estimate) on iid, AR(0.5), AR(0.9) and overlapping y/y processes at n = 400, R ≥ 500.
- Power reported for a planted lag-6 relation.
- Calendar invariance as in v0.2.6.
- The method and threshold are fixed before the simulation is run.
