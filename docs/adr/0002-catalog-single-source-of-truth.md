# 0002 · Catalog as single source of truth

**Status:** accepted

**Context.** FRED mixes millions and billions, levels and rates, weekly and quarterly. Hard-coded conversions scattered across analytics are the classic source of silent errors.

**Decision.** `catalog.py` declares, for every series: units text (as FRED reports it), frequency, monthly aggregation (`last` for stocks, `mean` for rates and flows), the scale factor to USD billions, publication lag, revisability and source (`fred` or `external`). Analytics never hard-code these. `augur validate-catalog` compares the units and frequency text with FRED's metadata.

**Consequences.** Adding a series is a one-line change plus synthetic data and tests. Catalog errors become checkable rather than latent.
