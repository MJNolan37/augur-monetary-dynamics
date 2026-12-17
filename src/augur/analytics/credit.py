"""Bank credit: growth, impulse, and the lending-incentive chain.

Credit impulse (Biggs, Mayer & Pick, 2010): the change in the *flow* of new
credit, scaled by GDP. Spending responds to the flow of credit, so its
acceleration (the impulse) tends to lead activity better than the stock's
growth rate does.
"""

from __future__ import annotations

import pandas as pd

from .. import align
from ..temporal import diff_months, pct_change_months
from ..transforms import to_monthly


def credit_impulse(loans: pd.Series, ngdp: pd.Series, months: int = 12) -> pd.Series:
    """Δ(12m credit flow) / nominal GDP, in % of GDP.

    loans: USD billions (any frequency; made monthly). ngdp: quarterly SAAR,
    forward-filled to monthly.
    """
    L = to_monthly(loans)
    flow = diff_months(L, months)  # new credit over the past `months`
    impulse = diff_months(flow, months)  # change in that flow
    g = ngdp.resample("MS").ffill().reindex(L.index).ffill()
    return (impulse / g * 100).dropna().rename("Credit impulse (% of GDP)")


def lending_chain(spread: pd.Series, sloos: pd.Series, loans: pd.Series) -> pd.DataFrame:
    """Monthly frame for the chain: curve slope → lending standards → loan growth."""
    s = to_monthly(spread)
    q = sloos.resample("MS").ffill(limit=2)
    L = to_monthly(loans)
    g = pct_change_months(L, 12)
    return align.outer({"Curve 10y−3m": s, "SLOOS net tightening": q, "Loan growth yoy": g})
