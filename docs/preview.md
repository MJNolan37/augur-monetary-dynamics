# Experimental research preview · v0.2.10

On December 17, 2026, Matthew Nolan approved publication of the v0.2.10 source under the [MIT license](../LICENSE) for local experiments and replication. The [original gate report](../validation/results/gate-report.md) still blocks a formal release and empirical claims. **Gate 4 was not run.** Authenticated FRED and ALFRED integration remains unverified.

The [public preview](https://github.com/MJNolan37/augur-monetary-dynamics/commit/57bf3989473f3e1223b9aabef05b2349ded408bf) preserved the reviewed application code, tests and statistical results. The [changelog](../CHANGELOG.md) records the development work that preceded the public Git history.

## Test results by platform

| Environment | Scope | Result |
| --- | --- | --- |
| Windows · Python 3.12.14 | December 16 review of the submitted v0.2.10 build | 536 passed, 1 failed on ZIP path handling |
| Linux · Python 3.12 | Post-publication check of a fresh clone at [57bf398](https://github.com/MJNolan37/augur-monetary-dynamics/commit/57bf3989473f3e1223b9aabef05b2349ded408bf) | 537 passed, dashboard opened and offline HTML report generated |

On Windows, `test_ambiguous_or_unsafe_names_rejected[backslash]` failed because a raw backslash can reach the ZIP verifier as a forward slash. The submitted archive contained no such names. The Linux result leaves the Windows issue open. For this preview, use a fresh Git checkout.

These runs were local. The [launch workflow](https://github.com/MJNolan37/augur-monetary-dynamics/actions/runs/50047027679) skipped its jobs because [hosted CI](../.github/workflows/ci.yml) requires opt-in. The [evidence guide](../validation/README.md) explains the warning fragments in the original report.

## Windows comparison checks

The December 16 review used Python 3.12.14. The full test run used pandas 3.1.2 and NumPy 2.5.5. A fresh installation used the [reference constraints](../constraints.txt), including pandas 3.0.5 and NumPy 2.5.3.

| Check | Expected behavior | Observation |
| --- | --- | --- |
| Demo and export | The same comparison appears in the UI, terminal and standalone report | Nine models shared 394 forecast months in the 12-month CPI demo. Chrome opened all four work areas. |
| Release timing | Late GDP observations should enter at the appropriate month-end | All 20 monthly selections matched. This check establishes month-end availability only. Changing Q3 and Q4 2025 real GDP first affected forecasts in December 2025 and February 2026 respectively. |
| Missing CPI | Year-over-year growth should use the correct calendar month | Removing October 2025 or marking it missing left the same gap and next-year gap. With no CPI history the dashboard explained why ranking was unavailable. |
| Scoring | Each ranking should use the same forecast origins, outcomes and resolution dates | All 16 comparisons matched across 143 ranked model rows. A flat-price fixture removed 26 months from every competitor. |
| Lag search | Changing units should preserve the result | Multiplying one series by 100 changed zero of 300 p-values in the binary control. Both fixed boundary examples produced p = 0.050. |

The [tests](../tests/) contain synthetic and calendar regression cases. To run the supplied suite from the repository root, use an activated Python 3.12 environment.

```sh
python -m pip install -e ".[dev]" -c constraints.txt
python -m pytest
```

## Limits on interpretation

- **Live integration remains unverified.** Gate 4 was not run with authenticated FRED or ALFRED. The retained keyless evidence is from an earlier version. The review's public CSV requests timed out. First-release coverage, vintage history, same-vintage growth and series metadata need a current authenticated run.
- **A lag peak can be spurious.** In two sets of 300 unrelated year-over-year series, the main screen rejected 7.00% and 5.33% at a nominal 5% level. With independent level shifts the rate was 9.67%. Interpret breaks carefully. Treat Granger tables as descriptive.
- **Forecasts depend on the information set.** Compare the same dates within a target and horizon. A retrospective ranking using revised data cannot establish real-time forecasting performance.
- **Response bands are approximate.** The reported simulations for nominal 90% state bands showed about 82–92% coverage. The Windows checks covered sample support and coefficients. Band recalibration remains open.

## A first research question

Does the M2 model reduce 12-month CPI forecast error relative to persistence? Before inspecting economic results, record the target, horizon, common sample rule, data vintage and benchmark. Use relative RMSE as the primary measure. Compare against inflation momentum as a second benchmark. The models use different inputs, so isolating M2’s contribution would require a matched comparison holding the other predictors fixed. Record exclusions, retrieval time and code revision. Treat other horizons as follow-up analysis.

## Research responsibility

Matthew Nolan directs the research, decides which methods to use and approves publication. AI tools assisted with implementation and review. Codex ran the Windows checks and Claude reported the Linux replication. The [research playbook](https://github.com/MJNolan37/ai-research-playbook) describes how these decisions are made.

See [the validation design](validation/README.md), [repository guide](repository.md) and [release checklist](release-checklist.md) for details.
