# Statistical validity

This page covers how Augur's inferential outputs are calibrated, why v0.2.0's lag test was not, and what remains imperfect. Full generated tables: `validation/results/mc_summary.md`. Raw results: `mc_lag_screen.csv`, `mc_inference_checks.csv`.

## 1. The lag-searched peak test

**Question.** Is the best lead of X on Y, searched over lags 0–30, stronger than it would be if X and Y were independent but each kept its own persistence?

### Why v0.2.0 failed
v0.2.0 drew 300 circular shifts of X from the restricted range [36, n−36), repeated the 31-lag search on each, and compared the observed peak with those null peaks.

The defect is **overlap**, not the significance level:
- A shift *s* covers alignments *s … s+30*, and neighbouring shifts share 30 of their 31 alignments.
- The null draws therefore contain only about (n − 72)/31 independent windows: roughly 2.5 at n = 120.
- With so few windows, "observed peak in the top 5% of null peaks" collapses to "observed peak exceeds every other alignment". If all alignments are exchangeable, that happens with probability about 31/(31 + n − 72).

| n | Predicted by this mechanism | Measured (iid, R = 1000) |
|---|---|---|
| 120 | ≈ 0.28 | 0.198 |
| 300 | ≈ 0.11 | 0.079 |
| 600 | ≈ 0.055 | 0.055 |

Persistence adds a second distortion. Wrapping a persistent series creates a discontinuity, so shifted copies are not distributed like the original. Measured rejection reached 0.319 for AR(0.97) at n = 120, and 0.45–0.70 with independent level shifts.

**The tempting "exact" fix also fails.** Ranking the observed window among *all n* circular shifts is valid under exchangeability, but about 31 neighbouring windows share the observed peak. So p ≥ ~31/n, and the test **never rejected**: size 0.000 and power 0.000 in every cell. This is the same overlap mechanism, seen from the other side.

### Candidate nulls tested
| Method | Idea |
|---|---|
| `legacy_v020` | Faithful copy of the v0.2.0 algorithm (for reproduction) |
| `circular` | Rank among all circular shifts, circular correlations |
| `prewhiten` | Filter X and Y by X's AR(p) (AIC); analytic max-of-normals p-value |
| `sieve` | AR-sieve bootstrap surrogates of X |
| `phase` | Fourier phase-randomized surrogates of X |
| `pw_phase` | Prewhiten, then phase surrogates of the filtered X |
| **`pw_iaaft`** (default) | Prewhiten, then IAAFT surrogates of the filtered X, which preserve its spectrum *and* marginal distribution |

Every surrogate method gives independent null replicates, and each replicate repeats the full lag search.

### Monte Carlo design
- **Processes (pairs independent under the null):**
  - iid normal
  - AR(1) with φ = 0.5, 0.9, 0.97
  - "yoy": 12-month sums of AR(0.5) growth, which reproduce the overlap of monthly year-over-year rates
  - AR(0.9) with t₃ innovations
  - iid plus one independent level shift
- **Sample sizes:** n = 120, 300, 600.
- **Repetitions:** R = 1000 for size, R = 300 for power. Each test uses 199 null draws in the Monte Carlo; the application uses 499.
- **Power design:** y_t = β·x_{t−12} + u_t, with u from the same process, for true correlation ≈ 0.25 and 0.40.
- **Uncertainty:** Wilson 95% intervals throughout. These describe Monte Carlo error only.
- **Reproducibility:** fixed seeds (base 20261211).

### Results (default `pw_iaaft`; v0.2.8, confirmed unchanged in v0.2.9)
v0.2.9 changed the surrogate generator for one case: a Fourier coefficient that is zero in exact arithmetic now gets a random phase instead of one set by rounding error (ADR 0010, amendment v0.2.9). Every input in these studies is continuous, and no such coefficient occurs. All three studies were rerun, and their result files are byte-identical to v0.2.8's (`REMEDIATION-v0.2.9.md`).

v0.2.8 corrected the prewhitening filter's order selection, which had depended on the units of the data (ADR 0010, amendment v0.2.8). All three studies were rerun; the differences from v0.2.7 are in [REMEDIATION-v0.2.8](REMEDIATION-v0.2.8.md).
- **Size:** 0.034–0.062 across all 18 stationary cells. The largest is 0.062 [0.049–0.079] for overlapping y/y at n = 120. All cells meet the pre-registered criterion of ≤ 0.07 (v0.2.7: 0.032–0.063).
- **Power at true correlation ≈ 0.40:** ≥ 0.99 for n ≥ 300 in every process. At n = 120 it is 0.67–0.89.
- **Power at true correlation ≈ 0.25:** 0.87–1.00 for n ≥ 300, except overlapping y/y (0.67) and t₃ innovations (0.81) at n = 300. At n = 120 it is weak (0.21–0.36).

