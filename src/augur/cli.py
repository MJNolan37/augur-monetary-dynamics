"""augur command line.

augur refresh              fetch every catalog series from FRED into the cache
augur validate-catalog     compare catalog units/frequency with FRED metadata (needs FRED_API_KEY)
augur report [--demo]      write a static HTML snapshot to reports/
augur app [--demo]         launch the dashboard
augur arena [--demo]       print the out-of-sample forecasting scoreboard
"""

from __future__ import annotations

import argparse
import sys
from datetime import date

from . import catalog


def _refresh(a):
    from .data.fred import DataStore, api_key

    print(f"Transport: {'FRED API (key from env)' if api_key() else 'keyless fredgraph CSV'}")
    st = DataStore(mode="live")
    for sid, msg in st.refresh_all().items():
        print(f"  {sid:<12} {msg}")
    if a.vintages:
        if not api_key():
            sys.exit("--vintages needs FRED_API_KEY (ALFRED first-release data is API-only).")
        print("\nALFRED first-release vintages:")
        for sid, msg in st.refresh_first_release().items():
            print(f"  {sid:<12} {msg}")


def _validate(a):
    from .data.fred import FredClient

    c = FredClient()
    if not c.key:
        sys.exit("validate-catalog needs FRED_API_KEY (free at fred.stlouisfed.org). Put it in .env.")
    bad = 0
    for sid, s in catalog.CATALOG.items():
        m = c.metadata(sid)
        units_ok = s.units.lower() == m["units"].lower()
        freq_ok = s.freq == m["frequency_short"][0]
        flag = "ok " if units_ok and freq_ok else "!! "
        bad += flag == "!! "
        print(f"{flag}{sid:<10} catalog: {s.units} [{s.freq}]   FRED: {m['units']} [{m['frequency_short']}]")
    print(f"\n{bad} mismatch(es)." if bad else "\nCatalog agrees with FRED metadata.")


def _report(a):
    from .model import build
    from .report import build_report

    b = build("demo" if a.demo else "auto")
    out = build_report(b, a.out or f"reports/augur_{'demo_' if a.demo else ''}{date.today()}.html", a.inline_js)
    print(f"Wrote {out}")


def _build_or_explain(fn):
    from .data.fred import FirstReleaseMissing

    try:
        return fn()
    except FirstReleaseMissing as e:
        sys.exit(f"Stopped: {e}")


def _http_summary(log: list[dict]) -> dict:
    from email.utils import parsedate_to_datetime

    dates = []
    for e in log:
        try:
            dates.append(parsedate_to_datetime(e["date"]))
        except (TypeError, ValueError):
            pass
    return {
        "requests": len(log),
        "hosts": sorted({e["host"] for e in log if e.get("host")}),
        "non_200": sum(e.get("status") != 200 for e in log),
        "first_server_date": min(dates).isoformat() if dates else None,
        "last_server_date": max(dates).isoformat() if dates else None,
    }


