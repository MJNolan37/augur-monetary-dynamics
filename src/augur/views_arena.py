"""Figures for the Arena and the Response Lab."""

from __future__ import annotations

import numpy as np
import pandas as pd
import plotly.graph_objects as go

from . import views as V
from .views import GRID, MUTED, PANEL, C, base_layout


def model_colors(order: list[str]) -> dict[str, str]:
    """Fixed color per model *key* (identity, not rank), so filters never repaint survivors."""
    fixed = ["m2", "excess", "credit", "phillips", "rates", "fiscal", "divisia", "ar"]
    cmap = {k: C[i] for i, k in enumerate(fixed)}
    cmap["ensemble"] = "#e9e9e6"
    cmap["naive"] = "#6b6f78"
    return {k: cmap.get(k, MUTED) for k in order}


def rolling_ratio_fig(roll: pd.DataFrame, names: dict, usrec, highlight: list[str]) -> go.Figure:
    fig = go.Figure()
    cols = model_colors(list(roll.columns))
    for k in roll.columns:
        s = roll[k].dropna()
        hi = k in highlight
        fig.add_trace(
            go.Scatter(
                x=s.index,
                y=s.values,
                mode="lines",
                name=names.get(k, k),
                line=dict(color=cols[k] if hi else "#3a3f49", width=2 if hi else 1),
                opacity=1 if hi else 0.8,
                showlegend=hi,
                hovertemplate="%{y:.2f}",
            )
        )
    fig.add_hline(y=1, line=dict(color=MUTED, dash="dot"))
    V.shade(fig, usrec, roll.dropna(how="all").index.min() if not roll.empty else None)
    fig.update_yaxes(title_text="RMSE ÷ naive RMSE (log scale)", type="log")
    return base_layout(
        fig,
        "When did each theory earn its keep?",
        400,
        "Rolling 60-forecast RMSE relative to naive, updated in the month each outcome was published. "
        "Below 1 = beat naive. Highlighted: the four best by CRPS; gray: the rest.",
    )


def _unavailable(title: str, height: int, why: str) -> go.Figure:
    """An empty panel that says why it is empty, instead of a blank axis or a failed callback."""
    fig = go.Figure()
    fig.add_annotation(
        text=why, x=0.5, y=0.5, xref="paper", yref="paper", showarrow=False, font=dict(color=MUTED, size=13)
    )
    fig.update_xaxes(visible=False)
    fig.update_yaxes(visible=False)
    return base_layout(fig, title, height, "Unavailable on this sample.")


def regime_heatmap(reg: pd.DataFrame, min_n: int = 24) -> go.Figure:
    """RMSE ratios by real-time regime.

    v0.2.9 (review finding R7-02): when no regime reaches `min_n` common origins the table has only its
    count column, and v0.2.8's text formatting called ``np.vectorize`` on an empty array, which raised and
    took the whole Arena callback down with it (HTTP 500). That case now returns a panel explaining why the
    breakdown is unavailable, with the counts; rows below the minimum are labelled as not scored.
    """
    title = "Does the ranking depend on the regime?"
    data = reg.drop(columns=["n months"], errors="ignore")
    counts = reg["n months"].astype(int) if "n months" in reg else pd.Series(dtype=int)
    if data.empty or data.shape[1] == 0 or not np.isfinite(data.to_numpy(float)).any():
        detail = ", ".join(f"{i}: {n}" for i, n in counts.items()) or "no regimes"
        return _unavailable(
            title,
            420,
            f"Regime breakdown unavailable: every regime has fewer than {min_n} common forecast origins.<br>"
            f"<span style='font-size:11px'>{detail}</span>",
        )
    z = np.log(data.to_numpy(float))
    lim = np.nanmax(np.abs(z)) if np.isfinite(z).any() else 1
    fig = go.Figure(
        go.Heatmap(
            z=z,
            x=list(data.columns),
            y=[
                f"{i}  (n={int(n)})" if n >= min_n else f"{i}  (n={int(n)}; < {min_n}, not scored)"
                for i, n in zip(data.index, counts, strict=True)
            ],
            zmin=-lim,
            zmax=lim,
            colorscale=[[0, V.POS], [0.5, "#383838"], [1, V.NEG]],
            text=[["" if not np.isfinite(v) else f"{v:.2f}" for v in row] for row in data.to_numpy(float)],
            texttemplate="%{text}",
            textfont=dict(size=12),
            xgap=2,
            ygap=2,
            hovertemplate="%{y}<br>%{x}: RMSE ratio %{text}<extra></extra>",
            showscale=False,
        )
    )
    fig.update_xaxes(tickangle=-25, showgrid=False)
    fig.update_yaxes(autorange="reversed", showgrid=False)
    fig.update_layout(hovermode="closest")
    fig = base_layout(
        fig,
        "Does the ranking depend on the regime?",
        420,
        "RMSE relative to naive within each real-time regime. Blue = better than naive, red = worse. "
        "Regimes use only information available at each forecast origin.",
    )
    fig.update_layout(margin=dict(l=300, b=110))
    return fig


