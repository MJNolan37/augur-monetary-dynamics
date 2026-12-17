"""Narrative content: research questions and the methodology page."""

from pathlib import Path

QUESTIONS = [
    dict(
        tag="Money",
        title="The 2022–23 M2 contraction puzzle",
        body="M2 shrank year over year for the first time since the 1930s, and the widely expected recession "
        "didn't follow (as of the data). One candidate explanation: growth turned negative while the "
        "*level* of money was still well above its pre-2020 trend. Did the overhang have to be absorbed "
        "before contraction could bite? How long did it take to close?",
        where="Money & Velocity → money overhang; Event Lab with the M2 gap as signal.",
    ),
    dict(
        tag="Inflation",
        title="Is the money–inflation link a threshold effect?",
        body="Money growth tracked inflation in the 1970s and in 2021, and barely at all from 1995 to 2019. "
        "One hypothesis: the link is weak inside a normal range of money growth and strong at the extremes. "
        "If so, a full-sample correlation understates it in some eras and overstates it in others.",
        where="Lead–Lag Lab → regime check (high vs middle bucket slopes) and rolling link strength.",
    ),
    dict(
        tag="Velocity",
        title="Is velocity a residual or a demand curve?",
        body="Monetarist forecasts fail when velocity moves. But if velocity rises with the opportunity cost of "
        "holding money (T-bill yield vs deposit rates), it is partly predictable. Does the fit hold in "
        "first differences, not just in trending levels?",
        where="Money & Velocity → velocity as money demand.",
    ),
    dict(
        tag="Lending",
        title="The bank-lending channel, link by link",
        body="Banks borrow short and lend long, so the curve's slope is a proxy for their lending margin. "
        "A flat or inverted curve should tighten standards and slow lending. Which link carries the signal: "
        "curve → standards, or standards → loans? And did it hold through 2022–24?",
        where="Credit & Curve → lending chain; Instrument Panel → link strength.",
    ),
    dict(
        tag="Plumbing",
        title="Balance sheet or policy rate?",
        body="During QT, the balance sheet shrank while ON RRP drained, which partly offset the hit to reserves. "
        "Did net liquidity or the fed funds rate better track financial conditions and equities? "
        "Or is net liquidity a coincident narrative variable rather than a leading one?",
        where="Fed Plumbing → z-score comparison; Lead–Lag Lab with net liquidity growth vs S&P 500 or NFCI.",
    ),
    dict(
        tag="Curve",
        title="Has inversion stopped working, or is the lag longer?",
        body="The 2022–24 inversion was among the longest on record. If no recession follows, is it a broken "
        "signal, a longer lag (rate-locked borrowers, termed-out corporate debt), or a different transmission "
        "channel (fiscal deficits offsetting tighter credit)?",
        where="Credit & Curve → inversion episodes and the probit's track record.",
    ),
    dict(
        tag="Arena",
        title="Under what conditions does each theory win?",
        body="Monetarist signals may only earn their keep when money growth is extreme; Phillips-curve slack may "
        "matter only in tight labor markets. Do forecast rankings flip across real-time regimes, and is any "
        "theory robustly better than 'inflation persists'?",
        where="Arena → regime heatmap and rolling RMSE ratios.",
    ),
    dict(
        tag="Method",
        title="Would the signal have worked in real time?",
        body="GDP, M2 and NBER dates are revised, and recession dates arrive late. Augur already enforces "
        "publication lags and NBER dating lags; first-release (ALFRED) mode removes most of the revision "
        "advantage. How much of each model's edge survives?",
        where="`augur refresh --vintages`, then the Arena with `--vintage first`; compare scoreboards.",
    ),
]

METHODOLOGY_MD = (Path(__file__).parent / "methodology.md").read_text(encoding="utf-8")
