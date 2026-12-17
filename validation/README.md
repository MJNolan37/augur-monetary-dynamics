# validation/

Reproducible evidence for [the validation gates](../docs/validation/README.md).

| Path | What |
|---|---|
| `statistical/mc_lag_screen.py` | Size and power of the lag-searched peak test: 7 processes × 3 sample sizes × 7 null methods |
| `statistical/mc_inference_checks.py` | Granger, Diebold–Mariano and local-projection band checks under known nulls |
| `statistical/render_report.py` | Renders `results/mc_summary.md` from the CSVs |
| `results/` | Generated: Monte Carlo CSV/JSON, `mc_summary.md`, `gate-report.{md,json}`, `live_integration.json` |

Runtime: the full lag-screen grid takes ~40 min on 2 cores (`--quick` takes seconds). Seeds are fixed.

## Application-path Monte Carlo (v0.2.2)
`python3 validation/statistical/mc_application_path.py` runs size and power through the app's own entry point, `leadlag.peak_significance`, with dated Series. It covers complete calendars, calendars with one dropped month, and alternate-month data, which must return "unavailable". Results go to `validation/results/mc_application_path.csv`. Gate 3 checks them.
