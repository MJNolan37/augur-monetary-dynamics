# Augur · Monetary Dynamics

**How much does money growth tell us about future inflation once we account for what was known at the time?**

Augur is an experimental Python dashboard for studying money, bank lending, prices and real output. Matthew Nolan directs the research and reviews the evidence. AI tools assist with implementation, documentation and independent testing.

> **Repository status · Preparation only**
>
> This branch contains repository infrastructure. The application is pending integration and independent review. The commands below describe the application's existing interface and will become runnable here after integration. Augur is a research project. It provides no investment advice.

## Questions worth testing

- When bank lending expands, does it matter whether credit goes to businesses, consumers or real estate?
- Do money and credit measures improve on a simple forecast that inflation persists?
- Does the answer change across economic regimes, publication delays or data revisions?

## From data to evidence

The Python package records units, frequency, publication assumptions and revision status in a series catalog. FRED observations and optional ALFRED vintages flow through a local cache and calendar-aware transformations. Dash and Plotly present four views of the resulting data.

| Implemented in the reference application | What to look for |
| --- | --- |
| Observatory | Compare balance sheets, liquidity, bank credit, monetary aggregates and velocity. |
| Exploration | Examine candidate leads, rolling correlations and event outcomes. Check the tested lag range before interpreting a peak. |
| Arena | Compare 6-, 12- and 24-month inflation forecasts with persistence on common forecast dates. Inspect accuracy, interval coverage and model rankings. |
| Response Lab | Explore local projections under stated shock and identification assumptions. |

The [FRED catalog](https://fred.stlouisfed.org/) provides economic time series. [ALFRED](https://alfred.stlouisfed.org/) provides historical vintages where available. Optional Divisia and external shock inputs are supplied locally by the researcher. Respect provider terms and check redistribution rights before sharing charts or data.

## First run after integration

Use Python 3.11 or later. From the repository root, make an isolated environment and activate it with the command for your shell.

```sh
python -m venv .venv
# macOS or Linux
source .venv/bin/activate
# Windows PowerShell
# .\.venv\Scripts\Activate.ps1

python -m pip install -e ".[dev]"
augur app --demo
```

Open [the local dashboard](http://127.0.0.1:8050). Demo observations are synthetic and deliberately include known relationships. In another activated terminal, run `augur arena --demo --h 12` for a terminal comparison or `python -m pytest` for the offline suite.

For current data, run `augur refresh` and then `augur app`. Keep downloaded data local. An optional `FRED_API_KEY` enables authenticated requests. Use a local environment variable or a private copy of `.env.example`. Run `augur refresh --vintages` before `augur arena --vintage first`. Some inputs may still have estimated release dates or revised values. Review coverage for each input.

## What has been checked

| Scope | Evidence and limits |
| --- | --- |
| Independently checked on v0.2.6 | All 220 shipped tests passed in an offline review. Checks also covered delayed GDP releases, missing CPI, false positives in the main lag search and identical scoring dates across 16 forecast scenarios. |
| Open findings | A flat input can produce a misleading descriptive peak. Lack of overlap in the selected direction can be labeled as a constant series. Both require independent retesting. |
| Statistical limitations | In one simulation, the adjusted Granger test flagged 85 of 500 unrelated pairs of overlapping annual changes at a nominal 5% threshold. Treat that table as descriptive. Forecast accuracy alone cannot establish causation. |
| Unverified | Authenticated FRED and ALFRED integration, historical vintage coverage and empirical forecasting performance. Revised values can change retrospective results. |
| Planned | Integrate the corrected candidate, rerun independent checks, record exact artifact hashes and review publication readiness. |

**Pending verification** · Candidate version, reviewed commit, archive SHA-256, independent report and authenticated evidence will be recorded after review. No release is approved.

## How decisions are made

The researcher specifies questions and acceptance criteria. AI-assisted development proposes implementations. A separate review attempts to reproduce failures with controlled inputs, compares expected and observed results, and challenges the assumptions behind the tests. The researcher decides which conclusions and releases are supported.

See the [repository guide](docs/repository.md), [release checklist](docs/release-checklist.md), [contribution guide](CONTRIBUTING.md) and [security policy](SECURITY.md). A software license is pending the maintainer's decision.
