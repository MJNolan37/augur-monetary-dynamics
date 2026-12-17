"""Figure builders shared by the Dash app and the static HTML report.

Design rules (enforced here, not left to taste):
  * one y-axis per chart: different units go in stacked panels or get z-scored;
  * categorical colors in a fixed order, keyed to the entity, never to rank;
  * NBER recessions shaded in neutral gray, the same on every time-series chart;
  * thin marks, quiet grid, hover on everything.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

# Validated dark-mode categorical order (dataviz reference palette, dark steps)
C = ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263"]
SURFACE = "#14161a"
PANEL = "#1b1e24"
TEXT = "#e9e9e6"
MUTED = "#9a9ca3"
GRID = "#2a2e36"
REC = "rgba(160,160,170,0.16)"
POS, NEG = "#338ced", "#eb6263"  # diverging poles (blue/red)

FONT = "Inter, -apple-system, Segoe UI, Roboto, sans-serif"

# Set to a string (e.g. "SYNTHETIC DATA") to stamp every figure. Synthetic results must never be
# separable from their label: a screenshot of a demo chart carries the watermark with it.
WATERMARK: str | None = None


def base_layout(fig: go.Figure, title: str | None = None, height: int = 380, subtitle: str | None = None) -> go.Figure:
    t = None
    if title:
        t = f"<b>{title}</b>" + (
            f"<br><span style='font-size:12px;color:{MUTED}'>{subtitle}</span>" if subtitle else ""
        )
    fig.update_layout(
        title=dict(text=t, x=0.01, xanchor="left", font=dict(size=15, color=TEXT)),
        paper_bgcolor=PANEL,
        plot_bgcolor=PANEL,
        height=height,
        font=dict(family=FONT, color=TEXT, size=12),
        margin=dict(l=56, r=24, t=74 if subtitle else 50, b=64),
        hovermode="x unified",
        hoverlabel=dict(bgcolor="#23262d", bordercolor=GRID, font=dict(color=TEXT)),
        legend=dict(
            orientation="h",
            y=-0.08,
            yanchor="top",
            x=0,
            xanchor="left",
            bgcolor="rgba(0,0,0,0)",
            font=dict(color=MUTED),
        ),
    )
    if WATERMARK:
        fig.add_annotation(
            text=WATERMARK,
            xref="paper",
            yref="paper",
            x=0.5,
            y=0.5,
            showarrow=False,
            font=dict(size=46, color="rgba(210,142,5,0.10)"),
            textangle=-18,
        )
    fig.update_xaxes(showgrid=False, linecolor=GRID, tickfont=dict(color=MUTED), zeroline=False)
    fig.update_yaxes(
        gridcolor=GRID,
        gridwidth=1,
        linecolor=GRID,
        tickfont=dict(color=MUTED),
        zeroline=True,
        zerolinecolor="#3a3f49",
        zerolinewidth=1,
    )
    return fig


def recession_spans(usrec: pd.Series | None, start=None, end=None) -> list[tuple]:
    if usrec is None or usrec.empty:
        return []
    r = usrec.resample("MS").last().fillna(0)
    if start is not None:
        r = r[r.index >= pd.Timestamp(start) - pd.DateOffset(months=1)]
    if end is not None:
        r = r[r.index <= pd.Timestamp(end)]
    on = r == 1
    spans, st = [], None
    for d, v in on.items():
        if v and st is None:
            st = d
        elif not v and st is not None:
            spans.append((st, d))
            st = None
    if st is not None:
        spans.append((st, r.index[-1]))
    return spans


def shade(fig: go.Figure, usrec, start=None, end=None, rows: int = 1) -> go.Figure:
    for a, b in recession_spans(usrec, start, end):
        for row in range(1, rows + 1):
            kw = dict(row=row, col=1) if rows > 1 else {}
            fig.add_vrect(x0=a, x1=b, fillcolor=REC, line_width=0, layer="below", **kw)
    return fig


def with_breaks(s: pd.Series) -> pd.Series:
    """`s` with every missing period of its own regular calendar present as a NaN row (v0.2.8, finding R6-03).

    Plotly joins consecutive points of a line however far apart they are, so a dropped or never-recorded month
    would otherwise be drawn as a straight trajectory through a period with no data. Applies to month-start
    series (monthly, quarterly or annual steps) and to series on a 7-day grid (weekly); other series, such as
    daily market data with their own trading calendars, are returned unchanged.
    """
    idx = s.index
    if not isinstance(idx, pd.DatetimeIndex) or len(idx) < 2 or not idx.is_unique or not idx.is_monotonic_increasing:
        return s
    idx = idx.as_unit("ns")
    if (idx == idx.to_period("M").to_timestamp()).all():
        months = idx.year.to_numpy() * 12 + idx.month.to_numpy()
        steps = np.diff(months)
        step = int(steps.min())
        if step >= 1 and (steps % step == 0).all():
            return s.set_axis(idx).reindex(pd.date_range(idx[0], idx[-1], freq=f"{step}MS"))
        return s
    gaps = np.diff(idx.asi8)
    week = 7 * 86_400 * 10**9
    if (gaps % week == 0).all():
        return s.set_axis(idx).reindex(pd.date_range(idx[0], idx[-1], freq="7D"))
    return s


def isolated(s: pd.Series) -> pd.Series:
    """Observed points with no observed neighbour on either side: a line cannot show them, so they get markers."""
    ok = s.notna().to_numpy()
    before = np.r_[False, ok[:-1]]  # neighbours in the plotted array (already on its complete calendar)
    after = np.r_[ok[1:], False]
    return s[ok & ~before & ~after]


def line(fig, s: pd.Series, i: int, name: str | None = None, dash=None, width=2, row=None, fmt=".2f", showlegend=True):
    kw = dict(row=row, col=1) if row else {}
    s = with_breaks(s)  # v0.2.8: a missing period breaks the line; it is never bridged
    name = name or s.name
    fig.add_trace(
        go.Scatter(
            x=s.index,
            y=s.values,
            name=name,
            legendgroup=str(name),
            mode="lines",
            connectgaps=False,
            line=dict(color=C[i % len(C)], width=width, dash=dash),
            hovertemplate=f"%{{y:{fmt}}}",
            showlegend=showlegend,
        ),
        **kw,
    )
    lone = isolated(s)
    if len(lone):
        fig.add_trace(
            go.Scatter(
                x=lone.index,
                y=lone.values,
                name=name,
                legendgroup=str(name),
                mode="markers",
                marker=dict(color=C[i % len(C)], size=5),
                hovertemplate=f"%{{y:{fmt}}}",
                showlegend=False,
            ),
            **kw,
        )
    return fig


# ---------------------------------------------------------------------------------------
def sparkline(s: pd.Series, i: int = 0) -> go.Figure:
    s = with_breaks(s)  # v0.2.8: a missing month breaks the sparkline instead of being bridged
    fig = go.Figure(
        go.Scatter(
            x=s.index,
            y=s.values,
            mode="lines",
            connectgaps=False,
            line=dict(color=C[i], width=1.6),
            hovertemplate="%{x|%b %Y}: %{y:.2f}<extra></extra>",
        )
    )
    fig.update_layout(
        height=56,
        margin=dict(l=0, r=0, t=2, b=2),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        showlegend=False,
    )
    fig.update_xaxes(visible=False)
    fig.update_yaxes(visible=False)
    return fig


def money_vs_trend(m2: pd.Series, trend: pd.Series, gap: pd.Series, usrec, start="2000-01-01") -> go.Figure:
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[0.62, 0.38], vertical_spacing=0.06)
    m2, trend, gap = m2[start:], trend[start:], gap[start:]
    line(fig, m2 / 1000, 0, "M2 ($ trillions)", row=1)
    line(fig, trend / 1000, 6, "2010–19 log trend, extrapolated", dash="dot", row=1)
    fig.add_trace(
        go.Bar(
            x=gap.index,
            y=gap.values,
            name="Gap vs trend (%)",
            showlegend=False,
            marker=dict(color=np.where(gap.values >= 0, NEG, POS), line_width=0),  # red = more money than trend
            hovertemplate="%{y:.1f}%",
        ),
        row=2,
        col=1,
    )
    shade(fig, usrec, start, rows=2)
    fig.update_yaxes(title_text="$ tn", row=1, col=1)
    fig.update_yaxes(title_text="gap %", row=2, col=1)
    return base_layout(
        fig,
        "Money overhang: M2 vs its pre-2020 trend",
        460,
        "Growth can turn negative while the level is still above trend; both matter.",
    )


def lagged_overlay(
    x: pd.Series, y: pd.Series, lag: int, usrec, xname: str, yname: str, start="1960-01-01"
) -> go.Figure:
    fig = go.Figure()
    xs = x.copy()
    xs.index = xs.index + pd.DateOffset(months=lag)
    line(fig, xs[start:], 0, f"{xname} (shifted +{lag}m)")
    line(fig, y[start:], 1, yname)
    shade(fig, usrec, start)
    fig.update_yaxes(title_text="% yoy")
    return base_layout(
        fig,
        f"{xname} shifted forward {lag} months vs {yname}",
        400,
        "Same units, one axis. If the lines rhyme, the lag is doing work; check the Lead–Lag Lab before believing it.",
    )


def exchange_bars(dec: pd.DataFrame, start="1990-01-01") -> go.Figure:
    d = dec[start:]
    fig = make_subplots(
        rows=2,
        cols=1,
        shared_xaxes=True,
        vertical_spacing=0.08,
        subplot_titles=("Demand side: M + V = nominal GDP", "Supply side: P + Y = nominal GDP"),
    )
    for i, (col, name) in enumerate([("M", "Money (M)"), ("V", "Velocity (V)")]):
        fig.add_trace(
            go.Bar(
                x=d.index,
                y=d[col],
                name=name,
                marker=dict(color=C[i], line=dict(color=PANEL, width=1)),
                hovertemplate="%{y:.1f}",
            ),
            row=1,
            col=1,
        )
    for i, (col, name) in enumerate([("P", "Prices (P)"), ("Y", "Real output (Y)")], start=2):
        fig.add_trace(
            go.Bar(
                x=d.index,
                y=d[col],
                name=name,
                marker=dict(color=C[i], line=dict(color=PANEL, width=1)),
                hovertemplate="%{y:.1f}",
            ),
            row=2,
            col=1,
        )
    for r in (1, 2):
        fig.add_trace(
            go.Scatter(
                x=d.index,
                y=d["NGDP"],
                name="Nominal GDP",
                mode="lines",
                line=dict(color=TEXT, width=1.6),
                showlegend=(r == 1),
                hovertemplate="%{y:.1f}",
            ),
            row=r,
            col=1,
        )
    fig.update_layout(barmode="relative", bargap=0.08)
    fig.update_yaxes(title_text="log growth, % yoy")
    for a in fig.layout.annotations:
        a.font = dict(color=MUTED, size=12)
    return base_layout(
        fig,
        "The equation of exchange, decomposed",
        560,
        "Exact in log growth rates. Identity residuals are checked in tests (|resid| < 1e-9).",
    )


def velocity_fit(v: pd.Series, fitted: pd.Series, usrec, stats: dict) -> go.Figure:
    fig = go.Figure()
    line(fig, v, 0, "M2 velocity (actual)")
    line(fig, fitted, 3, "Explained by 3-month T-bill rate", dash="dot")
    shade(fig, usrec, v.index.min())
    sub = (
        f"log V = a + b·T-bill. Levels: b = {stats['slope_levels']:.3f} (HAC t = {stats['t_levels']:.1f}, "
        f"R² = {stats['r2_levels']:.2f}); first differences: b = {stats['slope_diffs']:.3f} "
        f"(t = {stats['t_diffs']:.1f}). n = {stats['n']} quarters."
    )
    return base_layout(fig, "Velocity as money demand: is it predictable?", 400, sub)


def net_liquidity_fig(nl: pd.DataFrame, contrib: pd.DataFrame, usrec) -> go.Figure:
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[0.55, 0.45], vertical_spacing=0.07)
    line(fig, nl["Fed assets"] / 1000, 0, "Fed total assets", row=1, width=1.4)
    line(fig, nl["Net liquidity"] / 1000, 2, "Net liquidity = assets − TGA − ON RRP", row=1)
    for i, col in [(1, "TGA"), (3, "ON RRP"), (0, "Fed assets")]:
        fig.add_trace(
            go.Bar(
                x=contrib.index,
                y=contrib[col],
                name=f"{col} contribution",
                marker=dict(color=C[i], line=dict(color=PANEL, width=0.5)),
                hovertemplate="%{y:,.0f}bn",
                showlegend=True,
            ),
            row=2,
            col=1,
        )
    fig.update_layout(barmode="relative", bargap=0)
    shade(fig, usrec, nl.index.min(), rows=2)
    fig.update_yaxes(title_text="$ tn", row=1, col=1)
    fig.update_yaxes(title_text="13-week Δ, $ bn", row=2, col=1)
    return base_layout(
        fig,
        "Fed plumbing: what's adding or draining liquidity",
        520,
        "Liabilities are sign-flipped, so the bars sum exactly to the 13-week change in net liquidity.",
    )


def zscore_compare(series: dict[str, pd.Series], title: str, subtitle: str, usrec) -> go.Figure:
    fig = go.Figure()
    start = None
    for i, (name, s) in enumerate(series.items()):
        z = (s - s.mean()) / s.std()
        line(fig, z, i, name)
        start = z.index.min() if start is None else max(start, z.index.min())
    shade(fig, usrec, start)
    fig.update_yaxes(title_text="z-score (own history)")
    return base_layout(fig, title, 380, subtitle)


def lending_chain_fig(df: pd.DataFrame, usrec, start="1990-01-01") -> go.Figure:
    d = df[start:]
    cols = list(d.columns)
    fig = make_subplots(rows=3, cols=1, shared_xaxes=True, vertical_spacing=0.05, subplot_titles=cols)
    for i, c in enumerate(cols):
        line(fig, d[c], [0, 3, 2][i], c, row=i + 1, showlegend=False)  # v0.2.8: no dropna, gaps break
    shade(fig, usrec, start, rows=3)
    for a in fig.layout.annotations:
        a.font = dict(color=MUTED, size=12)
        a.x, a.xanchor = 0.0, "left"
    fig = base_layout(
        fig,
        "The bank-lending channel, as a testable chain",
        640,
        "Lending margin (curve) → loan officers' standards (SLOOS) → loan growth. Test each link in the Lead–Lag Lab.",
    )
    fig.update_layout(margin=dict(t=96))
    return fig


def recession_prob_fig(prob: pd.Series, spread: pd.Series, usrec, fit: dict, start="1985-01-01") -> go.Figure:
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[0.55, 0.45], vertical_spacing=0.07)
    p = prob[start:] * 100
    fig.add_trace(
        go.Scatter(
            x=p.index,
            y=p.values,
            name="P(recession) 12m ahead",
            mode="lines",
            line=dict(color=C[7], width=2),
            fill="tozeroy",
            fillcolor="rgba(235,98,99,0.12)",
            hovertemplate="%{y:.0f}%",
        ),
        row=1,
        col=1,
    )
    sm = spread.resample("MS").mean()[start:]
    fig.add_trace(
        go.Bar(
            x=sm.index,
            y=sm.values,
            name="10y − 3m spread",
            showlegend=False,
            marker=dict(color=np.where(sm.values >= 0, POS, NEG), line_width=0),
            hovertemplate="%{y:.2f}pp",
        ),
        row=2,
        col=1,
    )
    shade(fig, usrec, start, rows=2)
    fig.update_yaxes(title_text="%", range=[0, 100], row=1, col=1)
    fig.update_yaxes(title_text="pp", row=2, col=1)
    sub = (
        f"Probit fit: Φ({fit['a']:.2f} {fit['b']:+.2f}·spread), pseudo-R² {fit['pseudo_r2']:.2f}, n = {fit['n']}. "
        "Probability is plotted at the month it refers to."
    )
    return base_layout(fig, "Yield-curve recession model (Estrella–Mishkin style)", 500, sub)


def lag_test_lines(peak: tuple[int, float], fw: dict | None) -> list[str]:
    """What the scan shows and exactly what the search-corrected p-value tests (v0.2.6), one sentence per line.

    The descriptive peak comes from all overlapping months of the raw series over the selected leads.
    The p-value comes from the longest gap-free run, prewhitened, over leads 0..K, where K is capped at
    n/4 of that run. When the two differ, the text says so; a peak outside 0..K is never evaluated by p.
    """
    k, r = peak
    lines = [f"Descriptive peak (raw series, all overlapping months): lead k = {k}, r = {r:.2f}."]
    if not fw:
        return lines + ["Search-corrected test not run."]
    sel = fw.get("max_lag_requested")
    if not fw.get("p_familywise") == fw.get("p_familywise"):  # NaN: no test
        return lines + [f"Search-corrected test {fw.get('note', 'unavailable')}."]
    kt, lt, n = fw.get("max_lag_tested"), fw.get("lag"), fw.get("n")
    rng = f"leads 0–{kt}"
    if sel is not None and kt is not None and kt < sel:
        rng += f" (you selected 0–{sel}; capped at n/4 of the {n} gap-free months)"
    lines.append(
        f"Search-corrected test ({fw.get('method')}, prewhitened, gap-free n = {n}) over {rng}: "
        f"its best lead is k = {lt}, family-wise p = {fw.get('p_familywise'):.3f}."
    )
    if kt is not None and k is not None and k > kt:
        lines.append(
            f"The displayed peak at k = {k} is outside the tested range, so this p-value does not evaluate it."
        )
    elif lt is not None and k is not None and lt != k:
        lines.append("The test's best lead differs from the displayed peak (prewhitened, gap-free data).")
    return lines


def lag_test_text(peak: tuple[int, float], fw: dict | None) -> str:
    return " ".join(lag_test_lines(peak, fw)) + " "


def ccf_fig(ccf: pd.DataFrame, xname: str, yname: str, peak: tuple[int, float], fw: dict | None = None) -> go.Figure:
    sig = ccf["corr"].abs() > ccf["band"]
    colors = np.where(sig, np.where(ccf["corr"] > 0, POS, NEG), "#4a4f5a")
    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            x=ccf.index,
            y=ccf["corr"],
            marker=dict(color=colors, line_width=0),
            name="correlation",
            customdata=np.c_[ccf["n"], ccf["n_eff"], ccf["band"]],
            hovertemplate="lag %{x}: r = %{y:.2f}<br>n = %{customdata[0]}, "
            "n_eff ≈ %{customdata[1]:.0f}, 95% band ±%{customdata[2]:.2f}<extra></extra>",
        )
    )
    for sgn in (1, -1):
        fig.add_trace(
            go.Scatter(
                x=ccf.index,
                y=sgn * ccf["band"],
                mode="lines",
                showlegend=False,
                line=dict(color=MUTED, width=1, dash="dot"),
                hoverinfo="skip",
            )
        )
    kt = (fw or {}).get("max_lag_tested")
    if kt is not None and len(ccf) and ccf.index.max() > kt:  # leads the search-corrected test did not cover
        fig.add_vrect(
            x0=kt + 0.5,
            x1=ccf.index.max() + 0.5,
            fillcolor=MUTED,
            opacity=0.12,
            line_width=0,
            annotation_text="not in the search-corrected test",
            annotation_position="top left",
            annotation_font=dict(color=MUTED, size=11),
        )
    fig.add_vline(x=0, line=dict(color=GRID, width=1))
    fig.update_layout(hovermode="closest", showlegend=False)
    fig.update_xaxes(title_text=f"lag k (months). k > 0: {xname} leads {yname}")
    fig.update_yaxes(title_text="corr(x[t−k], y[t])", range=[-1, 1])
    # One sentence per line: Plotly titles do not wrap, and the sentence saying which peak the p-value does
    # not evaluate must be visible, not clipped at the chart edge.
    lines = lag_test_lines(peak, fw) + [
        "Gray bars: inside a pointwise band (descriptive only, not a test of the best lag)."
    ]
    fig = base_layout(fig, "Cross-correlation scan", 420 + 16 * len(lines), "<br>".join(lines))
    # Anchored to the container's top edge with padding (v0.2.7): at y=0.985 the bold first line was clipped.
    fig.update_layout(
        margin=dict(t=64 + 19 * len(lines)), title=dict(yref="container", y=1, yanchor="top", pad=dict(t=12))
    )
    return fig


def rolling_fig(roll: pd.Series, usrec) -> go.Figure:
    fig = go.Figure()
    if roll.notna().any():  # trim empty windows at either end only; interior gaps stay gaps
        roll = roll.loc[roll.first_valid_index() : roll.last_valid_index()]
    line(fig, roll, 6, roll.name)  # v0.2.8: was roll.dropna(), which bridged interior gaps
    shade(fig, usrec, roll.first_valid_index())
    fig.update_yaxes(range=[-1, 1], title_text="corr")
    return base_layout(
        fig,
        "Is the link stable? Rolling link strength",
        320,
        "A link that only exists in one era is a regime, not a law.",
    )


def event_fig(tab: pd.DataFrame, current_q: int, outcome_label: str) -> go.Figure:
    fig = go.Figure()
    for i, (q, r) in enumerate(tab.iterrows()):
        cur = (i + 1) == current_q
        col = C[1] if cur else C[0]
        fig.add_trace(
            go.Scatter(
                x=[q, q],
                y=[r["p10"], r["p90"]],
                mode="lines",
                line=dict(color=col, width=6),
                opacity=0.45,
                showlegend=False,
                hoverinfo="skip",
            )
        )
        fig.add_trace(
            go.Scatter(
                x=[q],
                y=[r["median"]],
                mode="markers",
                marker=dict(color=col, size=13, line=dict(color=PANEL, width=2)),
                showlegend=False,
                hovertemplate=(
                    f"{q}{' (today)' if cur else ''}<br>signal {r['signal range']}"
                    f"<br>median %{{y:.2f}}<br>p10–p90: {r['p10']:.2f} to {r['p90']:.2f}"
                    f"<br>n = {r['n']} months, {r['episodes']} episodes<extra></extra>"
                ),
            )
        )
        fig.add_annotation(
            x=q,
            y=r["p90"],
            text=f"n={r['n']}<br>{r['episodes']} ep.",
            showarrow=False,
            yshift=18,
            font=dict(color=MUTED, size=10),
        )
    fig.add_hline(y=0, line=dict(color=GRID))
    fig.update_layout(hovermode="closest")
    fig.update_xaxes(title_text="signal quintile (Q1 = lowest)")
    fig.update_yaxes(title_text=outcome_label)
    return base_layout(
        fig,
        "What happened next, by signal quintile",
        420,
        "Dot = median, bar = 10th–90th percentile. Orange = the quintile today's reading falls in. "
        "Overlapping windows: trust 'episodes' over 'n'.",
    )


def benchmark_fig(
    bm: pd.DataFrame, usrec, label: str = "M2", m4: pd.DataFrame | None = None, start="1985-01-01"
) -> go.Figure:
    b = bm[start:]
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[0.58, 0.42], vertical_spacing=0.07)
    line(fig, b["Money growth"], 0, f"{label} growth (yoy %)", row=1)
    if m4 is not None:
        line(fig, m4[start:]["Money growth"], 6, "Divisia M4 growth (yoy %)", row=1)
    line(fig, b["Benchmark (trend real + target)"], 3, "Benchmark: trend real growth + 2%", dash="dash", row=1)
    if "Velocity-adjusted benchmark" in b:
        line(fig, b["Velocity-adjusted benchmark"], 4, "Velocity-adjusted benchmark", dash="dot", row=1, width=1.5)
    ex = b["Excess vs benchmark"]
    fig.add_trace(
        go.Bar(
            x=ex.index,
            y=ex.values,
            name="Excess vs benchmark (pp)",
            showlegend=False,
            marker=dict(color=np.where(ex.values >= 0, NEG, POS), line_width=0),
            hovertemplate="%{y:.1f}pp",
        ),
        row=2,
        col=1,
    )
    shade(fig, usrec, start, rows=2)
    fig.update_yaxes(title_text="% yoy", row=1, col=1)
    fig.update_yaxes(title_text="excess, pp", row=2, col=1)
    return base_layout(
        fig,
        "Money-growth benchmark: actual vs non-inflationary growth",
        500,
        "Benchmark = trailing 10-yr real GDP growth + 2% target. The rule assumes stable velocity; "
        "the dotted line relaxes that. Red = money growing faster than the benchmark.",
    )
