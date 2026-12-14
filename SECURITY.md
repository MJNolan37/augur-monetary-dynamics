# Security and data handling

## Reporting

Do not post credentials, personal details, confidential datasets or vulnerability details in issues or pull requests. Use **Security → Report a vulnerability** if the repository offers it. Otherwise contact the maintainer through an existing private channel. A verified reporting route is required before public launch.

Describe the affected version, impact and minimal steps with synthetic data. Remove private paths, identifying comments, API parameters, screenshots of account pages and raw logs.

## Local use

The application is a local research dashboard. Keep the development server on loopback. Treat external CSVs and cached files as trusted local inputs only. Use a private `.env` or process environment. Never paste a key into a command, workflow, notebook, test fixture or report. Keep authenticated verification outside hosted CI.

## If something sensitive is committed

Stop sharing and notify the maintainer privately. Revoke or rotate any exposed credential promptly. Record the affected commits, refs, artifacts and recipients privately. Review forks, cached views, workflow logs and releases as applicable. Removing a file or changing ignore rules leaves earlier commits intact. Coordinate history cleanup with repository owners before any rewrite. Repeat the full audit on a fresh clone before publication.

See [GitHub's guidance on leaked secrets](https://docs.github.com/en/code-security/secret-scanning/working-with-secret-scanning-and-push-protection/remediating-a-leaked-secret) and the [release checklist](docs/release-checklist.md).