def _verify_live(a):
    """Gate 4: live integration evidence. Never uses mocks; NOT RUN is reported as NOT RUN."""
    import json
    import platform
    from datetime import UTC, datetime
    from pathlib import Path

    import pandas as pd

    from .data.fred import FredClient, api_key
    from .live_evidence import assess, release_identity, verdict_from_checks
    from .release_calendar import KNOWN_RELEASES

    key = api_key()
    c = FredClient()
    out = {
        "started_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "transport": "fred-api" if key else "fredgraph-csv",
        "python": platform.python_version(),
        "checks": [],
    }

    def rec(check, status, detail=""):
        out["checks"].append({"check": check, "status": status, "detail": str(detail)[:300]})
        print(f"{status:8s} {check}  {detail}"[:200])

    reachable = True
    for sid, meta in catalog.CATALOG.items():
        if meta.source != "fred":
            continue
        if not reachable:
            rec(f"fetch {sid}", "NOT RUN", "network unavailable")
            continue
        try:
            r = c.fetch(sid)
            rec(f"fetch {sid}", "PASS", f"n={r.series.size} last={r.series.index.max().date()} via {r.source}")
        except Exception as e:  # first failure decides whether the network is reachable at all
            reachable = False
            rec(f"fetch {sid}", "NOT RUN", f"network unavailable: {e}")
    if reachable and "CPIAUCSL" in catalog.CATALOG:
        try:
            cpi = c.fetch("CPIAUCSL").series
            missing = pd.Timestamp("2025-10-01") not in cpi.index
            rec("CPIAUCSL October 2025 absent (BLS published none)", "PASS" if missing else "FAIL")
        except Exception as e:
            rec("CPIAUCSL October 2025 absent", "NOT RUN", e)
    if not key:
        rec("catalog units vs FRED metadata", "NOT RUN", "needs FRED_API_KEY")
        rec("ALFRED first-release retrieval", "NOT RUN", "needs FRED_API_KEY")
        rec("release-calendar cross-check vs ALFRED", "NOT RUN", "needs FRED_API_KEY")
    elif reachable:
        bad = []
        for sid, meta in catalog.CATALOG.items():
            if meta.source == "fred":
                m = c.metadata(sid)
                if meta.units.lower() != m["units"].lower() or meta.freq != m["frequency_short"][0]:
                    bad.append(f"{sid}: {meta.units}/{meta.freq} vs {m['units']}/{m['frequency_short']}")
        rec("catalog units vs FRED metadata", "PASS" if not bad else "FAIL", "; ".join(bad))
        # Exception dates are checked through the production path: ALFRED → refresh → parquet cache →
        # a fresh DataStore → release dates. A failure anywhere in that chain is a FAIL, never a skip.
        import tempfile

        from .data.fred import DataStore

        with tempfile.TemporaryDirectory() as tmp:
            st = DataStore(tmp, mode="cache")
            st._client = c
            fetched = st.refresh_first_release(ids=list(KNOWN_RELEASES))
            reread = DataStore(tmp, mode="cache", vintage="first")
            for sid, table in KNOWN_RELEASES.items():
                status = fetched.get(sid, "ERR not refreshed (series is not revisable FRED data in the catalog)")
                if not status.startswith("ok"):
                    rec(f"ALFRED {sid}", "FAIL", status)
                    continue
                try:
                    rt = reread.release_dates(sid)
                except Exception as e:
                    rec(f"ALFRED {sid} cache round trip", "FAIL", e)
                    continue
                if rt is None or rt.empty:
                    rec(f"ALFRED {sid}", "FAIL", "no release dates survived the cache round trip")
                    continue
                for obs, (rel, _src) in table.items():
                    o = pd.Timestamp(obs)
                    if o not in rt.index:
                        rec(f"calendar {sid} {obs}", "FAIL", "no ALFRED release date for this observation")
                        continue
                    got = rt[o]
                    # Exact day (v0.2.5): documented exceptions are agency release dates, and a month-level
                    # comparison could not tell December 1 from December 23.
                    days = (got.normalize() - pd.Timestamp(rel)).days
                    rec(
                        f"calendar {sid} {obs}",
                        "PASS" if days == 0 else "FAIL",
                        f"documented {rel}; ALFRED first vintage {got.date()} ({days:+d} days)",
                    )
    out["gate"] = verdict_from_checks(out["checks"])  # what the checks say
    out["release"] = release_identity()
    out["http"] = _http_summary(c.http_log)
    out["assessment"] = dict(zip(("gate4", "reasons"), assess(out), strict=True))  # what Gate 4 will conclude
    dest = Path(a.out)
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "live_integration.json").write_text(json.dumps(out, indent=2))
    print(
        f"\nChecks: {out['gate']} · Gate 4 assessment: {out['assessment']['gate4']}  → {dest / 'live_integration.json'}"
    )
    for reason in out["assessment"]["reasons"]:
        print(f"  - {reason}")
    # Exit status lets automation tell the outcomes apart: 0 PASS, 1 FAIL, 2 NOT RUN.
    if out["gate"] != "PASS":
        sys.exit(1 if out["gate"] == "FAIL" else 2)


def _arena(a):
    from .arena.backtest import run_arena
    from .model import build

    b = _build_or_explain(
        lambda: build(
            "demo" if a.demo else "auto", vintage=a.vintage, n_perm=0, allow_revised_fallback=a.allow_revised_fallback
        )
    )
    from .arena.backtest import ArenaUnavailable

    try:
        r = _arena_run(b, a, run_arena)
    except ArenaUnavailable as e:
        sys.exit(f"Stopped: {e}")
    _arena_print(a, b, r)


