# 0007 · Neutral public naming; private records outside the public tree

**Status:** accepted (v0.2.0)

**Context.** The project began as a response to a public commentary video, and its design was developed in private collaboration notes.

**Decision.**
- Public code and docs describe ideas by their economics, e.g. "money-growth benchmark (quantity-theory rule of thumb)", not by the people who popularized them.
- Design history (independent visions, syntheses, reviews) lives in `council/`, which is git-ignored by default. Releasing any of it is a deliberate, separate decision.
- Public docs contain no private workspace links and no personal conversation history.

**Consequences.** The repository stands alone. Attribution to the academic literature is kept in the methodology.

**Update (v0.2.1):** git exclusion proved insufficient. The v0.2.0 archive was built from the working tree and shipped private files. See [ADR 0011](0011-release-allowlist.md).
