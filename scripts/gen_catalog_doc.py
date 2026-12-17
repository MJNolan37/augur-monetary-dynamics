"""Regenerate docs/data-provenance.md from the catalog (keeps docs and code in sync)."""

from pathlib import Path

from augur import catalog

HEAD = """# Data provenance

Generated from `src/augur/catalog.py` by `python scripts/gen_catalog_doc.py`. Do not edit by hand.

Publication lag = months between an observation's period-start date and when Augur treats it as
public (conservative). Monthly averages of daily rates are published the next month (lag 1). Daily
and weekly series show lag 0 here; the release calendar times them by date instead (daily: next
business day; weekly: within a week), so a month's last observations are public only the next month. *Revised* = materially revised after first release; eligible for ALFRED
first-release mode. Units are as FRED reports them; `augur validate-catalog` checks them against
FRED's metadata (API key required). **Unverified until that command has been run.**

| ID | Series | Category | Source | Units | Freq | Monthly agg. | Pub. lag (m) | Revised | Notes |
|---|---|---|---|---|---|---|---|---|---|
"""


def main() -> None:
    rows = []
    for s in catalog.CATALOG.values():
        src = "FRED" if s.source == "fred" else "user file (data/external)"
        rows.append(
            f"| `{s.id}` | {s.name} | {s.category} | {src} | {s.units} | {s.freq} | {s.agg} | "
            f"{s.publication_lag} | {'yes' if s.revisable else 'no'} | {s.notes.replace('|', '/')} |"
        )
    out = Path(__file__).resolve().parents[1] / "docs" / "data-provenance.md"
    out.write_text(HEAD + "\n".join(rows) + "\n", encoding="utf-8")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