def _arena_run(b, a, run_arena):
    return run_arena(
        b.arena_inputs,
        a.target,
        a.h,
        "auto" if a.start == "auto" else f"{a.start}-01-01",
        cal=b.calendar,
        vintage_used=b.vintage_used,
    )


def _arena_print(a, b, r):
    from .arena.scoring import format_p

    print(f"Arena · {a.target} · h={a.h} · OOS from {a.start} · data: {b.provenance}\n")
    for note in r.notes:
        print(note)
    cols = ["rank", "model", "theory", "n", "RMSE vs naive", "CRPS", "80% coverage", "DM p vs naive", "DM p (Holm)"]
    print("\nHead-to-head ranking (identical origins for every model):")
    table = r.summary[cols].round(3)
    for c in ("DM p vs naive", "DM p (Holm)"):  # n/a, never NaN or 0; "<0.001", never 0.0 (R7-01)
        table[c] = r.summary[c].map(format_p).astype(object)
    print(table.to_string(index=False))
    if not r.excluded.empty:
        print("\nNot ranked:")
        print(r.excluded.to_string(index=False))
    if not r.timing.empty:
        print(
            "\nRelease-date coverage of the inputs (training = before the first evaluation origin; "
            "evaluation = from its lookback to the end):"
        )
        cols = [
            "series",
            "values",
            "training: rule-based",
            "evaluation: ALFRED",
            "evaluation: exceptions",
            "evaluation: rule-based",
            "release-date status",
            "growth basis",
            "real-time inputs",
        ]
        print(r.timing[cols].round(2).to_string(index=False))
    if a.out:
        r.forecasts.to_csv(a.out, index=False)
        print(f"\nForecasts written to {a.out}")


def _app(a):
    from .app.app import create_app
    from .model import build

    b = _build_or_explain(
        lambda: build(
            "demo" if a.demo else ("cache" if a.offline else "auto"),
            vintage=a.vintage,
            allow_revised_fallback=a.allow_revised_fallback,
        )
    )
    for k, v in b.errors.items():
        print(f"[augur] unavailable: {k}: {v[:160]}")
    create_app(b).run(port=a.port, debug=a.debug)


def main(argv=None):
    p = argparse.ArgumentParser(prog="augur", description="Augur — Monetary Dynamics")
    sub = p.add_subparsers(dest="cmd", required=True)
    rf = sub.add_parser("refresh")
    rf.add_argument("--vintages", action="store_true", help="also fetch ALFRED first-release data (needs key)")
    rf.set_defaults(fn=_refresh)
    sub.add_parser("validate-catalog").set_defaults(fn=_validate)
    r = sub.add_parser("report")
    r.add_argument("--demo", action="store_true")
    r.add_argument("--out")
    r.add_argument("--inline-js", action="store_true", help="embed plotly.js so the file works offline")
    r.set_defaults(fn=_report)
    ap = sub.add_parser("app")
    ap.add_argument("--demo", action="store_true")
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--port", type=int, default=8050)
    ap.add_argument("--debug", action="store_true")
    ap.add_argument("--vintage", choices=["revised", "first"], default="revised")
    ap.add_argument(
        "--allow-revised-fallback",
        action="store_true",
        help="with --vintage first: explicitly accept revised values where first-release data is missing",
    )
    ap.set_defaults(fn=_app)
    vl = sub.add_parser("verify-live", help="gate 4: live FRED/ALFRED integration evidence (no mocks)")
    vl.add_argument("--out", default="validation/results")
    vl.set_defaults(fn=_verify_live)
    ar = sub.add_parser("arena", help="run the forecasting arena and print the scoreboard")
    ar.add_argument("--demo", action="store_true")
    ar.add_argument(
        "--target", default="CPI inflation", choices=["CPI inflation", "Core PCE inflation", "PCE inflation"]
    )
    ar.add_argument("--h", type=int, default=12)
    ar.add_argument("--start", default="auto", help="'auto' (every model ranked) or a year")
    ar.add_argument("--vintage", choices=["revised", "first"], default="revised")
    ar.add_argument(
        "--allow-revised-fallback",
        action="store_true",
        help="with --vintage first: explicitly accept revised values where first-release data is missing",
    )
    ar.add_argument("--out", help="write all forecasts to this CSV")
    ar.set_defaults(fn=_arena)
    a = p.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
