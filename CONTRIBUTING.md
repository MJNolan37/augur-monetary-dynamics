# Contributing to Augur

Augur is an experimental research preview. Small, reproducible bug reports and research questions are welcome. See the [current limitations](docs/preview.md) before reporting a known result.

## A useful change

Start with a question that has a checkable answer. Describe the expected result before testing, then record the observed result and how to reproduce it. Use synthetic fixtures where possible. Keep software behavior, statistical evidence and economic interpretation separate.

- Keep observation, publication, vintage and forecast dates distinct. Test missing rows as well as explicit missing values.
- Compare ranked forecasts on identical origins and outcomes. Report exclusions.
- For a new inferential method, measure false positives on unrelated inputs and power on a planted effect. Record search ranges, seeds and sample sizes.
- Record material AI assistance, human review and remaining uncertainty. Summarize the decision in your own words. Keep prompts and transcripts private.

## Before opening a pull request

Use a small branch and stage specific files. Inspect `git diff --cached` and run `python tools/repository_guard.py` on a full checkout. Run `python -m unittest discover -s tools -p "test_*.py"` for the repository checks. For the application, follow the README setup and run `python scripts/validate.py` in a disposable checkout. The gate runner writes reports. Inspect the changes before deciding what to include.

Follow the [release checklist](docs/release-checklist.md). Include reproducible, redacted evidence in your pull request. Route sensitive findings through [private reporting](SECURITY.md).
