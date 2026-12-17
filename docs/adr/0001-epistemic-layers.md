# 0001 · Organize by epistemic layer

**Status:** accepted (v0.2.0)

**Context.** v0.1 grouped views by topic (money, plumbing, credit). That mixed claims of different strength on one screen: an accounting identity sat next to a correlation that could be read as a forecast. The review asked for four layers: Observatory, Exploratory Intelligence, Predictive Arena, Causal Laboratory.

**Decision.** The top-level navigation is by *kind of claim*: I Observatory (measurement), II Exploration (association), III Arena (out-of-sample prediction), IV Response Lab (conditional response). Topic tabs live inside a layer. Each layer shows a badge that names its claim type and its limit.

"Causal Laboratory" was renamed **Response Lab**. Nothing built from public macro time series earns the word *causal* by default; an estimate earns it only through its identification, which is labeled per result (ADR 0006).

**Consequences.** New features must declare a layer. A feature that wants two layers (e.g. a forecast with an impulse response) is two features. Code mirrors this: `analytics/` (I–II), `arena/` (III), `causal/` (IV).
