# Data provenance

Generated from `src/augur/catalog.py` by `python scripts/gen_catalog_doc.py`. Do not edit by hand.

Publication lag = months between an observation's period-start date and when Augur treats it as
public (conservative). Monthly averages of daily rates are published the next month (lag 1). Daily
and weekly series show lag 0 here; the release calendar times them by date instead (daily: next
business day; weekly: within a week), so a month's last observations are public only the next month. *Revised* = materially revised after first release; eligible for ALFRED
first-release mode. Units are as FRED reports them; `augur validate-catalog` checks them against
FRED's metadata (API key required). **Unverified until that command has been run.**

| ID | Series | Category | Source | Units | Freq | Monthly agg. | Pub. lag (m) | Revised | Notes |
|---|---|---|---|---|---|---|---|---|---|
| `WALCL` | Fed total assets | plumbing | FRED | Millions of U.S. Dollars | W | last | 0 | no | Wednesday level. Balance-sheet size; QE/QT. |
| `WTREGEN` | Treasury General Account (TGA) | plumbing | FRED | Millions of U.S. Dollars | W | last | 0 | no | Treasury's cash at the Fed. Rising TGA drains reserves. |
| `RRPONTSYD` | Overnight reverse repo (ON RRP) | plumbing | FRED | Billions of U.S. Dollars | D | mean | 0 | no | Daily. Cash parked at the Fed by money funds; drains reserves. |
| `WRESBAL` | Reserve balances with Fed | plumbing | FRED | Millions of U.S. Dollars | W | mean | 0 | no | Week average. |
| `M2SL` | M2 money stock | money | FRED | Billions of Dollars | M | last | 1 | yes | Seasonally adjusted. |
| `M1SL` | M1 money stock | money | FRED | Billions of Dollars | M | last | 1 | yes | STRUCTURAL BREAK May 2020: savings deposits reclassified into M1. Growth rates across the break are meaningless. |
| `M2V` | Velocity of M2 (FRED) | money | FRED | Ratio | Q | last | 4 | no | Quarterly; FRED computes GDP / M2. Augur recomputes and checks. |
| `DIVM4` | Divisia M4 (CFS) | money | user file (data/external) | Billions of Dollars | M | last | 1 | no | Center for Financial Stability's Divisia M4, a broad, user-cost-weighted aggregate. Not on FRED: download from centerforfinancialstability.org and save as data/external/DIVM4.csv (columns: date,value). |
| `BOGMBASE` | Monetary base | money | FRED | Millions of Dollars | M | last | 1 | no |  |
| `TOTLL` | Loans & leases, all commercial banks | credit | FRED | Billions of U.S. Dollars | W | last | 1 | yes | H.8 weekly, SA. |
| `BUSLOANS` | C&I loans, all commercial banks | credit | FRED | Billions of U.S. Dollars | M | last | 1 | yes |  |
| `REALLN` | Real estate loans, all commercial banks | credit | FRED | Billions of U.S. Dollars | M | last | 1 | yes | Asset-directed credit in the quantity-theory-of-credit split. |
| `CONSUMER` | Consumer loans, all commercial banks | credit | FRED | Billions of U.S. Dollars | M | last | 1 | yes | With C&I loans: credit directed at GDP transactions. |
| `DRTSCILM` | Net % banks tightening C&I standards | credit | FRED | Percent | Q | last | 1 | no | Senior Loan Officer Opinion Survey (SLOOS). Positive = tightening. |
| `GDP` | Nominal GDP | activity | FRED | Billions of Dollars | Q | last | 3 | yes | SAAR. |
| `GDPC1` | Real GDP | activity | FRED | Billions of Chained 2017 Dollars | Q | last | 3 | yes |  |
| `GDPDEF` | GDP implicit price deflator | prices | FRED | Index 2017=100 | Q | last | 3 | yes | The price measure consistent with nominal GDP in MV = PY. |
| `PCEPI` | PCE price index | prices | FRED | Index 2017=100 | M | last | 1 | yes | The Fed's 2% target is defined on PCE inflation. |
| `CPIAUCSL` | CPI, all items | prices | FRED | Index 1982-1984=100 | M | last | 1 | yes |  |
| `PCEPILFE` | Core PCE price index | prices | FRED | Index 2017=100 | M | last | 1 | yes |  |
| `UNRATE` | Unemployment rate | activity | FRED | Percent | M | last | 1 | yes |  |
| `INDPRO` | Industrial production | activity | FRED | Index 2017=100 | M | last | 1 | yes |  |
| `GFDEGDQ188S` | Federal debt as % of GDP | fiscal | FRED | Percent of GDP | Q | last | 6 | no | Total public debt as % of GDP. Fiscal state variable for the fiscal-theory competitor. Verify the definition with `augur validate-catalog`. |
| `FEDFUNDS` | Effective fed funds rate | rates | FRED | Percent | M | mean | 1 | no |  |
| `TB3MS` | 3-month T-bill (secondary market) | rates | FRED | Percent | M | mean | 1 | no | Used as the opportunity cost of holding money. |
| `GS10` | 10-year Treasury (constant maturity) | rates | FRED | Percent | M | mean | 1 | no |  |
| `GS2` | 2-year Treasury (constant maturity) | rates | FRED | Percent | M | mean | 1 | no |  |
| `T10Y3M` | 10y minus 3m Treasury spread | rates | FRED | Percent | D | mean | 0 | no | Estrella–Mishkin recession predictor. |
| `BAA10Y` | Baa corporate minus 10y Treasury | rates | FRED | Percent | D | mean | 0 | no | Credit risk premium. |
| `NFCI` | Chicago Fed National Financial Conditions | rates | FRED | Index | W | mean | 0 | no | Positive = tighter than average. |
| `USREC` | NBER recession indicator | reference | FRED | +1 or 0 | M | last | 12 | no | Assigned with long lags; the most recent months may still be revised. |
| `SP500` | S&P 500 index | markets | FRED | Index | D | last | 0 | no | FRED only carries about 10 years for licensing reasons. |
