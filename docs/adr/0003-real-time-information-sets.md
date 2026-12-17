# 0003 · Real-time information sets and leakage tests

**Status:** superseded in part by 0008 (v0.2.1)

**Context.** Backtests on revised, fully published data overstate what a forecaster could have known: values published weeks later, recession dates announced a year later, regime thresholds computed with future data.

**Decision.**
- Forecast origins are dated by month; origin *m* uses values published by the end of *m* (catalog publication lags).
- A training row is used only if its outcome was published by the origin.
- Regime labels, event buckets and combination weights use only past information.
- NBER recession labels are assumed known only after a 12-month lag.
- `tests/test_integrity.py::test_arena_forecasts_do_not_peek` corrupts every value unpublished at an origin and requires that no forecast at or before it changes.

Revision look-ahead is handled separately, by ALFRED first-release mode (opt-in, needs an API key).

**Consequences.** Every new model or feature must pass the no-peek test. Results look worse than naive full-sample backtests, which is the point.

**Update (v0.2.1):** the mechanism, fixed per-series lags, was insufficient. Release delays and missing observations broke it, and the no-peek test shared the code's lag table, so it could not detect them. Superseded by [ADR 0008](0008-temporal-data-model.md).
