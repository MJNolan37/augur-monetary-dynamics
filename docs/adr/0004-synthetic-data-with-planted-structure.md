# 0004 · Synthetic data with planted structure

**Status:** accepted

**Context.** The analytics need ground truth to be validated, and CI can't depend on network access or credentials.

**Decision.** `augur.data.synthetic` generates the full catalog with known structure: an 18-month money→inflation lag, a velocity semi-elasticity, probit recessions, FRED-style unit mismatches, and a placebo credit series with no planted link. Tests require the analytics to recover the plant and reject the placebo. Demo mode uses the same generator.

Separation from empirical results:
- Every figure in demo mode is watermarked "SYNTHETIC DATA".
- Demo mode shows a banner, and the bundle's provenance string marks the data as synthetic.
- Synthetic data is generated in memory and never written to `data/`.

**Consequences.** Passing tests prove the *methods* recover a known truth. They say nothing about the economy.

**Update (v0.2.1):** recovering a plant is a *positive* control. Statistical validity also needs *negative* controls: independent series of matched persistence, which must be rejected at the nominal rate ([ADR 0010](0010-null-selection-by-monte-carlo.md)). The synthetic world now also mirrors real data gaps: October 2025 CPI and unemployment are missing.
