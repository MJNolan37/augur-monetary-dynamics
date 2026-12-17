# Security and data handling

## Reporting

Do not post credentials, personal details, confidential datasets or vulnerability details in issues or pull requests. Use [private vulnerability reporting](https://github.com/MJNolan37/augur-monetary-dynamics/security/advisories/new). If that option is unavailable, use an existing private channel with the maintainer.

Describe the affected version, impact and minimal steps with synthetic data. Remove private paths, identifying comments, API parameters, screenshots of account pages and raw logs.

## Local use

The application is a local research dashboard. Keep the development server on loopback. Treat external CSVs and cached files as trusted local inputs only. Use a private `.env` or process environment. Never paste a key into a command, workflow, notebook, test fixture or report. Keep authenticated verification outside hosted CI.

## Release archives

The release verifier checks the allowlist, checksums, duplicate entries and disallowed content. For a maintainer build, point AUGUR_PRIVATE_TERMS to a local exclusion list outside the repository. Without it the private-term scan reports NOT RUN. On Windows, ZIP name normalization can hide a backslash from the path check. See the [preview notes](docs/preview.md). Use a clean Git checkout for this preview.

## If something sensitive is committed

Stop sharing and notify the maintainer privately. Revoke or rotate any exposed credential promptly. Record the affected commits, refs, artifacts and recipients privately. Review forks, cached views, workflow logs and releases as applicable. Removing a file or changing ignore rules leaves earlier commits intact. Coordinate history cleanup with repository owners before any rewrite. Repeat the full audit on a fresh clone before publication.

See [GitHub's guidance on leaked secrets](https://docs.github.com/en/code-security/secret-scanning/working-with-secret-scanning-and-push-protection/remediating-a-leaked-secret) and the [release checklist](docs/release-checklist.md).