def weights_fig(w: pd.DataFrame, names: dict) -> go.Figure:
    fig = go.Figure()
    cols = model_colors(list(w.columns))
    for k in w.columns:
        fig.add_trace(
            go.Scatter(
                x=w.index,
                y=w[k],
                name=names.get(k, k),
                mode="lines",
                stackgroup="one",
                line=dict(width=0.5, color=PANEL),
                fillcolor=cols[k],
                hovertemplate="%{y:.2f}",
            )
        )
    fig.update_yaxes(range=[0, 1], title_text="weight")
    return base_layout(
        fig,
        "Predictive-likelihood weights over time",
        360,
        "exp(sum of the last 60 resolved log scores ÷ h), normalized; ÷h because overlapping forecasts "
        "repeat evidence. A weight measures recent forecast performance, not the probability that a "
        "theory is true.",
    )


def forecast_fig(fc: pd.DataFrame, key: str, name: str, usrec, h: int) -> go.Figure:
    """Each forecast plotted at the month its outcome describes (observation month).

    v0.2.8 (finding R6-03): rows are placed on the complete monthly calendar, so a month with no forecast or
    no outcome (e.g. a month whose data were never published) breaks the lines and the band instead of
    being bridged; the band is drawn as one polygon per uninterrupted run of months.
    """
    g = fc[fc["model"] == key].sort_values("obs").drop_duplicates("obs").set_index("obs")
    if len(g):
        g = g.reindex(pd.date_range(g.index.min(), g.index.max(), freq="MS"))
    x = pd.Series(g.index, index=g.index)
    lo, hi = g["mean"] - 1.2816 * g["sd"], g["mean"] + 1.2816 * g["sd"]
    cd = np.c_[g["origin"].dt.strftime("%Y-%m"), g["resolved"].dt.strftime("%Y-%m")]
    fig = go.Figure()
    ok = (lo.notna() & hi.notna()).to_numpy()
    runs = np.split(np.arange(len(ok)), np.where(np.diff(ok.astype(int)) != 0)[0] + 1) if len(ok) else []
    first = True
    for run in runs:
        if not len(run) or not ok[run[0]]:
            continue
        xr, hr, lr = x.iloc[run], hi.iloc[run], lo.iloc[run]
        fig.add_trace(
            go.Scatter(
                x=list(xr) + list(xr[::-1]),
                y=list(hr) + list(lr[::-1]),
                fill="toself",
                fillcolor="rgba(51,140,237,0.15)",
                line=dict(width=0),
                name="80% band",
                legendgroup="80% band",
                showlegend=first,
                hoverinfo="skip",
            )
        )
        first = False
    fig.add_trace(
        go.Scatter(
            x=x,
            y=g["mean"],
            name=f"{name}: forecast",
            mode="lines",
            connectgaps=False,
            customdata=cd,
            line=dict(color=C[0], width=1.6),
            hovertemplate="%{y:.2f} · made %{customdata[0]} · outcome published %{customdata[1]}",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=x,
            y=g["actual"],
            name="Outcome",
            mode="lines",
            connectgaps=False,
            line=dict(color="#e9e9e6", width=1.6),
            hovertemplate="%{y:.2f}",
        )
    )
    V.shade(fig, usrec, x.min())
    fig.update_yaxes(title_text="% yoy")
    return base_layout(
        fig,
        f"{name}: out-of-sample forecasts vs outcomes",
        380,
        "At the month each outcome describes. Inputs as of each origin (see release-date coverage).",
    )


def pit_fig(fc: pd.DataFrame, key: str) -> go.Figure:
    from .arena.scoring import pit

    g = fc[fc["model"] == key]
    u = pit(g["mean"], g["sd"], g["actual"])
    counts, edges = np.histogram(u, bins=10, range=(0, 1))
    fig = go.Figure(
        go.Bar(
            x=(edges[:-1] + edges[1:]) / 2,
            y=counts,
            width=0.09,
            marker=dict(color=C[0], line_width=0),
            hovertemplate="%{y} forecasts<extra></extra>",
        )
    )
    fig.add_hline(y=len(u) / 10, line=dict(color=MUTED, dash="dot"))
    fig.update_xaxes(title_text="PIT value", range=[0, 1])
    fig.update_layout(hovermode="closest", showlegend=False)
    return base_layout(
        fig,
        "Calibration (PIT histogram)",
        320,
        "Flat = well calibrated. U-shape = bands too narrow; hump = too wide; slope = biased. "
        "Overlapping forecasts make the bars noisy.",
    )


