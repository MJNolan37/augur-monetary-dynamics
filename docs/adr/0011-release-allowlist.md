# 0011 · Distributables are built from an allowlist and inspected as artifacts

**Status:** accepted (v0.2.1). Extends ADR 0007.

## Context
The v0.2.0 distributable ZIP contained four private collaboration files. They were git-ignored, but the archive was made with `zip -r` of the working tree, and git rules describe a repository, not an archive. Nothing inspected the artifact that was actually shipped.

## Decision
- Private development records live **outside** the project tree, in a separate private archive.
- `scripts/build_dist.py` includes only files matching `release/allowlist.txt`, writes a per-file SHA-256 manifest into the archive and produces reproducible bytes (fixed timestamps).
- `scripts/verify_dist.py` opens the **built archive** and enforces `release/policy.toml`:
  - forbidden paths (private folders, data caches, credentials, bytecode, nested archives)
  - required members
  - forbidden content (private collaboration names, private workspace links, local paths, key-shaped strings, e-mail addresses, employer and person names)
  - a single version-named top folder
  - checksums
- The build deletes any archive that fails.
- Tests plant a private file *and* add it to the allowlist, and plant a key-shaped secret. Verification must catch both.
- CI runs build and verification.

## Consequences
Shipping a new kind of file requires editing the allowlist, which is a reviewable release decision.

## Amendment (v0.2.9): the verifier reads every member and enforces the allowlist
The header of `release/allowlist.txt` said it was verified against the built archive. The verifier did not check that, and it read members as text only if their suffix was on a fixed list, which skipped `.env.example` and `MANIFEST.sha256` (review finding R7-03). The verifier now:
- admits a member only if the allowlist matches it, using the same rule as the build;
- classifies members by content: UTF-8 text, or a binary type listed in `[content] binary`. Anything else fails as unreadable;
- scans every text member, including the manifest, with both checks, and scans binaries for private terms in their raw bytes;
- requires a well-formed manifest that lists every member exactly once.
The policy file's exemption from the pattern scan now covers only its own pattern definitions. Shipping a new kind of file therefore needs an allowlist entry and, if it is binary, a policy entry. Both are reviewable release decisions.
