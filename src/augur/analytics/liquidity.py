"""Fed plumbing: net liquidity = Fed assets − TGA − ON RRP.

A widely used market heuristic, not an official measure. The idea: the
Treasury's cash account and reverse-repo balances are liabilities that pull
reserves out of the banking system, so subtracting them from the balance
sheet approximates liquidity available to markets. Treat it as a hypothesis;
the Lead–Lag Lab is where to test it.
"""

from __future__ import annotations

import pandas as pd

from .. import catalog


def in_billions(s: pd.Series) -> pd.Series:
    f = catalog.get(s.name).to_billions
    if f is None:
        raise ValueError(f"{s.name} has no dollar scale in the catalog")
    return s * f


def net_liquidity(walcl: pd.Series, tga: pd.Series, rrp: pd.Series) -> pd.DataFrame:
    """Weekly (Wednesday) net liquidity in USD billions, with components.

    WALCL and WTREGEN are Wednesday levels in millions; RRPONTSYD is daily
    in billions, sampled here on the same Wednesday (or the prior business
    day). RRP is zero before the facility's 2013 launch.
    """
    a = in_billions(walcl)
    t = in_billions(tga).reindex(a.index, method="ffill")
    r = in_billions(rrp).reindex(pd.date_range(rrp.index.min(), a.index.max(), freq="D")).ffill()
    r = r.reindex(a.index).fillna(0.0)
    df = pd.DataFrame({"Fed assets": a, "TGA": t, "ON RRP": r})
    # complete weekly grid so that 13-week differences are 13 calendar weeks even if a week is missing
    df = df.reindex(pd.date_range(df.index.min(), df.index.max(), freq="7D"))
    df["Net liquidity"] = df["Fed assets"] - df["TGA"] - df["ON RRP"]
    return df


def contribution_to_change(df: pd.DataFrame, weeks: int = 13) -> pd.DataFrame:
    """Decompose the change in net liquidity over `weeks` into its drivers.

    Signs are flipped for liabilities, so each column is that component's
    contribution, and the columns sum exactly to ΔNet liquidity.
    """
    d = df.diff(weeks)
    out = pd.DataFrame({"Fed assets": d["Fed assets"], "TGA": -d["TGA"], "ON RRP": -d["ON RRP"]})
    out["Net liquidity Δ"] = d["Net liquidity"]
    return out.dropna()
