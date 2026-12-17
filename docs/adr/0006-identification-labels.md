# 0006 · Identification labels on every response estimate

**Status:** accepted (v0.2.0)

**Decision.** `causal.localproj` returns a result object that always carries an identification level:
- **ASSOCIATIONAL:** raw change in X.
- **RECURSIVE:** innovation in X, valid under a within-month timing assumption.
- **EXTERNAL:** a user-supplied identified shock.

The UI prints the level in the chart subtitle. No result can be rendered without it.

**Consequences.** Upgrading a claim from "response" to "effect" requires a better shock series, not better rhetoric.

## Amendment (v0.2.10): a state-dependent response needs support
An identification label says what kind of claim a response is. It cannot rescue a response that the data do not estimate.

For a state-dependent projection, each state's response is reported at a horizon only if two conditions hold:
- the state has at least 24 complete months there;
- its interaction column is identified, i.e. not in the span of the other regressors.

Otherwise it is reported as not estimable, with the counts, and is not drawn. Before v0.2.10 a state with no months got the pseudo-inverse's answer: a zero response with a zero-width band (review finding R8-02). A state whose input is missing cannot be selected; before v0.2.10 it fell back to the pooled estimate (R8-03).

The minimum comes from a coverage simulation. Below 24 months, nominal-90% bands covered 44–81% of the time; from 24 months, 82–92%, close to what larger states achieve.