Trade-offs among the alternatives:
- `phase` is well-sized but weak when both series are persistent (power 0.17–0.56 at n = 300).
- `prewhiten` (analytic) is powerful but **oversized on overlapping y/y rates** (0.106–0.172), because an AR(p) cannot whiten an MA(11).
- `pw_phase` is oversized with heavy tails (0.071–0.089).
- `pw_iaaft` fixes both problems without giving up power.

### Discrete inputs (v0.2.9)
The studies above use continuous processes. 0/1 indicators, counts and quantized series were checked separately with fresh trials at the app's interactive setting (199 surrogates), 300 trials per cell, X discrete and Y an independent AR(0.5). Size at nominal 5%:

| X | n = 48 | n = 120 |
|---|---|---|
| binary, iid | 9/300 | 6/300 |
| binary, persistent | 11/289 | 9/300 |
| Poisson(2) counts | 12/300 | 17/300 |
| quantized AR(0.5) | 15/300 | 16/300 |

Every cell is within the 7% criterion. The largest is 5.7%. The v0.2.9 surrogate rule changed none of these sizes, and changed one power cell by a single rejection. Its purpose is invariance: across 3,360 unit and level changes, no p-value changes, against 401 discrete changes in v0.2.8.

### Remaining limitation
With independent **level shifts** (structural breaks), `pw_iaaft` rejects 0.056–0.088: 0.088 [0.072–0.107] at n = 120, 0.066 at n = 300 and 0.056 at n = 600. This is not gated. It rose in v0.2.8 from 0.056–0.070. A likely reason is that v0.2.7's unit-dependent order selection over-fitted high AR orders, which partly absorbed the shift. Every candidate tested is affected; the sieve and phase methods are much worse (0.22–0.51). Augur's growth-rate inputs reduce the exposure, but don't eliminate it. Treat a p-value near 0.05 on a short sample with a visible level shift as weak evidence. The round-7 reviewer's fresh run (300 pairs of 120 months, 499 draws) gave 9.7% [6.8–13.5], consistent with these figures. The Link Screen states the caveat (v0.2.9), and the stationary criterion is deliberately not widened to cover the case. A break-robust method would need its own decision record after the feature freeze.

## 2. Other inferential outputs (adversarial checks)
| Output | Null process | Measured rate | Nominal | Action |
|---|---|---|---|---|
| Granger F-test, lag 12 | iid / AR(0.5) / overlapping y/y | 0.050 / 0.070 / **0.170** | 0.05 | Labeled *descriptive* in the app, with the measured oversize stated |
| Granger, min p across displayed lags, raw | same | 0.16 / 0.18 / **0.42** | 0.05 | Holm column added; raw minimum must not be used |
| Granger, min p across the displayed lags, Holm (the app's table, `granger_display`) | same | 0.036 / 0.044 / **0.170** | 0.05 | Measured on exactly the displayed family (v0.2.5). Independent fresh runs gave 58/300 = **0.193** [0.153–0.242] (round 4) and 59/300 = **0.197** [0.156–0.245] (round 5) on overlapping y/y; the app's note says roughly 17–20%. Descriptive only; redesign options in [ADR 0013](../adr/0013-granger-redesign-proposal.md) (proposed, not implemented) |
| Diebold–Mariano (HLN), h = 12, equal accuracy | MA(11) errors, T = 120 / 240 / 400 | 0.076 / 0.069 / 0.067 | 0.05 | Holm-adjusted across models; measured size stated in the app; treat p ≈ 0.05 as weak |
| Local-projection 90% band, independent shock | y AR(0.9), n = 400, h = 0/6/12/24 | miss 0.110 / 0.104 / 0.116 / 0.124 | 0.10 | **Changed**: lag-augmented LP with robust errors. v0.2.0's HAC bands missed 0.13–0.19 |

## 3. Fair model comparison
Arena rankings use one head-to-head sample: identical origins, target definition and horizon ([ADR 0009](../adr/0009-common-sample-comparisons.md)), and every ranked model must have a finite RMSE, CRPS and log score at every ranked origin; origins where any model's predictive distribution is degenerate leave the ranking for all models and are reported. Tests assert identical origin sets, realized targets and finite scores for every ranked model. DM p-values are Holm-adjusted across ranked models.

## 4. What a passing Gate 3 does **not** mean
- Calibration is shown for the processes simulated. Real macro data can be messier: breaks, regime changes, heteroskedasticity.
- A significant lead is a **predictive association**, not a causal effect.
- Monte Carlo intervals measure simulation error, not uncertainty about the economy.
