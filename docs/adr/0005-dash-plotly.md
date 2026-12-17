# 0005 · Dash + Plotly

**Status:** accepted

**Context.** The interface needs an interactive, Python-native dashboard that a non-specialist can run locally with one command, plus a shareable static output.

**Decision.** Dash for the app and Plotly for figures. Figure builders in `views.py` and `views_arena.py` are pure functions of data, shared by the app and `report.py`. Rejected alternatives:
- **Streamlit:** its rerun-everything model suits the Arena's cached heavy computations poorly.
- **Notebooks:** good for exploration (a marimo companion is a candidate), but not as the primary product.

**Consequences.** Dash 4 restyled its core components; theming is done through Dash CSS variables in `assets/augur.css`.
