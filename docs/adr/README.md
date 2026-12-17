# Architecture Decision Records

Short records of decisions that shape the codebase. Add one when a choice would surprise a future contributor.
Format: context → decision → consequences. Status: accepted | superseded | proposed (documented, not implemented).

| # | Decision |
|---|---|
| [0001](0001-epistemic-layers.md) | Organize by epistemic layer, not by data topic |
| [0002](0002-catalog-single-source-of-truth.md) | One catalog owns units, frequency, aggregation, publication lags |
| [0003](0003-real-time-information-sets.md) | Forecasts use real-time information sets (mechanism superseded by 0008) |
| [0004](0004-synthetic-data-with-planted-structure.md) | Synthetic data with planted structure is the test oracle, and always labeled |
| [0005](0005-dash-plotly.md) | Dash + Plotly for the UI; figures are pure functions shared with the static report |
| [0006](0006-identification-labels.md) | Every response estimate carries an identification label |
| [0007](0007-public-naming.md) | Neutral public naming; private records kept out of the public tree |
| [0008](0008-temporal-data-model.md) | Four dates, a release calendar, calendar-exact arithmetic |
| [0009](0009-common-sample-comparisons.md) | Rankings only on a common sample |
| [0010](0010-null-selection-by-monte-carlo.md) | Choose inferential methods by measured size and power |
| [0011](0011-release-allowlist.md) | Distributables built from an allowlist and inspected as artifacts |
| [0012](0012-validation-gates.md) | Six validation gates; unit tests are one of them |
| [0013](0013-granger-redesign-proposal.md) | *Proposed:* options and pre-registered criteria for re-founding Granger tests on overlapping rates |
