# 0009 · Rankings only on a common sample

**Status:** accepted (v0.2.1)

## Context
v0.2.0 scored each model against the naive benchmark on that model's own available origins, then sorted all models together. Models starting in 1985 and in 1992 were ranked as if comparable. The reviewer flagged this; reproduction confirmed it. The "Policy stance & curve" and ensemble rows covered a different period from the rest.

## Decision
- A **ranking** uses one head-to-head sample: the identical set of forecast origins, the identical target definition (ADR 0008) and the identical horizon for every ranked model. Tests assert identical origin sets and identical realized targets.
- The evaluation window is either `auto` (starting when every available model can forecast) or user-chosen. Models covering less than 95% of the window are **excluded from the ranking** and listed with the reason.
- Each model's maximum-history performance is reported in a separate, explicitly non-ranking table.
- Regime tables, rolling ratios, combination weights and the ensemble are all computed on the head-to-head sample.
- DM p-values are reported raw and **Holm-adjusted** across the ranked models.

## Consequences
The default window is shorter than a model's own history. Adding a short-history model shrinks the common sample, and the app shows that trade-off explicitly rather than hiding it.

## Amendment (v0.2.2): three dates per forecast row
Each forecast row carries its **origin**, its target's **observation month** and its **resolution** (publication) month.
- Outcomes are plotted at the observation month.
- Rolling accuracy and predictive weights change only in months when outcomes are published. Outcomes that resolve in the same month enter together, and nothing is scored at origin + h.
- v0.2.1 dated scores at origin + h, which let delayed outcomes (e.g. October 2025 PCE, published January 2026) count two months early.

## Amendment (v0.2.5): one sample for every score
- **Rule.** A ranked origin needs a scoreable forecast from every ranked model: a finite mean and a finite, positive predictive sd.
- **The defect.** A degenerate (zero-variance) forecast has undefined CRPS and log score. v0.2.4 kept those origins and averaged probability scores over fewer dates for that model alone, while displaying the full count. In the reviewer's plateau case that moved the benchmark from 9th to 5th.
- **What happens now.**
  - Such origins leave the ranking for every model, and the Arena notes how many were dropped and which model caused it.
  - RMSE, CRPS, log score, coverage and DM all use the same displayed n.
  - A non-finite score on the common sample raises an error instead of being skipped.
