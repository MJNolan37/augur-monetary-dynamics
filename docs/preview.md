# Experimental research preview · v0.2.10

Published December 17, 2026 for code review, replication and local exploration. This preview preserves the reviewed application code, tests and statistical results. Packaging, repository tooling, screenshots and documentation were prepared for GitHub. The original [gate report](../validation/results/gate-report.md) records the supplied build. Its formal release criteria remain in place.

## Evidence from the independent Windows review

The December 16 review used Python 3.12.14. The full test run used pandas 3.1.2 and NumPy 2.5.5. A fresh installation used the [reference constraints](../constraints.txt), including pandas 3.0.5 and NumPy 2.5.3.

| Check | Expected behavior | Observation |
| --- | --- | --- |
| Demo and export | The same comparison appears in the UI, terminal and standalone report | Nine models shared 394 forecast months in the 12-month CPI demo. Chrome opened all four work areas. |
| Release timing | Late GDP observations should enter at the appropriate month-end | 20 of 20 selections matched. Changing Q3 and Q4 2025 real GDP first affected forecasts in December 2025 and February 2026 respectively. |
| Missing CPI | Year-over-year growth should use the correct calendar month | Removing October 2025 or marking it missing left the same gap and next-year gap. With no CPI history the dashboard explained why ranking was unavailable. |
| Scoring | Each ranking should use the same forecast origins, outcomes and resolution dates | All 16 comparisons matched across 143 ranked model rows. A flat-price fixture removed 26 months from every competitor. |
| Lag search | Changing units should preserve the result | Multiplying one series by 100 changed zero of 300 p-values in the binary control. Both fixed boundary examples produced p = 0.050. |

The [tests](../tests/) contain synthetic and calendar regression cases. To run the supplied suite from the repository root, use an activated Python 3.12 environment.

```sh
python -m pip install -e ".[dev]" -c constraints.txt
python -m pytest
```

**Known Windows result** · 536 tests passed and one failed in the independent review. The failing `test_ambiguous_or_unsafe_names_rejected[backslash]` case concerns ZIP path normalization. A raw backslash can appear to the verifier as a forward slash. The submitted archive contained zero such names. Use a fresh Git checkout for this preview. The complete Windows suite has not been certified green.

## Limits on interpretation

- **Live integration remains unverified.** Gate 4 was not run with authenticated FRED or ALFRED. The retained keyless evidence is from an earlier version. The review's public CSV requests timed out. First-release coverage, vintage history, same-vintage growth and series metadata need a current authenticated run.
- **A lag peak can be spurious.** In two sets of 300 unrelated year-over-year series, the main screen rejected 7.00% and 5.33% at a nominal 5% level. With independent level shifts the rate was 9.67%. Interpret breaks carefully. Treat Granger tables as descriptive.
- **Forecasts depend on the information set.** Compare the same dates within a target and horizon. A retrospective ranking using revised data cannot establish real-time forecasting performance.
- **Response bands are approximate.** The reported simulations for nominal 90% state bands showed about 82–92% coverage. The independent review checked support and coefficients. It did not recalibrate those bands.

## A first research question

Does adding M2 growth reduce 12-month CPI forecast error relative to persistence? Before looking at the economic results, record the target, horizon, sample rule, data vintage and benchmark. Use relative RMSE as the primary measure. Check the same model against inflation momentum to see how much of the gain might come from lagged inflation. Record exclusions, data retrieval time and the code revision. Treat comparisons across other horizons as follow-up analysis.

See [the validation design](validation/README.md), [repository guide](repository.md) and [release checklist](release-checklist.md) for details.
