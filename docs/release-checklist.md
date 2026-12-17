# Public release checklist

The [experimental source preview](preview.md) is available for inspection and local use. The checklist below applies to a formal release, including any claims based on live data. Preserve the distinction when describing the software.

**Current disposition · Hold.** Application integration, independent review, live verification, licensing and publication approval remain open.

## Before any application commit

- [ ] Verify the delivered ZIP's digest against a separately supplied SHA-256. Preserve the original outside Git. Keep handoffs, private deliberations, transcripts and evidence bundles outside all repository directories.
- [ ] Inspect the unextracted archive with the trusted repository guard, using the private exclusion list. Review the entire file inventory including tests, release policies, generated reports and exemptions.
- [ ] Confirm that every data file, quote, image, screenshot, account name and attribution has permission for public distribution. Inspect rendered images as well as metadata. Use clearly labeled synthetic examples.
- [ ] Review scripts and workflow changes before executing them. Use a disposable environment without credentials for the offline checks.
- [ ] Compare the proposed import against the original at file level. Preserve application code, release tests and statistical evidence. Resolve discrepancies with the owner. Avoid committing any private intermediate form.

## Before declaring a candidate ready

- [ ] Reproduce the previous failures and controls. Record expected and observed output, seeds, sample sizes, commands, versions and any remaining uncertainty.
- [ ] Reconcile docs, environment template and existing workflow. Verify readme commands and all relative links. Keep the full changelog and decision records.
- [ ] Run the integrated gate runner in an isolated checkout and inspect its report. Require passing software, timing, statistical, privacy and release checks. Record the separate empirical verdict.
- [ ] Require authenticated, build-matched, suitably current Gate 4 evidence for empirical claims and public launch. Run separately without printing or submitting secrets. A successful offline exit code can still mean public launch is blocked.
- [ ] Obtain independent review of the corrected release and the exact artifact proposed for distribution. Keep tests of synthetic behavior separate from economic conclusions.

## Before a visibility change or release

- [ ] Fetch all branches and tags in a fresh full clone. Review index, file history, deleted material, branch names, commit identities, tag messages and remote refs. Run the [repository checks](repository.md) with the private list. Check ignored and untracked files separately.
- [ ] Inspect GitHub issues, pull requests, logs, assets, wikis, forks, collaborators and external integrations. Resolve exposure concerns privately before proceeding.
- [ ] From the exact clean commit, build twice outside the repository. Verify the archive and SHA-256 sidecar, compare both builds, check the full manifest and compare each payload against the index. The builder uses its allowlist independently of Git ignore rules.
- [ ] Review the archive contents against the approved list of redistributable files. Confirm public wording, data permissions, a verified private reporting route and the maintainer's license decision.
- [ ] Record source commit, package version, artifact digest, environment, gate results, independent review and remaining limitations. Any byte change requires renewed artifact checks.
- [ ] Obtain separate explicit maintainer approval for public visibility and the release. No automated publication is configured.
