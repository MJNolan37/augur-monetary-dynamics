# AGENTS.md: working on Augur

Augur is a Python (3.11+) research dashboard on public FRED data. Read `README.md` for the product and `docs/adr/` for decisions. This file is the short version for AI-assisted development.

## Commands
```bash
pip install -e ".[dev]"
pytest                       # must pass; no network or credentials needed
ruff check src tests && ruff format src tests
augur app --demo             # synthetic, watermarked
augur arena --demo           # scoreboard in the terminal
```

## Map
- `src/augur/catalog.py`: every series' units, aggregation, scale, publication lag and revisability. **Never hard-code these elsewhere.**
- `data/fred.py`: FRED/ALFRED client, parquet cache. `data/synthetic.py`: demo data and test oracle.
- `analytics/`: Layers I–II (measurement, association). `arena/`: Layer III (out-of-sample prediction). `causal/`: Layer IV (local projections).
- `model.py` computes everything once into a `Bundle`. `views*.py` are pure figure builders. `app/` is Dash.

## Rules that protect the research
0. **Run the gates, not just the tests.** `python scripts/validate.py`. Unit tests are Gate 1 of 6 (docs/validation/README.md).
1. **No look-ahead.** Keep the four dates distinct (observation, release, vintage, origin; ADR 0008). Compute on observation dates with `temporal.py` (never `.pct_change(` or positional `.shift(` on possibly-gappy data; a ratchet test enforces this), then make values origin-indexed with `ReleaseCalendar.known`. Pin new timing behaviour to *external* facts, not to the lag table.
2. **Label the claim.** Put features in the right layer. Response estimates must carry an identification label. Don't call a correlation, a forecast win or an impulse response "causal".
3. **Correct for search, and measure it.** If a statistic is the best of many tries (lags, models, thresholds), report a corrected p-value. Any new inferential method needs a Monte Carlo *negative* control (size) and positive control (power) in `validation/statistical/` (ADR 0010).
3b. **Compare fairly.** Rankings only on a common sample (ADR 0009).
4. **Synthetic stays synthetic.** Demo data is watermarked. Never write synthetic values to `data/`, and never present them as findings.
5. **Plant before you trust.** A new analytic needs a test where synthetic data plants a known effect and the method recovers it, and ideally a placebo it rejects.
6. **Secrets.** Read `FRED_API_KEY` only from env/.env. Redact it from errors (`_redact`). Never log or commit it.
7. **Naming and release.** Describe ideas by their economics, not by people. Private records never live in this tree. Distributables come only from `python scripts/build_dist.py` (allowlist + archive inspection, ADR 0011).

## Style
Ruff (line length 120, formatter owns wrapping). Pure functions in analytics; no I/O outside `data/`. Charts: one y-axis per chart, fixed color per entity, recession shading via `views.shade`.
