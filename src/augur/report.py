"""Static, shareable HTML research snapshot (no server needed)."""

from __future__ import annotations

import html
from datetime import UTC, datetime
from pathlib import Path

from . import views as V
from .model import Bundle


def _cell(v, digits: int = 3) -> str:
    """A table cell: numbers rounded, a missing statistic shown as n/a (v0.2.9), never 'nan'."""
    if isinstance(v, float):
        return "n/a" if v != v else str(round(v, digits))
    return str(v)


def build_report(b: Bundle, out: Path, inline_js: bool = False) -> Path:
    d, r, us = b.derived, b.raw, b.raw.get("USREC")
    V.WATERMARK = "SYNTHETIC DATA" if b.demo else None
    figs = []
    if "benchmark" in d:
        figs.append(V.benchmark_fig(d["benchmark"], us, "M2", d.get("benchmark_m4")))
    if "m2_gap" in d:
        figs.append(V.money_vs_trend(r["M2SL"], d["m2_trend"], d["m2_gap"], us))
    figs.append(
        V.lagged_overlay(
            b.menu["M2 growth (yoy %)"], b.menu["CPI inflation (yoy %)"], 18, us, "M2 growth", "CPI inflation"
        )
    )
    if "exchange" in d:
        figs.append(V.exchange_bars(d["exchange"]))
    if "velocity_demand" in b.stats:
        vd = b.stats["velocity_demand"]
        figs.append(V.velocity_fit(d["velocity"], vd["fitted"], us, vd))
    if "net_liq" in d:
        figs.append(V.net_liquidity_fig(d["net_liq"], d["net_liq_contrib"], us))
    if "lending_chain" in d:
        figs.append(V.lending_chain_fig(d["lending_chain"], us))
    if "probit" in b.stats:
        figs.append(V.recession_prob_fig(d["rec_prob"], r["T10Y3M"], us, b.stats["probit"]))

    parts = []
    for i, f in enumerate(figs):
        js = (True if inline_js else "cdn") if i == 0 else False
        parts.append(
            f'<section class="card">{f.to_html(full_html=False, include_plotlyjs=js, config={"displaylogo": False})}</section>'
        )

    rows = "".join(
        f"<tr><td><b>{html.escape(L.name)}</b><br><span class=m>{html.escape(L.hypothesis)}</span></td>"
        f"<td>{L.lag}m</td><td>{_cell(L.corr, 2)}</td><td>{_cell(L.p_fw)}</td><td>{_cell(L.second_half, 2)}</td>"
        f"<td>{_cell(L.recent, 2)}</td>"
        f"<td>{html.escape(L.verdict)}</td></tr>"
        for L in b.links
        if L.n
    )
    arena_html = ""
    try:
        from .arena.backtest import run_arena
        from .arena.scoring import format_p

        res = run_arena(b.arena_inputs, "CPI inflation", 12, "auto", cal=b.calendar, vintage_used=b.vintage_used)
        s = res.summary
        cols = ["rank", "model", "theory", "n", "RMSE vs naive", "CRPS", "80% coverage", "DM p (Holm)"]
        body = "".join(
            "<tr>"
            + "".join(
                f"<td>{html.escape(str(format_p(v)) if c.startswith('DM p') else _cell(v))}</td>"
                for c, v in zip(cols, row, strict=True)
            )
            + "</tr>"
            for row in s[cols].itertuples(index=False)
        )
        arena_html = (
            '<section class="card"><h3>Arena: CPI inflation 12 months ahead, head-to-head on one common sample</h3><table><tr>'
            + "".join(f"<th>{c}</th>" for c in cols)
            + f"</tr>{body}</table><p class=m>{html.escape(' '.join(res.notes))} Release-calendar information sets. "
            "Prediction is not causation; ranking is not truth.</p></section>"
        )
    except Exception as e:  # report still renders without the arena
        arena_html = f"<p class=m>Arena unavailable: {html.escape(str(e))}</p>"
    banner = (
        '<div class="demo">DEMO: synthetic data with a planted structure. Not real economic data.</div>'
        if b.demo
        else ""
    )
    stamp = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    doc = f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Augur snapshot {stamp}</title>
<style>body{{background:#0f1114;color:#e9e9e6;font-family:Inter,-apple-system,Segoe UI,Roboto,sans-serif;margin:0}}
main{{max-width:1200px;margin:0 auto;padding:24px}}h1{{font-family:Georgia,serif;letter-spacing:.2em;color:#d28e05;margin:0}}
.card{{background:#1b1e24;border:1px solid #2a2e36;border-radius:10px;padding:10px;margin:14px 0}}
.demo{{background:#d28e05;color:#1b1300;padding:8px 12px;border-radius:6px;font-weight:600;margin:10px 0}}
table{{width:100%;border-collapse:collapse;font-size:13px}}td,th{{padding:7px;border-bottom:1px solid #2a2e36;text-align:left;vertical-align:top}}
.m{{color:#9a9ca3;font-size:12px}}</style></head><body><main>
<h1>AUGUR</h1><div class=m>Monetary Dynamics · research snapshot · generated {stamp}</div>{banner}
<section class="card"><h3>Link strength across the transmission chain</h3><table>
<tr><th>Link</th><th>Lead</th><th>Corr</th><th>Family-wise p</th><th>2nd half</th><th>Last 10y</th><th>Verdict</th></tr>{rows}</table>
<p class=m>Associations, not causal estimates. p corrects for the lag search. Data: {html.escape(b.provenance)}.</p></section>
{arena_html}
{"".join(parts)}</main></body></html>"""
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(doc, encoding="utf-8")
    return out
