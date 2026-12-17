"""Layer III (Arena), Layer IV (Response Lab) and the Data Ledger."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
from dash import Input, Output, dash_table, dcc, html

from .. import align, catalog
from .. import views_arena as VA
from ..arena.backtest import REGIME_INPUTS, REGIME_MIN, ArenaUnavailable, recession_backtest, regime_flags, run_arena
from ..arena.models import MODELS, TARGETS, build_features
from ..arena.scoring import format_p
from ..causal.localproj import local_projection, make_shock

TABLE = None  # set by app.py (shared style)


def _tbl(df: pd.DataFrame, **kw):
    return dash_table.DataTable(
        df.to_dict("records"), [{"name": c, "id": c} for c in df.columns], style_as_list_view=True, **TABLE, **kw
    )


# ------------------------------------------------------------------------------------ Arena
def arena_tab(b, G, card, GRAPH_CFG):
    targets = [t for t, sid in TARGETS.items() if sid in b.raw]
    return html.Div(
        [
            html.P(
                [
                    "Every model forecasts inflation h months ahead from data as of each forecast date, and is "
                    "scored against a naive 'inflation persists' benchmark on the same months. By default the values "
                    "are latest revised and release timing follows an approximate calendar, so this is a "
                    "pseudo-real-time test; the release-date coverage table shows exactly what is verified. ",
                    html.B("Out-of-sample prediction is not causation"),
                    ", and model weights are not the probability that a theory is true.",
                ],
                className="lede",
            ),
            card(
                [
                    html.Div(
                        [
                            html.Div(
                                [
                                    html.Label("Target"),
                                    dcc.Dropdown(targets, targets[0], id="ar-target", clearable=False, className="dd"),
                                ]
                            ),
                            html.Div(
                                [
                                    html.Label("Horizon (months)"),
                                    dcc.RadioItems([6, 12, 24], 12, id="ar-h", inline=True),
                                ]
                            ),
                            html.Div(
                                [
                                    html.Label("Out-of-sample period starts"),
                                    dcc.Dropdown(
                                        [{"label": "auto: every model ranked", "value": "auto"}]
                                        + [{"label": y, "value": y} for y in ["1985", "1995", "2005"]],
                                        "auto",
                                        id="ar-start",
                                        clearable=False,
                                        className="dd",
                                    ),
                                ]
                            ),
                            html.Div(
                                [
                                    html.Label("Inspect model"),
                                    dcc.Dropdown([], None, id="ar-model", clearable=False, className="dd"),
                                ]
                            ),
                        ],
                        className="controls",
                    )
                ]
            ),
            card(
                [
                    html.H3("Head-to-head ranking: one common sample, one target, one horizon"),
                    html.Div(id="ar-notes", className="muted small"),
                    html.Div(id="ar-score"),
                    html.P(
                        "Every ranked model is scored on the identical forecast origins. RMSE vs naive < 1 = more "
                        "accurate than naive. CRPS scores the whole forecast distribution (lower is better). "
                        "DM p = Diebold–Mariano test of equal squared-error accuracy vs naive (HAC, HLN-corrected); "
                        "'Holm' adjusts for testing several models at once. Use the Holm column for claims: by Monte Carlo, "
                        "this DM test rejects ~7% of equally accurate pairs at nominal 5% with overlapping 12-month errors.",
                        className="muted small",
                    ),
                    html.Div(id="ar-excluded"),
                    html.Div(id="ar-timing"),
                    html.Details(
                        [
                            html.Summary("Each model on its own maximum history (diagnostic, not a ranking)"),
                            html.P(
                                "Rows cover different periods and are not comparable with each other; each is paired "
                                "with the naive forecast on its own origins only.",
                                className="muted small",
                            ),
                            html.Div(id="ar-individual"),
                        ]
                    ),
                ]
            ),
            card(dcc.Graph(id="ar-regime", config=GRAPH_CFG)),
            card(dcc.Graph(id="ar-rolling", config=GRAPH_CFG)),
            html.Div(
                [card(dcc.Graph(id="ar-fc", config=GRAPH_CFG)), card(dcc.Graph(id="ar-pit", config=GRAPH_CFG))],
                className="two",
            ),
            card(dcc.Graph(id="ar-weights", config=GRAPH_CFG)),
            card(
                [
                    html.H3("Model roster (fixed before results were viewed)"),
                    _tbl(
                        pd.DataFrame(
                            [
                                {
                                    "model": m.name,
                                    "theory": m.theory,
                                    "signals": ", ".join(m.features) or "—",
                                    "idea": m.blurb,
                                }
                                for m in MODELS
                            ]
                        ),
                        style_cell_conditional=[
                            {"if": {"column_id": "idea"}, "textAlign": "left", "whiteSpace": "normal"}
                        ],
                    ),
                ]
            ),
        ]
    )


def recession_tab(b, G, card):
    if "T10Y3M" not in b.raw or "USREC" not in b.raw:
        return html.P("Needs T10Y3M and USREC.")
    rb = recession_backtest(b.raw["T10Y3M"], b.raw["USREC"], cal=b.display_calendar)
    if rb["forecasts"].empty:
        return html.P("Not enough history for an out-of-sample recession test.")
    b.stats["recession_oos"] = rb
    rel = rb["reliability"].reset_index()
    rel["bin"] = rel["bin"].astype(str)
    return html.Div(
        [
            html.P(
                "The yield-curve probit re-estimated every January using only recession dates knowable at the "
                "time: at least 12 months old and covered by an NBER turning-point announcement made by then "
                "(announcement dates from the NBER Business Cycle Dating Committee). Scored with the Brier score "
                "against a climatology forecast (the base rate known at the time).",
                className="lede",
            ),
            card(G(VA.reliability_fig(rb["reliability"], rb))),
            card([html.H3("Reliability table"), _tbl(rel.round(3))]),
        ]
    )


def _timing_block(timing: pd.DataFrame):
    if timing is None or timing.empty:
        return html.Div()
    tv = timing.copy()
    for c in ("training: rule-based", "evaluation: ALFRED", "evaluation: exceptions", "evaluation: rule-based"):
        tv[c] = tv[c].map(lambda v: "—" if pd.isna(v) else f"{v * 100:.0f}%")
    lead = ["series", "values", "release-date status", "growth basis", "real-time inputs"]  # verdict first
    tv = tv[lead + [c for c in tv.columns if c not in lead]]
    return html.Div(
        [
            html.H3("Release-date coverage of the inputs ranked here"),
            html.P(
                "For the displayed slices only. Training = observations before the first evaluation origin; "
                "evaluation = from each input's lookback to the end. Shares give where each observation's release "
                "date comes from: ALFRED (exact), a documented agency exception, or a rule that assumes a normal "
                "schedule (unverified). 'Values' shows latest revised or first-release numbers: revised values "
                "flatter history. A composite (e.g. BUSLOANS+CONSUMER) is available only once its latest input is out. "
                "'Growth basis': first-release growth uses the year-earlier level from the same vintage; where none "
                "exists the growth is unavailable rather than computed across vintages. 'Real-time inputs' is yes "
                "only when dates, values and growth are what an analyst could have had.",
                className="muted small",
            ),
            _tbl(
                tv,
                style_table={"overflowX": "auto"},
                style_cell_conditional=[
                    {"if": {"column_id": c}, "textAlign": "left"}
                    for c in ("series", "name", "values", "release-date status", "growth basis", "real-time inputs")
                ],
                style_data_conditional=[
                    {
                        "if": {"filter_query": '{real-time inputs} != "yes"', "column_id": "real-time inputs"},
                        "color": "#f0bf55",
                    }
                ],
            ),
        ]
    )


def register_arena(app, b, usrec):
    names = {m.key: m.name for m in MODELS} | {"ensemble": "Equal-weight ensemble"}

    @lru_cache(maxsize=16)
    def _run(target, h, start):
        return run_arena(
            b.arena_inputs,
            target,
            int(h),
            "auto" if start == "auto" else f"{start}-01-01",
            cal=b.calendar,
            vintage_used=b.vintage_used,
        )

    @app.callback(
        Output("ar-score", "children"),
        Output("ar-regime", "figure"),
        Output("ar-rolling", "figure"),
        Output("ar-weights", "figure"),
        Output("ar-model", "options"),
        Output("ar-model", "value"),
        Output("ar-notes", "children"),
        Output("ar-excluded", "children"),
        Output("ar-individual", "children"),
        Output("ar-timing", "children"),
        Input("ar-target", "value"),
        Input("ar-h", "value"),
        Input("ar-start", "value"),
    )
    def _score(target, h, start):
        try:
            r = _run(target, h, start)
        except ArenaUnavailable as e:
            empty = go.Figure()
            msg = html.P(str(e), className="note")
            return msg, empty, empty, empty, [], None, msg, html.Div(), html.Div(), html.Div()
        s = r.summary.copy()
        top = [k for k in s["key"] if k not in ("naive",)][:4]
        disp = s.drop(columns=["key", "first", "last", "DM status"])
        disp = disp.round(
            {
                "RMSE": 2,
                "RMSE vs naive": 3,
                "CRPS": 3,
                "log score": 2,
                "80% coverage": 2,
                "DM p vs naive": 3,
                "DM p (Holm)": 3,
            }
        )
        for c in ("DM p vs naive", "DM p (Holm)"):  # "n/a", never blank; "<0.001", never 0 (R7-01)
            disp[c] = s[c].map(format_p).astype(object)
        ind = r.individual.copy()
        ind["first"], ind["last"] = ind["first"].dt.strftime("%Y-%m"), ind["last"].dt.strftime("%Y-%m")
        ind = ind.round(3)
        exc = html.Div()
        if not r.excluded.empty:
            ex = r.excluded.copy()
            ex["first forecast"] = pd.to_datetime(ex["first forecast"]).dt.strftime("%Y-%m")
            exc = html.Div([html.H3("Not ranked (insufficient coverage of the window)"), _tbl(ex)])
        opts = [{"label": names.get(k, k), "value": k} for k in s["key"]]
        style = [
            {"if": {"filter_query": "{RMSE vs naive} < 1", "column_id": "RMSE vs naive"}, "color": "#6fd77f"},
            {"if": {"filter_query": "{RMSE vs naive} > 1", "column_id": "RMSE vs naive"}, "color": "#f08a8a"},
        ]
        return (
            _tbl(disp, style_data_conditional=style),
            VA.regime_heatmap(r.regimes, REGIME_MIN),
            VA.rolling_ratio_fig(r.rolling, names, usrec, top),
            VA.weights_fig(r.weights, names),
            opts,
            top[0] if top else "naive",
            " ".join(r.notes),
            exc,
            _tbl(ind),
            _timing_block(r.timing),
        )

    @app.callback(
        Output("ar-fc", "figure"),
        Output("ar-pit", "figure"),
        Input("ar-target", "value"),
        Input("ar-h", "value"),
        Input("ar-start", "value"),
        Input("ar-model", "value"),
    )
    def _detail(target, h, start, key):
        try:
            _run(target, h, start)
        except ArenaUnavailable:
            return go.Figure(), go.Figure()
        r = _run(target, h, start)
        key = key or "naive"
        return VA.forecast_fig(r.forecasts, key, names.get(key, key), usrec, int(h)), VA.pit_fig(r.forecasts, key)


# ------------------------------------------------------------------------------- Response Lab
def response_tab(b, card, GRAPH_CFG):
    opts = list(b.menu)
    ext = sorted(p.stem for p in (Path.cwd() / "data" / "external").glob("SHOCK_*.csv"))
    shock_opts = [
        {"label": " raw change in X (associational)", "value": "raw"},
        {"label": " recursive innovation (timing assumption)", "value": "recursive"},
    ]
    shock_opts += [{"label": f" external: {e}", "value": f"ext:{e}"} for e in ext]
    return html.Div(
        [
            html.P(
                [
                    "Local projections trace how Y evolves after a shock to X. ",
                    html.B("Whether that is a causal effect depends entirely on how the shock is identified"),
                    ", and every chart says which level applies. Raw changes are associations. Recursive innovations "
                    "assume Y cannot move X within the month. External shocks (data/external/SHOCK_*.csv, e.g. "
                    "high-frequency policy surprises) are only as credible as their source.",
                ],
                className="lede",
            ),
            card(
                [
                    html.Div(
                        [
                            html.Div(
                                [
                                    html.Label("Shock variable (X)"),
                                    dcc.Dropdown(opts, "M2 growth (yoy %)", id="lp-x", clearable=False, className="dd"),
                                ]
                            ),
                            html.Div(
                                [
                                    html.Label("Response (Y)"),
                                    dcc.Dropdown(
                                        opts, "CPI inflation (yoy %)", id="lp-y", clearable=False, className="dd"
                                    ),
                                ]
                            ),
                            html.Div(
                                [html.Label("Shock definition"), dcc.RadioItems(shock_opts, "recursive", id="lp-kind")]
                            ),
                            html.Div(
                                [
                                    html.Label("State dependence (known at t)"),
                                    dcc.Dropdown(
                                        [
                                            "none",
                                            "High inflation (>3%)",
                                            "Money growth: top tercile (real-time)",
                                            "Curve inverted",
                                        ],
                                        "none",
                                        id="lp-state",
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
            card(dcc.Graph(id="lp-fig", config=GRAPH_CFG)),
            html.P(id="lp-note", className="muted small"),
        ]
    )


def register_response(app, b):
    flags_cache = {}

    def flags():
        if "f" not in flags_cache:
            F = build_features(b.raw, b.display_calendar)
            flags_cache["f"] = regime_flags(F, "pi_cpi") if "pi_cpi" in F else pd.DataFrame()
        return flags_cache["f"]

    @app.callback(
        Output("lp-fig", "figure"),
        Output("lp-note", "children"),
        Input("lp-x", "value"),
        Input("lp-y", "value"),
        Input("lp-kind", "value"),
        Input("lp-state", "value"),
    )
    def _lp(xn, yn, kind, state):
        if xn not in b.menu or yn not in b.menu:  # v0.2.10: an unknown series is explained, not an HTTP 500
            missing = ", ".join(repr(n) for n in (xn, yn) if n not in b.menu)
            return go.Figure(), html.P(f"Response estimate unavailable: {missing} is not loaded.", className="note")
        x, y = b.menu[xn], b.menu[yn]
        idx = align.union(x.index, y.index)
        x, y = x.reindex(idx), y.reindex(idx)
        if kind.startswith("ext:"):
            df = pd.read_csv(Path.cwd() / "data" / "external" / f"{kind[4:]}.csv")
            ext = pd.Series(df.iloc[:, 1].values, index=pd.to_datetime(df.iloc[:, 0])).resample("MS").sum()
            shock, ident = make_shock(x, y, "external", external=ext), "external"
        else:
            shock, ident = make_shock(x, y, kind), kind
        st = None
        if state != "none":
            fl = flags()
            # v0.2.10 (R8-03): a requested state must be identifiable; never fall back to the pooled estimate.
            if state not in fl or not fl[state].notna().any():
                return go.Figure(), html.P(
                    f"State-dependent response unavailable: '{state}' cannot be identified in this data "
                    f"({REGIME_INPUTS.get(state, 'its input')} is not loaded or has no observations). "
                    "Choose 'none' for the pooled response.",
                    className="note",
                )
            st = fl[state].reindex(idx)  # unknown state stays NaN: those months leave the projection (R7-05)
        try:
            res = local_projection(y, shock.reindex(idx), 36, state=st, identification=ident)
        except ValueError as e:  # too little overlapping history: explain, don't fail (v0.2.6)
            both = int(align.outer([x, y]).dropna().shape[0])
            return go.Figure(), html.P(
                f"Response estimate {e} ({both} months with both {xn} and {yn}).", className="note"
            )
        n0 = f"n at h=0: {int(res.irf['n'].iloc[0])}."
        if st is not None:  # state support, and what cannot be estimated (R8-02)
            n0 += (
                f" At h=0, {int(res.irf['n_on'].iloc[0])} in the state and {int(res.irf['n_off'].iloc[0])} outside it."
            )
            for col, why in res.unavailable.items():
                n0 += f" {state}: {'yes' if col == 'shock_on' else 'no'} — {why}."
        note = (
            f"Shock = {('one unit of ' + xn) if kind != 'recursive' else 'one-unit innovation in ' + xn} "
            f"(1 sd ≈ {res.shock_sd:.2f}). Controls: 12 lags of ΔY and of the shock. "
            f"{n0} {res.description}"
        )
        return VA.irf_fig(res.irf, yn, xn, res.identification, None if st is None else state, res.unavailable), note


# --------------------------------------------------------------------------------- Ledger
def _release_tier(b, sid: str) -> str:
    from ..release_calendar import KNOWN_RELEASES

    if sid in getattr(b.calendar, "first_release_dates", {}):
        return "ALFRED first release (exact)"
    n = len(KNOWN_RELEASES.get(sid, {}))
    return f"rule + {n} documented exceptions" if n else "rule"


def ledger_tab(b, card):
    from ..data.fred import active_manifest

    act = active_manifest(b.manifest if isinstance(b.manifest, dict) else {}, b.vintage_used, list(catalog.CATALOG))
    rows = []
    for sid, s in catalog.CATALOG.items():
        m = act.get(sid, {})
        series = b.raw.get(sid)
        rows.append(
            {
                "series": sid,
                "name": s.name,
                "source": (
                    "not loaded"
                    if series is None
                    else "synthetic"
                    if b.demo
                    else "user file"
                    if s.source == "external"
                    else (m.get("source") or "—")
                ),
                "units": s.units,
                "freq": s.freq,
                "pub. lag (m)": s.publication_lag,
                "release dates": _release_tier(b, sid),
                "revised?": "yes" if s.revisable else "no",
                "Arena vintage": b.vintage_used.get(sid, "revised (latest)") if s.revisable and not b.demo else "—",
                "first": str(series.index.min().date()) if series is not None else "missing",
                "last": str(series.index.max().date()) if series is not None else "missing",
                "fetched (UTC)": (m.get("fetched_at") or "—")[:16],
            }
        )
    df = pd.DataFrame(rows)
    return html.Div(
        [
            html.P(
                "Where every number comes from. Release dates (rule-based lags, documented agency exceptions, or exact "
                "ALFRED first-release dates) drive the Arena's information sets. "
                "'Revised?' marks series that are materially revised after release: on revised data, "
                "historical signals look better than they did in real time.",
                className="lede",
            ),
            card(
                _tbl(
                    df,
                    page_size=40,
                    style_table={"overflowX": "auto"},
                    sort_action="native",
                    style_cell_conditional=[
                        {"if": {"column_id": c}, "textAlign": "left"}
                        for c in ("series", "name", "units", "Arena vintage")
                    ],
                )
            ),
        ]
    )
