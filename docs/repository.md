# Repository guide

Augur studies how monetary variables move together and how useful they are for prediction. Each research claim should be traceable to the data available on a given date, the transformation, the comparison and the evidence that could disprove it.

## Structure after integration

| Location | Role | Status in the preparation branch |
| --- | --- | --- |
| `README.md`, `CONTRIBUTING.md`, `SECURITY.md`, `CHANGELOG.md` | Project, review and reporting guidance | Drafted |
| `.github/ISSUE_TEMPLATE/`, `.github/PULL_REQUEST_TEMPLATE.md` | Reproduction steps and review evidence | Prepared |
| `.github/ci.yml.in` | Proposed replacement for the existing CI file, inactive until adopted | Prepared |
| `tools/` | Offline repository guard and synthetic regression checks | Prepared |
| `docs/` | Repository guidance plus application architecture, decisions and validation | Repository guides only |
| `pyproject.toml`, `constraints.txt` | Setuptools project, CLI entry point, package dependencies and reference versions | From reviewed candidate |
| `src/augur/` | Catalog, ingestion, release calendars, transformations and dashboard | From reviewed candidate |
| `analytics/`, `arena/`, `causal/`, `app/` under `src/augur/` | Measurement, prediction, response estimates and interface | From reviewed candidate |
| `validation/`, `tests/` | Statistical experiments, reviewed results and pytest suite | From reviewed candidate |
| `scripts/`, `release/` | Gate runner, archive builder, verifier, allowlist and policy | From reviewed candidate |
| `data/` | Data documentation and cache marker only | Local inputs stay outside version control |

## Review a change

Before staging, inspect `git status --short --ignored` and the candidate file list. Use explicit paths. From a full clone at the repository root run these checks with Python 3.11+ and the standalone Gitleaks CLI.

```sh
git diff --cached --check
python tools/repository_guard.py
python -m unittest discover -s tools -p "test_*.py"
gitleaks git . --log-opts="--all --full-history" --redact=100 --ignore-gitleaks-allow --no-banner
gitleaks dir . --redact=100 --ignore-gitleaks-allow --no-banner
```

The guard inspects the index, committed file versions on local refs, commit metadata and tag messages. Use a fresh, full clone and fetch all branches and tags before a publication decision. The guard rejects shallow history. Gitleaks adds secret detection in patches and files. Check GitHub's pull requests, logs, release assets and access separately. Neither tool can determine whether a chart is licensed or whether an account should be identified. Inspect images, descriptions and metadata manually.

Keep an approved, private UTF-8 exclusion list outside the checkout. Include employer and client names, internal aliases, project codenames, account identifiers and private domains as literal strings, one per line. Use the same list with `--terms` for Git and ZIP checks. The guard reports the problem category without printing the matched value. Generic CI has no copy of that list.

## Proposed CI

The template consolidates existing automation into one workflow. At integration, reconcile it with the candidate's `.github/workflows/ci.yml`. Keep exactly one active workflow. Remove the template from the integrated tree once adopted. Activation also requires a maintainer to set the repository variable `AUGUR_CI_ENABLED` to `true` after reviewing runner availability and billing.

1. Check full fetched history and the index, run repository tests, then scan history and the workspace with a checksum-verified Gitleaks CLI.
2. Use the existing Python 3.11, 3.12 and 3.13 matrix. The first two exercise declared dependency ranges with pytest. The reference 3.13 job uses the candidate's constraints. Review the pins for the actual release.
3. Build and inspect the distributable from clean checkout bytes. Check the sidecar, require a complete manifest and compare payloads with the index. Run synthetic forecasts, report generation and the statistical smoke grid in temporary output paths.
4. Run `scripts/validate.py` once in the reference environment. It already invokes pytest, Ruff lint and format checks, timing tests, statistical provenance checks and reproducible-build tests. CI does not run live verification. Inspect the gate verdict separately.

The workflow uses read-only repository permissions, pinned actions, no persistent checkout credentials and no release or deployment steps. Review the [GitHub Actions security guidance](https://docs.github.com/en/actions/reference/security/secure-use) and [Gitleaks CLI](https://github.com/gitleaks/gitleaks) when updating versions.

## Research records

Keep one decision record per material methodological change. State the question, source and units, information set, alternatives considered, outcome, limitations and the reviewer's decision. Document AI assistance by task and describe how a human checked the result. Retain private working notes separately. Cite reproducible checks in the public record.
