"""Render Monte Carlo CSVs into markdown tables (validation/results/mc_summary.md)."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

RES = Path(__file__).resolve().parents[1] / "results"
ORDER = ["legacy_v020", "circular", "prewhiten", "sieve", "phase", "pw_phase", "pw_iaaft"]
DGP_ORDER = ["iid", "ar0.5", "ar0.9", "ar0.97", "yoy", "t3_ar0.9", "break"]


def fmt_ci(r):
    return f"{r['rate']:.3f} [{r['ci_low']:.3f}–{r['ci_high']:.3f}]"


def table(df: pd.DataFrame, kind: str, beta: float | None = None) -> str:
    d = df[df["kind"] == kind]
    if beta is not None:
        d = d[(d["beta"] - beta).abs() < 1e-9]
    d = d.assign(cell=d.apply(fmt_ci, axis=1))
    piv = d.pivot_table(index=["dgp", "n"], columns="method", values="cell", aggfunc="first")
    cols = [c for c in ORDER if c in piv.columns]
    piv = piv[cols].reindex(sorted(piv.index, key=lambda x: (DGP_ORDER.index(x[0]), x[1])))
    head = "| DGP | n | " + " | ".join(cols) + " |\n|---|---|" + "---|" * len(cols)
    lines = [head] + [f"| {i[0]} | {i[1]} | " + " | ".join(str(piv.loc[i, c]) for c in cols) + " |" for i in piv.index]
    return "\n".join(lines)


def main() -> None:
    df = pd.read_csv(RES / "mc_lag_screen.csv")
    out = [
        "# Monte Carlo results (generated)",
        "",
        "Rejection rate [Wilson 95% interval]. Nominal size 0.05. Lag search 0..30, one-sided.",
        "",
        "## Size (independent pairs)",
        "",
        table(df, "size"),
        "",
        "## Power: X leads Y by 12 months, true corr ≈ 0.25",
        "",
        table(df, "power", 0.26),
        "",
        "## Power: X leads Y by 12 months, true corr ≈ 0.40",
        "",
        table(df, "power", 0.44),
        "",
    ]
    inf = RES / "mc_inference_checks.csv"
    if inf.exists():
        ic = pd.read_csv(inf)
        out += [
            "## Other inferential outputs",
            "",
            "| check | process | n | statistic | rate [95% CI] | nominal |",
            "|---|---|---|---|---|---|",
        ]
        out += [
            f"| {r['check']} | {r['dgp']} | {r['n']} | {r['statistic']} | {fmt_ci(r)} | {r['nominal']} |"
            for _, r in ic.iterrows()
        ]
        out += [
            "",
            "For the local-projection rows, 'rate' is the share of bands that *miss* the true zero "
            "(nominal 0.10 for a 90% band).",
        ]
    app = RES / "mc_application_path.csv"
    if app.exists():
        ap = pd.read_csv(app)
        out += [
            "",
            "## Application path (leadlag.peak_significance with dated pandas inputs, n = 300)",
            "",
            "| process | calendar | kind | reps | available | median n | rate [95% CI] |",
            "|---|---|---|---|---|---|---|",
        ]
        for _, r in ap.iterrows():
            rate = "unavailable (by design)" if r["available"] == 0 else fmt_ci(r)
            out.append(
                f"| {r['dgp']} | {r['calendar']} | {r['kind']} | {r['reps']} | {r['availability']:.0%} | "
                f"{r['median_n']:.0f} | {rate} |"
            )
    (RES / "mc_summary.md").write_text("\n".join(out) + "\n")
    print((RES / "mc_summary.md").read_text()[:4000])


if __name__ == "__main__":
    main()
