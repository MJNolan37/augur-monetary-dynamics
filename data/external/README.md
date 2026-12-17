# User-supplied series

Each file is a CSV with two columns: a date and a value. Header names don't matter; order does.

```
date,value
2024-01-01,25103.2
```

| File | What | Where to get it | Used by |
|---|---|---|---|
| `DIVM4.csv` | Divisia M4 level (monthly) | Center for Financial Stability, Advances in Monetary and Financial Measurement (AMFM) data | Benchmark chart, Arena "Divisia M4" model |
| `SHOCK_<NAME>.csv` | An externally identified shock series (e.g. high-frequency monetary-policy surprises) | Published research datasets | Response Lab, identification = EXTERNAL |

Check each provider's terms before downloading, and don't commit these files: they are
git-ignored by default, because redistribution rights vary.
