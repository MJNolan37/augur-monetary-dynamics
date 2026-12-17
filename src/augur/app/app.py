"""Augur — Monetary Dynamics: interactive research dashboard (Dash).

Run:  python -m augur.app            (auto: cache → FRED)
      python -m augur.app --demo     (synthetic, clearly labeled)
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from dash import Dash, Input, Output, dash_table, dcc, html

from .. import align, catalog
from .. import transforms as T
from .. import views as V
from ..analytics import events, leadlag
from ..arena.scoring import format_p
from ..model import Bundle, build
from ..temporal import calendar_lag
from .content import METHODOLOGY_MD, QUESTIONS

GRAPH_CFG = {
    "displaylogo": False,
    "modeBarButtonsToRemove": ["lasso2d", "select2d", "autoScale2d"],
    "toImageButtonOptions": {"format": "png", "scale": 2},
}


def G(fig, **kw):
    return dcc.Graph(figure=fig, config=GRAPH_CFG, **kw)


def card(children, cls="card"):
    return html.Div(children, className=cls)


def fmt(v, unit="", digits=1):
    return "—" if v is None or not np.isfinite(v) else f"{v:,.{digits}f}{unit}"


def pctile(s: pd.Series) -> float:
    s = s.dropna()
    return float((s < s.iloc[-1]).mean() * 100)


# ---------------------------------------------------------------- Instrument panel
def chain_nodes(b: Bundle):
    m, d = b.menu, b.derived
    nodes = []

    def node(title, s, unit, i, note, digits=1):
        if s is None or s.dropna().empty:
            return
        s = s.dropna()
        last, prev = s.iloc[-1], s[s.index <= s.index[-1] - pd.DateOffset(years=1)]
        chg = last - prev.iloc[-1] if len(prev) else np.nan
        nodes.append(
            dict(
                title=title,
                value=fmt(last, unit, digits),
                chg=chg,
                unit=unit,
                pct=pctile(s),
                date=s.index[-1].strftime("%b %Y"),
                spark=s[s.index >= s.index[-1] - pd.DateOffset(years=12)],
                i=i,
                note=note,
            )
        )

    nl = d.get("net_liq")
    node("Fed balance sheet", b.raw["WALCL"] / 1e6 if "WALCL" in b.raw else None, " tn", 0, "Total assets, $", 2)
    node("Net liquidity", nl["Net liquidity"] / 1000 if nl is not None else None, " tn", 2, "Assets − TGA − ON RRP", 2)
    node("Bank loans", m.get("Loan growth (yoy %)"), "%", 3, "yoy growth, all commercial banks")
    node("Broad money", m.get("M2 growth (yoy %)"), "%", 0, "M2 yoy growth")
    node("Money overhang", m.get("M2 gap vs 2010–19 trend (%)"), "%", 6, "M2 vs pre-2020 trend")
    node("Velocity", b.raw.get("M2V"), "", 1, "GDP / M2", 3)
    node("Nominal spending", m.get("Nominal GDP growth (yoy %)"), "%", 4, "nominal GDP yoy")
    node("Inflation", m.get("CPI inflation (yoy %)"), "%", 7, "CPI yoy")
    node("Yield curve", m.get("Curve 10y−3m (pp)"), " pp", 5, "10y − 3m spread", 2)
    rp = m.get("Recession probability (%)")
    if rp is not None:  # the model series is dated by the month it refers to; show it as of today
        rp = rp.copy()
        rp.index = rp.index - pd.DateOffset(months=12)
    node("Recession odds", rp, "%", 7, "probit: P(recession in 12m)", 0)
    return nodes


def node_card(n):
    chg = n["chg"]
    arrow = "▲" if chg > 0 else ("▼" if chg < 0 else "•")
    unit = "pp" if n["unit"] == "%" else n["unit"].strip()  # a change in a rate is in points
    chg_txt = "—" if not np.isfinite(chg) else f"{arrow} {abs(chg):,.2f}{(' ' + unit) if unit else ''} vs 1y ago"
    return html.Div(
        [
            html.Div(n["title"], className="node-title"),
            html.Div(n["value"], className="node-value"),
            html.Div(chg_txt, className="node-chg"),
            G(V.sparkline(n["spark"], n["i"]), className="spark", style={"height": "56px"}),
            html.Div(
                [html.Span(n["note"]), html.Span(f"{n['date']} · percentile {n['pct']:.0f}")], className="node-foot"
            ),
        ],
        className="node",
    )


def links_table(b: Bundle):
    rows = []
    for L in b.links:
        tone = (
            "ok"
            if L.verdict.startswith("passes")
            else "warn"
            if L.verdict.startswith(("held", "inconclusive"))
            else "na"
        )
        f2 = lambda v: fmt(v, digits=2)
        rows.append(
            html.Tr(
                [
                    html.Td([html.Div(L.name, className="link-name"), html.Div(L.hypothesis, className="link-hyp")]),
                    html.Td(f"{L.lag}m" if L.n else "—", title="peak of the full-sample cross-correlation"),
                    html.Td(f2(L.corr)),
                    html.Td(
                        [
                            html.Div(f"{L.p_fw:.3f}" if np.isfinite(L.p_fw) else "unavailable"),
                            html.Div(
                                f"at {L.p_lag}m (leads 0–{L.p_max_lag} tested) · n={L.p_n} · {L.p_sample}"
                                if np.isfinite(L.p_fw)
                                else f"longest gap-free run: {L.p_n} months",
                                className="link-hyp",
                            ),
                        ],
                        title=f"null 95th pct of max corr: {L.null_95:.2f}" if np.isfinite(L.null_95) else "",
                    ),
                    html.Td(f2(L.second_half)),
                    html.Td(f"{f2(L.annual)} (±{L.annual_band:.2f})" if np.isfinite(L.annual) else "—"),
                    html.Td(f2(L.recent)),
                    html.Td(html.Span(L.verdict, className=f"pill {tone}")),
                ]
            )
        )
    head = html.Tr(
        [
            html.Th(h)
            for h in [
                "Link (hypothesis)",
                "Peak lead (full sample)",
                "Corr",
                "Family-wise p (its lag & sample)",
                "2nd half*",
                "Annual sample",
                "Last 10y",
                "Verdict",
            ]
        ]
    )
    return html.Table([html.Thead(head), html.Tbody(rows)], className="links")


def links_tab(b: Bundle):
    return html.Div(
        [
            html.P(
                [
                    "Each link in the chain is screened three ways, because a lead found by searching 31 lags "
                    "will look significant by accident. ",
                    html.B("Passing is evidence of a predictive association, not of causation."),
                ],
                className="lede",
            ),
            card(
                [
                    html.H3("Link screen"),
                    links_table(b),
                    html.Ul(
                        [
                            html.Li(
                                "Family-wise p: the chance of a peak this strong if X and Y were unrelated but kept their "
                                "own persistence. Method: X is prewhitened by its own AR model and compared with 499 "
                                "IAAFT surrogates, repeating the whole lag search each time. Its false-positive rate "
                                "and power are measured by Monte Carlo in docs/validation/statistical-validity.md. "
                                "It is calibrated for stationary inputs: when both series contain independent level "
                                "shifts, about 9% of unrelated 10-year pairs reach p < 0.05 (Monte Carlo), so treat a "
                                "short sample spanning a structural break with caution."
                            ),
                            html.Li(
                                "2nd half*: correlation on the second half of the sample at the lag chosen on the first half."
                            ),
                            html.Li(
                                "Annual sample: one observation per year, removing the 11/12 overlap of monthly "
                                "year-over-year rates; ± is the naive 95% band at that n, and the hypothesized sign "
                                "must clear it. Any check that cannot be computed makes the verdict inconclusive."
                            ),
                        ],
                        className="muted small",
                    ),
                ]
            ),
        ]
    )


def panel_tab(b: Bundle):
    nodes = chain_nodes(b)
    chain = []
    for k, n in enumerate(nodes):
        chain.append(node_card(n))
        if k < len(nodes) - 1:
            chain.append(html.Div("→", className="arrow"))
    return html.Div(
        [
            html.P(
                "Read left to right: the Fed's balance sheet, bank lending, broad money, spending, prices. "
                "Each card shows today's reading, its 1-year change and its percentile in its own history. "
                "Whether each link has actually held is tested in Layer II → Link Screen.",
                className="lede",
            ),
            html.Div(chain, className="chain"),
        ]
    )


# ---------------------------------------------------------------- Static tabs
def money_tab(b: Bundle):
    d, r, us = b.derived, b.raw, b.raw.get("USREC")
    kids = []
    if "benchmark" in d:
        kids.append(card(G(V.benchmark_fig(d["benchmark"], us, "M2", d.get("benchmark_m4")))))
        if "benchmark_m4" not in d:
            kids.append(
                html.P(
                    "Divisia M4 (a user-cost-weighted broad aggregate) isn't on FRED. Download it from the Center for "
                    "Financial Stability and save it as data/external/DIVM4.csv to add it here.",
                    className="muted small",
                )
            )
    if "m2_gap" in d:
        kids.append(card(G(V.money_vs_trend(r["M2SL"], d["m2_trend"], d["m2_gap"], us))))
    kids.append(
        card(
            [
                html.Div(
                    [
                        html.Label("Shift M2 growth forward by (months):"),
                        dcc.Slider(0, 36, 1, value=18, id="lag-slider", marks={i: str(i) for i in range(0, 37, 6)}),
                    ],
                    className="control",
                ),
                dcc.Graph(id="lag-overlay", config=GRAPH_CFG),
            ]
        )
    )
    if "exchange" in d:
        kids.append(card(G(V.exchange_bars(d["exchange"]))))
    vd = b.stats.get("velocity_demand")
    if vd:
        kids.append(card(G(V.velocity_fit(d["velocity"], vd["fitted"], us, vd))))
    chk = b.stats.get("velocity_check_max_rel_err")
    if chk is not None:
        kids.append(
            html.P(
                f"Validation: Augur's velocity (GDP / quarterly-average M2) matches FRED's M2V within "
                f"{chk:.2%} at every quarter.",
                className="muted small",
            )
        )
    return html.Div(kids)


def plumbing_tab(b: Bundle):
    d, us = b.derived, b.raw.get("USREC")
    if "net_liq" not in d:
        return html.P("Plumbing series unavailable.")
    nl = d["net_liq"]
    kids = [card(G(V.net_liquidity_fig(nl, d["net_liq_contrib"], us)))]
    comp = {"Net liquidity (13w Δ)": nl["Net liquidity"].diff(13)}
    if "NFCI" in b.raw:
        comp["Financial conditions (NFCI, inverted)"] = -T.to_monthly(b.raw["NFCI"]).reindex(nl.index, method="ffill")
    if "SP500" in b.raw:
        sp = b.raw["SP500"].reindex(nl.index, method="ffill")
        comp["S&P 500 (13w % change)"] = (sp / sp.shift(13) - 1) * 100  # nl.index is a complete 7-day grid
    comp = {k: v.dropna() for k, v in comp.items()}
    kids.append(
        card(
            G(
                V.zscore_compare(
                    comp,
                    "Does net liquidity move with markets?",
                    "Each series z-scored on its own history, so they share one axis. "
                    "NFCI is inverted so up = easier conditions.",
                    us,
                )
            )
        )
    )
    return html.Div(kids)


def credit_tab(b: Bundle):
    d, r, us = b.derived, b.raw, b.raw.get("USREC")
    kids = []
    if "lending_chain" in d:
        kids.append(card(G(V.lending_chain_fig(d["lending_chain"], us))))
    if "credit_impulse" in d:
        ci = d["credit_impulse"]
        fig = V.base_layout(
            V.shade(V.line(go.Figure(), ci, 2), us, ci.index.min()),
            "Credit impulse: the acceleration of new lending",
            340,
            "Δ(12-month new loans) as % of nominal GDP. Spending tracks the flow of credit, not the stock.",
        )
        kids.append(card(G(fig)))
    if "probit" in b.stats:
        kids.append(card(G(V.recession_prob_fig(d["rec_prob"], r["T10Y3M"], us, b.stats["probit"]))))
    inv = b.stats.get("inversions")
    if inv is not None and inv.empty:  # v0.2.10 (R8-01): a valid curve can have no qualifying episode
        kids.append(
            card(
                [
                    html.H3("Inversion episodes (10y−3m, monthly average < 0 for ≥ 3 months)"),
                    html.P(
                        "None in this sample: the curve was never inverted for 3 or more consecutive months.",
                        className="muted",
                    ),
                ]
            )
        )
    elif inv is not None:
        inv = inv.copy()
        inv["start"] = inv["start"].dt.strftime("%b %Y")
        inv["end"] = inv["end"].dt.strftime("%b %Y")
        inv["min spread"] = inv["min spread"].round(2)
        kids.append(
            card(
                [
                    html.H3("Inversion episodes (10y−3m, monthly average < 0 for ≥ 3 months)"),
                    dash_table.DataTable(
                        inv.to_dict("records"),
                        [{"name": c, "id": c} for c in inv.columns],
                        style_as_list_view=True,
                        **TABLE_STYLE,
                    ),
                    html.P(
                        "Blank 'months to recession' = no NBER recession dated since that inversion began. "
                        "NBER dates arrive months to years late.",
                        className="muted small",
                    ),
                ]
            )
        )
    return html.Div(kids)


TABLE_STYLE = dict(
    style_header={
        "backgroundColor": V.PANEL,
        "color": V.MUTED,
        "fontWeight": "600",
        "border": "none",
        "borderBottom": f"1px solid {V.GRID}",
    },
    style_cell={
        "backgroundColor": V.PANEL,
        "color": V.TEXT,
        "border": "none",
        "borderBottom": f"1px solid {V.GRID}",
        "fontFamily": V.FONT,
        "fontSize": 13,
        "padding": "6px 10px",
        "textAlign": "right",
    },
)


def _unavailable(msg: str):
    return html.P(msg, className="note")


GRANGER_NOTE = (
    "Do past changes in X help predict changes in Y beyond Y's own past? 'Helps predict' is not "
    "'causes'. Descriptive only: most series here are year-over-year rates, and for unrelated pairs of "
    "such rates this table's smallest Holm p falls below 0.05 in roughly 17–20% of simulations, not 5% "
    "(about 4% for white-noise or AR pairs). Use the Holm column, never the smallest raw p "
    "(docs/validation/statistical-validity.md)."
)


def lead_lag_panel(x: pd.Series, y: pd.Series, mx: int, us=None):
    """The Lead–Lag panel: (scan figure, rolling figure, regime block, Granger block).

    v0.2.6: every part answers on its own. Too few overlapping months, constant inputs, undefined
    correlations or a degenerate regime bucket produce an explanation for that part only; a secondary
    diagnostic can never stop the scan from rendering, and nothing raises to the server.
    """
    ccf = leadlag.cross_correlation(x, y, mx)
    pk = leadlag.peak_lag(ccf)
    if pk[0] is None:
        # v0.2.7: say which of the four situations it is (no overlap, Y-first overlap only, a constant
        # series, otherwise undefined) instead of reporting every case as a constant series.
        why = leadlag.no_lead_diagnosis(x, y, ccf, mx)
        advice = "" if why["case"] == "y_first_only" else " Choose an earlier start or other series."
        msg = _unavailable(f"Lead–lag scan unavailable: {why['text']}.{advice}")
        return go.Figure(), go.Figure(), msg, html.Div()
    fw = leadlag.peak_significance(x, y, mx, 0, n_perm=199)  # two-sided search over leads 0..tested max
    scan = V.ccf_fig(ccf, "X", "Y", pk, fw)
    try:
        rs = leadlag.rolling_link_strength(x, y, pk[0], 120)
        if int(rs.notna().sum()) >= 2:
            roll = V.rolling_fig(rs, us)
        else:  # v0.2.7: a line needs two points; say why the chart would be empty
            roll = go.Figure().update_layout(
                title=f"Rolling correlation unavailable at lag {pk[0]}m: {int(rs.notna().sum())} of the 120-month "
                "windows have 80+ overlapping months in which both X and Y vary (a line needs at least 2)"
            )
    except Exception as e:  # a secondary diagnostic must not stop the scan from rendering
        roll = go.Figure().update_layout(title=f"Rolling correlation unavailable: {e}")
    try:
        th = leadlag.threshold_link(x, y, pk[0])
        tied = th.attrs.get("tied_at")
        if tied is not None:  # v0.2.7: ties make the buckets below / at / above one value, not 20–60–20
            how = (
                f"X's 20th and 80th percentiles are both {tied:.4g}, so the buckets are X below, at and above "
                f"that value (each of the {th.attrs['n_total']} months in exactly one; buckets of 10 months or "
                "fewer are not shown). A bucket where X or Y is constant has no slope."
            )
        else:
            how = (
                "Buckets = X's bottom 20%, middle 60% and top 20%. A steeper slope in 'high' suggests a "
                "threshold effect. A bucket where X or Y is constant has no slope."
            )
        if th.empty:
            ttxt = _unavailable(f"Regime check at lag {pk[0]}m unavailable: too few overlapping months per bucket.")
        else:
            th = th.round(2).reset_index(names="X bucket")
            ttxt = [
                html.H3(f"Regime check at lag {pk[0]}m: is the link stronger when X is extreme?"),
                dash_table.DataTable(
                    th.to_dict("records"),
                    [{"name": c, "id": c} for c in th.columns],
                    style_as_list_view=True,
                    **TABLE_STYLE,
                ),
                html.P(how, className="muted small"),
            ]
    except Exception as e:
        ttxt = _unavailable(f"Regime check unavailable: {e}")
    try:
        gr = leadlag.granger_display(x, y).round(4).reset_index()  # the family the Monte Carlo measures
        gr["F"] = gr["F"].astype(object).where(gr["F"].notna(), "n/a")  # v0.2.9 (R7-01): n/a, never blank
        for c in ("p", "p (Holm, across lags)"):  # and "<0.001", never a rounded 0
            gr[c] = gr[c].map(format_p).astype(object)
        gtxt = [
            html.H3("Granger tests on monthly changes (descriptive)"),
            html.P(GRANGER_NOTE, className="muted small"),
            dash_table.DataTable(
                gr.to_dict("records"),
                [{"name": c, "id": c} for c in gr.columns],
                style_as_list_view=True,
                **TABLE_STYLE,
            ),
        ]
    except Exception as e:
        gtxt = _unavailable(f"Granger test unavailable: {e}")
    return scan, roll, ttxt, gtxt


def leadlag_tab(b: Bundle):
    opts = list(b.menu)
    dd = lambda id_, v: dcc.Dropdown(opts, v, id=id_, clearable=False, className="dd")
    return html.Div(
        [
            card(
                [
                    html.Div(
                        [
                            html.Div([html.Label("Leading candidate (X)"), dd("ll-x", "M2 growth (yoy %)")]),
                            html.Div([html.Label("Outcome (Y)"), dd("ll-y", "CPI inflation (yoy %)")]),
                            html.Div([html.Label("Max lag (months)"), dcc.Slider(6, 48, 6, value=36, id="ll-max")]),
                            html.Div(
                                [
                                    html.Label("Sample starts"),
                                    dcc.Dropdown(
                                        [str(y) for y in range(1960, 2021, 5)],
                                        "1960",
                                        id="ll-start",
                                        clearable=False,
                                        className="dd",
                                    ),
                                ]
                            ),
                        ],
                        className="controls",
                    )
                ]
            ),
            card(dcc.Graph(id="ll-ccf", config=GRAPH_CFG)),
            card(dcc.Graph(id="ll-roll", config=GRAPH_CFG)),
            html.Div([card(html.Div(id="ll-thresh")), card(html.Div(id="ll-granger"))], className="two"),
        ]
    )


def event_tab(b: Bundle):
    opts = list(b.menu)
    return html.Div(
        [
            card(
                [
                    html.Div(
                        [
                            html.Div(
                                [
                                    html.Label("Signal (today's reading picks the quintile)"),
                                    dcc.Dropdown(
                                        opts, "M2 growth (yoy %)", id="ev-sig", clearable=False, className="dd"
                                    ),
                                ]
                            ),
                            html.Div(
                                [
                                    html.Label("Outcome"),
                                    dcc.Dropdown(
                                        opts, "CPI inflation (yoy %)", id="ev-out", clearable=False, className="dd"
                                    ),
                                ]
                            ),
                            html.Div([html.Label("Horizon (months ahead)"), dcc.Slider(3, 36, 3, value=12, id="ev-h")]),
                            html.Div(
                                [
                                    html.Label("Outcome measured as"),
                                    dcc.RadioItems(
                                        [
                                            {"label": " change from today", "value": "diff"},
                                            {"label": " level at horizon", "value": "level"},
                                        ],
                                        "diff",
                                        id="ev-kind",
                                        inline=True,
                                    ),
                                ]
                            ),
                            html.Div(
                                [
                                    html.Label("Quintile thresholds"),
                                    dcc.RadioItems(
                                        [
                                            {"label": " real-time (no look-ahead)", "value": "rt"},
                                            {"label": " full-sample (hindsight)", "value": "full"},
                                        ],
                                        "rt",
                                        id="ev-rt",
                                        inline=True,
                                    ),
                                ]
                            ),
                        ],
                        className="controls",
                    )
                ]
            ),
            card([html.Div(id="ev-summary"), dcc.Graph(id="ev-fig", config=GRAPH_CFG)]),
        ]
    )


def questions_tab():
    return html.Div(
        [
            card(
                [
                    html.Div(q["tag"], className="q-tag"),
                    html.H3(q["title"]),
                    dcc.Markdown(q["body"]),
                    html.Div(f"Where to look: {q['where']}", className="muted small"),
                ],
                cls="card q",
            )
            for q in QUESTIONS
        ],
        className="qgrid",
    )


def status_bar(b: Bundle):
    if b.demo:
        return html.Div(
            "DEMO MODE: synthetic data with a planted structure. Not real economic data. "
            "Run without --demo to load FRED.",
            className="banner demo",
        )
    from ..data.fred import active_manifest

    # Provenance of the vintage actually in use; entries with missing fields are skipped, not compared.
    act = active_manifest(b.manifest, b.vintage_used, [sid for sid in b.raw if catalog.get(sid).source == "fred"])
    last = [e["last"] for e in act.values() if isinstance(e.get("last"), str)]
    fetched = [e["fetched_at"] for e in act.values() if isinstance(e.get("fetched_at"), str)]
    msg = (
        f"{b.provenance} · latest observation {max(last) if last else '?'}"
        f" · fetched {max(fetched)[:16] if fetched else '?'} UTC"
    )
    if b.errors:
        msg += f" · {len(b.errors)} series/views unavailable (see console)"
    return html.Div(msg, className="banner")


# ---------------------------------------------------------------- App factory
LAYER_BADGES = {
    "I": ("Observatory", "OBSERVED", "What is happening? Measurements and accounting identities."),
    "II": (
        "Exploration",
        "ASSOCIATION",
        "What relationships appear? Screened for search bias; not prediction, not causation.",
    ),
    "III": (
        "Arena",
        "OUT-OF-SAMPLE PREDICTION",
        "What would have forecast well, with data as of each forecast date? Not causation.",
    ),
    "IV": (
        "Response Lab",
        "CONDITIONAL RESPONSE",
        "What follows a shock? Causal only under the stated identification.",
    ),
}


def layer(key: str, subtabs: list[tuple[str, object]]):
    name, badge, question = LAYER_BADGES[key]
    return html.Div(
        [
            html.Div(
                [html.Span(badge, className=f"badge b{key}"), html.Span(question, className="layer-q")],
                className="layer-head",
            ),
            dcc.Tabs(
                [dcc.Tab(c, label=lab, className="subtab", selected_className="subtab--sel") for lab, c in subtabs],
                className="subtabs",
            ),
        ]
    )


def create_app(b: Bundle) -> Dash:
    from . import layers as LY

    V.WATERMARK = "SYNTHETIC DATA" if b.demo else None
    LY.TABLE = TABLE_STYLE
    app = Dash(
        __name__,
        title="Augur — Monetary Dynamics",
        assets_folder=str(Path(__file__).parent / "assets"),
        suppress_callback_exceptions=True,
    )
    top = [
        (
            "I · Observatory",
            layer(
                "I",
                [
                    ("Instrument Panel", panel_tab(b)),
                    ("Money & Velocity", money_tab(b)),
                    ("Fed Plumbing", plumbing_tab(b)),
                    ("Credit & Curve", credit_tab(b)),
                ],
            ),
        ),
        (
            "II · Exploration",
            layer("II", [("Link Screen", links_tab(b)), ("Lead–Lag Lab", leadlag_tab(b)), ("Event Lab", event_tab(b))]),
        ),
        (
            "III · Arena",
            layer(
                "III",
                [
                    ("Inflation Arena", LY.arena_tab(b, G, card, GRAPH_CFG)),
                    ("Recession Calibration", LY.recession_tab(b, G, card)),
                ],
            ),
        ),
        ("IV · Response Lab", layer("IV", [("Local Projections", LY.response_tab(b, card, GRAPH_CFG))])),
        (
            "Guide",
            html.Div(
                [
                    dcc.Tabs(
                        [
                            dcc.Tab(
                                questions_tab(),
                                label="Research Questions",
                                className="subtab",
                                selected_className="subtab--sel",
                            ),
                            dcc.Tab(
                                card(dcc.Markdown(METHODOLOGY_MD, mathjax=True)),
                                label="Methodology",
                                className="subtab",
                                selected_className="subtab--sel",
                            ),
                            dcc.Tab(
                                LY.ledger_tab(b, card),
                                label="Data Ledger",
                                className="subtab",
                                selected_className="subtab--sel",
                            ),
                        ],
                        className="subtabs",
                    )
                ]
            ),
        ),
    ]
    app.layout = html.Div(
        [
            html.Header(
                [
                    html.Div([html.Span("AUGUR", className="brand"), html.Span("Monetary Dynamics", className="sub")]),
                    html.Div("An instrument of inquiry, not an argument.", className="tagline"),
                ]
            ),
            status_bar(b),
            dcc.Tabs(
                [dcc.Tab(c, label=lab, className="tab", selected_className="tab--sel") for lab, c in top],
                className="tabs",
                parent_className="tabs-wrap",
            ),
            html.Footer(
                "Data: Federal Reserve Bank of St. Louis (FRED/ALFRED) unless marked. Shaded areas: NBER "
                "recessions. Observation is not explanation, prediction is not causation, simulation is not "
                "evidence. For research and education; not investment advice."
            ),
        ],
        className="page",
    )

    us = b.raw.get("USREC")
    LY.register_arena(app, b, us)
    LY.register_response(app, b)

    @app.callback(Output("lag-overlay", "figure"), Input("lag-slider", "value"))
    def _overlay(lag):
        return V.lagged_overlay(
            b.menu["M2 growth (yoy %)"], b.menu["CPI inflation (yoy %)"], lag, us, "M2 growth", "CPI inflation"
        )

    @app.callback(
        Output("ll-ccf", "figure"),
        Output("ll-roll", "figure"),
        Output("ll-thresh", "children"),
        Output("ll-granger", "children"),
        Input("ll-x", "value"),
        Input("ll-y", "value"),
        Input("ll-max", "value"),
        Input("ll-start", "value"),
    )
    def _ll(xn, yn, mx, start):
        return lead_lag_panel(b.menu[xn][start:], b.menu[yn][start:], int(mx), us)

    @app.callback(
        Output("ev-fig", "figure"),
        Output("ev-summary", "children"),
        Input("ev-sig", "value"),
        Input("ev-out", "value"),
        Input("ev-h", "value"),
        Input("ev-kind", "value"),
        Input("ev-rt", "value"),
    )
    def _ev(sn, on, h, kind, rt):
        sig, out = b.menu[sn], b.menu[on]
        fwd = events.forward_change(out, h) if kind == "diff" else calendar_lag(out, -h)
        tab = events.conditional_outcomes(sig, fwd, realtime=(rt == "rt"))
        if tab.empty or sig.dropna().empty:
            # v0.2.6: a valid selection with too little history explains itself instead of failing (HTTP 500).
            n_sig, n_pair = int(sig.count()), int(align.outer([sig, fwd]).dropna().shape[0])
            why = (
                f"{sn} has {n_sig} months; real-time quintiles rank each reading only against at least 120 earlier "
                f"months, so none can be formed. Try 'full-sample (hindsight)' or a longer series."
                if rt == "rt" and n_sig <= 120
                else f"{n_pair} months have both a {sn} reading and a known {h}-month outcome: too few to bucket."
            )
            return go.Figure(), html.P(f"Base rates unavailable: {why}", className="note")
        val, q = events.current_bucket(sig)
        label = f"{on}: {'change over next' if kind == 'diff' else 'level in'} {h}m"
        row = tab.loc[f"Q{q}"] if f"Q{q}" in tab.index else tab.iloc[-1]
        summ = html.P(
            [
                html.B(f"Today: {sn} = {val:.2f} → quintile Q{q}. "),
                f"Historically, from readings in that quintile, the median {('change in' if kind == 'diff' else 'level of')} "
                f"{on} over the next {h} months was {row['median']:.2f} (10th–90th percentile: {row['p10']:.2f} to "
                f"{row['p90']:.2f}), drawn from {row['episodes']} separate episodes. A base rate, not a forecast.",
            ],
            className="lede",
        )
        return V.event_fig(tab, q, label), summ

    return app


def main():
    ap = argparse.ArgumentParser(description="Augur — Monetary Dynamics")
    ap.add_argument("--demo", action="store_true", help="use labeled synthetic data")
    ap.add_argument("--offline", action="store_true", help="use cached data only")
    ap.add_argument("--port", type=int, default=8050)
    ap.add_argument("--debug", action="store_true")
    ap.add_argument("--vintage", choices=["revised", "first"], default="revised")
    ap.add_argument("--allow-revised-fallback", action="store_true")
    a = ap.parse_args()
    mode = "demo" if a.demo else ("cache" if a.offline else "auto")
    from ..data.fred import FirstReleaseMissing

    try:
        b = build(mode, vintage=a.vintage, allow_revised_fallback=a.allow_revised_fallback)
    except FirstReleaseMissing as e:
        raise SystemExit(f"Stopped: {e}") from None
    for k, v in b.errors.items():
        print(f"[augur] unavailable: {k}: {v[:160]}")
    create_app(b).run(debug=a.debug, port=a.port)


if __name__ == "__main__":
    main()