def reliability_fig(rel: pd.DataFrame, stats: dict) -> go.Figure:
    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=[0, 1],
            y=[0, 1],
            mode="lines",
            line=dict(color=MUTED, dash="dot"),
            name="perfect calibration",
            hoverinfo="skip",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=rel["mean forecast"],
            y=rel["observed freq"],
            mode="markers+lines",
            marker=dict(size=np.clip(np.sqrt(rel["n"]) * 2.2, 8, 28), color=V.C[7], line=dict(color=PANEL, width=2)),
            line=dict(color=V.C[7], width=1),
            name="probit (OOS)",
            customdata=rel["n"],
            hovertemplate="forecast %{x:.2f} → observed %{y:.2f}<br>n=%{customdata}<extra></extra>",
        )
    )
    fig.update_xaxes(title_text="forecast probability", range=[0, 1])
    fig.update_yaxes(title_text="observed frequency", range=[0, 1])
    fig.update_layout(hovermode="closest")
    sub = (
        f"Brier {stats['brier']:.3f} vs climatology {stats['brier_climatology']:.3f} → skill "
        f"{stats['brier_skill']:+.0%}. {stats['events']} recession months in {stats['n']} forecasts; "
        "few independent episodes, so treat as indicative."
    )
    return base_layout(fig, "Recession probabilities: were they calibrated out of sample?", 400, sub)


def irf_fig(
    irf: pd.DataFrame,
    yname: str,
    xname: str,
    identification: str,
    state_label: str | None,
    unavailable: dict | None = None,
) -> go.Figure:
    """Responses with their bands. v0.2.10 (R8-02): a state that is not estimable at some horizons is drawn only
    where it is estimable (one band per contiguous stretch, gaps left open), and one that is never estimable is
    not drawn at all; the panel says which, and why, instead of showing zeros with a zero-width band."""
    fig = go.Figure()
    series = (
        [("shock", "response", 0)]
        if "shock" in irf
        else [("shock_on", f"{state_label}: yes", 1), ("shock_off", f"{state_label}: no", 0)]
    )
    unavailable = unavailable or {}
    notes = []
    for col, label, ci in series:
        c = C[ci]
        rgba = f"rgba({int(c[1:3], 16)},{int(c[3:5], 16)},{int(c[5:7], 16)},0.16)"
        ok = irf[col].notna() & irf[f"{col}_lo"].notna() & irf[f"{col}_hi"].notna()
        if col in unavailable:
            notes.append(f"{label}: {unavailable[col]}")
        if not ok.any():
            continue
        okv = ok.to_numpy()
        run = pd.Series(np.cumsum(np.r_[True, okv[1:] != okv[:-1]]), index=irf.index)  # contiguous stretches
        for _, seg in irf[ok].groupby(run[ok]):
            fig.add_trace(
                go.Scatter(
                    x=list(seg.index) + list(seg.index[::-1]),
                    y=list(seg[f"{col}_hi"]) + list(seg[f"{col}_lo"][::-1]),
                    fill="toself",
                    fillcolor=rgba,
                    line=dict(width=0),
                    hoverinfo="skip",
                    showlegend=False,
                )
            )
        fig.add_trace(
            go.Scatter(
                x=irf.index,
                y=irf[col].where(ok),
                mode="lines+markers",
                name=label,
                connectgaps=False,
                line=dict(color=c, width=2),
                marker=dict(size=4),
                hovertemplate="h=%{x}: %{y:.3f}",
            )
        )
    if notes:
        fig.add_annotation(
            text="Not estimable — " + "<br>".join(notes),
            x=0.01,
            y=0.99,
            xref="paper",
            yref="paper",
            xanchor="left",
            yanchor="top",
            showarrow=False,
            align="left",
            font=dict(color=MUTED, size=11),
        )
    fig.add_hline(y=0, line=dict(color=GRID))
    fig.update_xaxes(title_text="months after shock")
    fig.update_yaxes(title_text=f"Δ {yname}")
    fig.update_layout(hovermode="x unified")
    return base_layout(
        fig,
        f"Response of {yname} to a one-unit shock in {xname}",
        420,
        (
            f"Local projections (lag-augmented, robust errors), 90% bands; measured coverage ≈ 88–90% under a "
            f"persistent-outcome null. Identification: {identification}."
            if state_label is None
            else f"State-dependent local projections, 90% bands; a state is shown only with ≥ 24 complete months, where "
            f"measured coverage is ≈ 82–92% (below nominal). Identification: {identification}."
        ),
    )
