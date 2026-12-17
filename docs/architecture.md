# Architecture

```
                       ┌──────────────────────────── src/augur ────────────────────────────┐
 FRED / ALFRED ──►  data/fred.py ─┐                                                         │
 data/external/*.csv ─────────────┼──► model.build() ──► Bundle ──┬─► app/ (Dash, 4 layers) │
 synthetic (demo/tests) ──────────┘        │                      ├─► report.py (static)   │
                                           │                      └─► cli.py               │
              catalog.py  (units · agg · scale · publication lag · revisable)              │
              transforms.py (pure)                                                         │
   Layer I/II  analytics/  liquidity · money · credit · recession · leadlag · events       │
   Layer III   arena/      information (what was known) · models · backtest · scoring      │
   Layer IV    causal/     localproj (+ identification labels)                             │
              views.py · views_arena.py  (pure figure builders; watermark in demo)         │
                       └───────────────────────────────────────────────────────────────────┘
```

**Data flow.** `DataStore.load` → cache (parquet + manifest) or FRED. In first-release mode, ALFRED vintages are used where cached. `model.build` computes the derived series and link screens once. The Arena and Response Lab compute on demand (cached per parameter set).

**Extending.**
- *New series:* catalog entry → synthetic generator → test.
- *New Arena model:* add a feature in `arena/models.build_features` (publication-lag aligned via `as_known`) and a `ModelSpec`. The no-peek test must still pass. Record the addition in the CHANGELOG, noting whether results had already been seen.
- *New data source* (BIS, Z.1, OFR): add a client under `data/`, register series with `source=<name>`, and keep downloads in `data/cache/`.
