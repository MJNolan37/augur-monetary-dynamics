# Augur · Monetary Dynamics

**Does money growth help forecast inflation better than assuming inflation will persist?**

Augur is a local Python dashboard for studying money, bank credit, prices and real output. Compare competing forecasts on the same months, inspect what information was available at each forecast date, and see where an apparent relationship breaks down.

> **Experimental research preview · v0.2.10**
>
> The demo runs offline with synthetic data. Authenticated FRED and ALFRED integration remains **unverified**. The sample rankings illustrate the method and do not establish economic forecasting performance. [Review the evidence and limitations](docs/preview.md).

![Synthetic inflation comparison in Augur. Nine models share the same 394 forecast months.](docs/img/arena_demo.png)

## Run the demo

Use Python 3.12 for the tested setup. Clone the repository and create a virtual environment.

```sh
git clone https://github.com/MJNolan37/augur-monetary-dynamics.git
cd augur-monetary-dynamics
python -m venv .venv
```

Activate it with `source .venv/bin/activate` on macOS or Linux, or `.\.venv\Scripts\Activate.ps1` in Windows PowerShell. Then run the following commands.

```sh
python -m pip install -e . -c constraints.txt
augur app --demo
```

Open [127.0.0.1:8050](http://127.0.0.1:8050) when the server is ready. The first launch computes the dashboard. The demo requires no account or API key. Press Ctrl+C to stop the server.

## Try the first comparison

Open **Arena → Inflation Arena**. Leave the target at CPI inflation, the horizon at 12 months and the start at automatic. Find **Simple-sum money (M2)** and **Naive (inflation persists)**.

1. Check the sample size. In the reference demo all nine models share 394 forecast origins.
2. Read **RMSE vs naive**. A ratio below 1 means the model made smaller errors on that sample. The synthetic generator deliberately plants relationships.
3. Change the horizon to 24 months. The shared sample changes to 370 observations, so compare rows within each table. Use the release coverage panel to inspect timing assumptions.

For the same 12-month comparison in a terminal, or a standalone HTML report, run either command in the activated environment.

```sh
augur arena --demo --target "CPI inflation" --h 12
augur report --demo --inline-js --out demo.html
```

## Explore the dashboard

| View | Research question | What to inspect |
| --- | --- | --- |
| Observatory | How did liquidity, money and credit move? | Balance sheets, lending, velocity and accounting identities |
| Exploration | Does one series tend to lead another? | Lag searches, rolling correlations and independent episodes |
| Arena | Which forecasts improve on persistence? | Common dates, forecast errors, interval coverage and rankings |
| Response Lab | What follows a shock under a stated assumption? | Local projections, sample support and identification |

<details>
<summary>See a synthetic state-dependent response</summary>

![Response Lab using synthetic monthly inflation and money growth, split by yield curve inversion](docs/img/response_demo.png)

Check the number of observations in each state. A response can disappear at longer horizons when too few complete observations remain. Interpreting a response as causal requires a credible identification assumption.
</details>

## Working with economic data

`augur refresh` requests current observations from [FRED](https://fred.stlouisfed.org/). Run `augur app` to inspect the local data. The default backtest can include revised values and assumed release dates. For [ALFRED](https://alfred.stlouisfed.org/) vintages, configure `FRED_API_KEY` privately using [.env.example](.env.example), then run `augur refresh --vintages` and `augur arena --vintage first`. Verify the coverage table for each input before interpreting results.

Keep fetched data, optional Divisia files, shock series and credentials local. See the [series catalog](docs/data-provenance.md), [data guide](data/README.md) and [attribution notes](LICENSING.md).

## Research and development

Matthew Nolan directs the research and reviews the evidence. AI tools assist with implementation, documentation and independent tests. The [preview review](docs/preview.md) records what was checked, including the outstanding Windows ZIP test. This project is for research and education.

- [Methodology](docs/methodology.md) · [Architecture](docs/architecture.md) · [Design decisions](docs/adr/README.md)
- [Validation process](docs/validation/README.md) · [Statistical checks](docs/validation/statistical-validity.md) · [Changelog](CHANGELOG.md)
- [Contribute](CONTRIBUTING.md) · [Security](SECURITY.md) · [MIT License](LICENSE)
