# validation/

Reproducible evidence for [the validation gates](../docs/validation/README.md).

## Reading the v0.2.10 records

The [December 16 gate report](results/gate-report.md) describes the submitted build. Its **BLOCKED** verdict still applies to a formal release and empirical claims. On December 17, 2026, the maintainer approved an [experimental source preview](../docs/preview.md) for local use.

- Gates 1 and 2 captured fragments of test warnings in the evidence column. See the [platform results](../docs/preview.md#test-results-by-platform) for counts and the outstanding Windows failure.
- Gate 4 is **NOT RUN**. The retained [keyless record](results/live_integration.json) is from v0.2.8 and contains no authenticated API calls. Live FRED and ALFRED integration remains unverified.

## Files and scripts

| Path | What |
|---|---|
| `statistical/mc_lag_screen.py` | Size and power of the lag-searched peak test: 7 processes × 3 sample sizes × 7 null methods |
| `statistical/mc_inference_checks.py` | Granger, Diebold–Mariano and local-projection band checks under known nulls |
| `statistical/render_report.py` | Renders `results/mc_summary.md` from the CSVs |
| `results/` | Generated: Monte Carlo CSV/JSON, `mc_summary.md`, `gate-report.{md,json}`, `live_integration.json` |

Runtime: the full lag-screen grid takes ~40 min on 2 cores (`--quick` takes seconds). Seeds are fixed.

## Application-path Monte Carlo (v0.2.2)
`python3 validation/statistical/mc_application_path.py` runs size and power through the app's own entry point, `leadlag.peak_significance`, with dated Series. It covers complete calendars, calendars with one dropped month, and alternate-month data, which must return "unavailable". Results go to `validation/results/mc_application_path.csv`. Gate 3 checks them.
