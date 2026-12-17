"""When was each observation first published?

Resolution order for an observation's release date (most to least authoritative):

  1. ALFRED `realtime_start` of the first release, when first-release data has been fetched
     (`augur refresh --vintages`, API key required). Exact, per observation.
  2. KNOWN_RELEASES: documented, sourced exceptions to the usual schedule (shutdown delays,
     cancelled releases). Verified against agency release notices.
  3. The catalog's rule-based publication lag (conservative for the usual schedule).

`mode="conservative"` adds one month to every rule-based (tier 3) lag as a robustness check.

The v0.2.0 defect this fixes: a fixed 3-month lag treated Q3-2025 GDP as known at the October 2025
origin, although BEA cancelled the advance estimate and first published Q3 on 2025-12-23.
Rule-based lags cannot see such events. Tiers 1–2 can, and tests pin them.

Release *dates* map to forecast *origins* by month: a value released on 2025-12-23 is usable at the
origin dated 2025-12-01, meaning "at the end of December 2025".
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from . import align, catalog
from .temporal import month_start

_GDP = {
    # observation (quarter start): first publication
    "2013-07-01": ("2013-11-07", "BEA 13-50, advance estimate delayed by the Oct 1–16 2013 shutdown"),
    "2018-10-01": ("2019-02-28", "BEA 19-05, 'initial' estimate replaced the advance estimate (2018–19 shutdown)"),
    "2025-07-01": ("2025-12-23", "BEA 25-48, advance estimate cancelled; initial estimate Dec 23 2025"),
    "2025-10-01": ("2026-02-20", "BEA 26-11, advance estimate rescheduled from Jan 29 to Feb 20 2026"),
}
_PCE = {
    # 2018–19 lapse in appropriations (BEA 19-06; BEA blogs 2019-02-28 and 2019-04-02)
    "2018-12-01": ("2019-03-01", "BEA 19-06: Dec 2018 personal income and outlays released Mar 1 2019 (was Jan 31)"),
    "2019-01-01": (
        "2019-03-29",
        "BEA 19-14 / BEA blog 2019-02-28: January 2019 PCE and PCE prices released Mar 29 2019",
    ),
    "2019-02-01": ("2019-04-29", "BEA 19-18 / BEA blog 2019-04-02: February 2019 PCE prices released Apr 29 2019"),
    "2025-09-01": ("2025-12-05", "BEA 25-46, rescheduled from Oct 31 2025"),
    "2025-10-01": ("2026-01-22", "BEA schedule update Jan 7 2026: Oct and Nov combined, released Jan 22 2026"),
    "2025-11-01": ("2026-01-22", "BEA schedule update Jan 7 2026: Oct and Nov combined, released Jan 22 2026"),
    "2025-12-01": ("2026-02-20", "BEA schedule update Jan 7 2026: rescheduled from Jan 29 2026"),
    "2026-01-01": ("2026-03-13", "BEA 26-16, rescheduled from Feb 26 2026"),
    "2026-02-01": ("2026-04-09", "BEA schedule update Jan 15 2026: rescheduled from Mar 27 2026"),
}
_CPI = {
    "2025-09-01": ("2025-10-24", "BLS: September 2025 CPI delayed from Oct 15 to Oct 24 2025"),
    # October 2025 CPI was never published (BLS did not issue an October 2025 CPI release).
    # It is absent from FRED; Augur represents it as NaN and never imputes it.
}

KNOWN_RELEASES: dict[str, dict[str, tuple[str, str]]] = {
    "GDP": _GDP,
    "GDPC1": _GDP,
    "GDPDEF": _GDP,
    "M2V": _GDP,  # FRED derives M2V from GDP; it cannot precede the GDP release
    "PCEPI": _PCE,
    "PCEPILFE": _PCE,
    "CPIAUCSL": _CPI,
}

# Known gaps in KNOWN_RELEASES (not yet verified, so not encoded): releases around the 1995–96
# shutdowns, and any delay not listed here. The 2018–19 PCE delays were added in v0.2.2 after an
# independent review found December 2018 PCE admitted two months early.
# Use mode="conservative" or ALFRED first-release data to bound their effect.
UNVERIFIED_GAPS = [
    "Releases around the Nov 1995 and Dec 1995 – Jan 1996 shutdowns",
    "Any other delayed or cancelled release not listed in KNOWN_RELEASES (fetch ALFRED dates to remove this gap)",
]

# NBER Business Cycle Dating Committee announcements (nber.org, Business Cycle Dating Committee
# Announcements). Turning points before 1980 predate the public announcement series; Augur treats
# them as known 24 months after the turning point.
NBER_ANNOUNCEMENTS: list[tuple[str, str, str]] = [
    ("1980-01-01", "peak", "1980-06-03"),
    ("1980-07-01", "trough", "1981-07-08"),
    ("1981-07-01", "peak", "1982-01-06"),
    ("1982-11-01", "trough", "1983-07-08"),
    ("1990-07-01", "peak", "1991-04-25"),
    ("1991-03-01", "trough", "1992-12-22"),
    ("2001-03-01", "peak", "2001-11-26"),
    ("2001-11-01", "trough", "2003-07-17"),
    ("2007-12-01", "peak", "2008-12-01"),
    ("2009-06-01", "trough", "2010-09-20"),
    ("2020-02-01", "peak", "2020-06-08"),
    ("2020-04-01", "trough", "2021-07-19"),
]


@dataclass
class VintageContext:
    """Which series hold first-release values, and how to compute their growth without mixing vintages.

    A first-release series stitches each observation from a different vintage. Dividing two of its levels
    can compare numbers on different bases (a comprehensive revision can rebase an index), so growth is
    computed against `base12`: the year-earlier level *as published in the same vintage* as each first
    release (ALFRED). Where no such level exists, growth is unavailable (NaN), never stitched.
    """

    first_release: frozenset = frozenset()
    base12: dict[str, pd.Series] = field(default_factory=dict)

    def growth12(self, s: pd.Series, sid: str) -> pd.Series:
        from . import transforms as T

        if sid not in self.first_release:
            return T.yoy(s)  # one coherent (latest) vintage
        base = self.base12.get(sid)
        if base is None:
            return pd.Series(np.nan, index=s.index, name=s.name)
        return ((s / base.reindex(s.index) - 1) * 100).rename(s.name)

    def growth12_sum(self, parts: dict[str, pd.Series], name: str) -> pd.Series:
        """12-month growth of a same-month sum. Each component's numerator and base come from one vintage."""
        from . import transforms as T

        first = [sid for sid in parts if sid in self.first_release]
        total = sum(parts.values()).rename(name)
        if not first:
            return T.yoy(total)
        if len(first) < len(parts) or any(sid not in self.base12 for sid in parts):
            return pd.Series(np.nan, index=total.index, name=name)  # mixed vintages: not comparable
        base = sum(self.base12[sid].reindex(total.index) for sid in parts)
        return ((total / base - 1) * 100).rename(name)

    def basis(self, sid: str) -> str:
        if sid not in self.first_release:
            return "latest vintage"
        b = self.base12.get(sid)
        if b is None or b.notna().sum() == 0:
            return "unavailable: no same-vintage year-earlier levels (run `augur refresh --vintages`)"
        return "same vintage (ALFRED)"

    def unavailable_count(self, s: pd.Series, sid: str) -> int:
        """Observations with a first-release value but no comparable growth rate."""
        if sid not in self.first_release:
            return 0
        g = self.growth12(s, sid)
        prior = s.index - pd.DateOffset(months=12)
        has_prior_obs = pd.Index(prior).isin(s.dropna().index)
        return int((s.notna().values & has_prior_obs & g.isna().values).sum())


@dataclass
class ReleaseCalendar:
    mode: str = "rules"  # "rules" | "conservative"
    first_release_dates: dict[str, pd.Series] = field(default_factory=dict)  # sid -> obs_date → realtime_start
    vintages: VintageContext = field(default_factory=VintageContext)

    def origins_and_tiers(self, sid: str, obs_index: pd.DatetimeIndex) -> tuple[pd.Series, pd.Series]:
        org = self.origins(sid, obs_index)
        return org, self.last_tiers

    def origins(self, sid: str, obs_index: pd.DatetimeIndex) -> pd.Series:
        """Forecast origin (month start) at which each observation became public.

        Origins are made non-decreasing in observation order (an observation can never be
        usable before an earlier one), which is conservative if releases arrive out of order.
        """
        meta = catalog.get(sid) if sid in catalog.CATALOG else None
        extra = 1 if self.mode == "conservative" else 0
        if meta is not None and meta.freq in ("D", "W"):
            # Daily/weekly data are published after the date they describe (daily: next business day;
            # weekly: within the following week). The month-end cutoff therefore excludes the last
            # observations of a month, e.g. the January 31 rate first appears on February 1.
            pub = obs_index + (pd.offsets.BDay(1) if meta.freq == "D" else pd.Timedelta(days=7))
            org = pd.Series(pd.DatetimeIndex(pub).to_period("M").to_timestamp(), index=obs_index)
            if extra:
                org = org + pd.DateOffset(months=extra)
        else:
            lag = (meta.publication_lag if meta else 1) + extra
            org = pd.Series(obs_index + pd.DateOffset(months=lag), index=obs_index)
        tier = pd.Series("rule", index=obs_index)
        for obs, (rel, _src) in KNOWN_RELEASES.get(sid, {}).items():
            o = pd.Timestamp(obs)
            if o in org.index:
                org[o] = month_start(rel)
                tier[o] = "documented exception"
        fr = self.first_release_dates.get(sid)
        if fr is not None:
            common = obs_index.intersection(fr.index)
            org.loc[common] = [month_start(v) for v in fr.loc[common]]
            tier.loc[common] = "ALFRED first release"
        org = pd.Series(np.maximum.accumulate(org.values.astype("datetime64[ns]")), index=obs_index)
        self.last_tiers = tier
        return org

    def origins_multi(
        self, sids: tuple[str, ...], obs_index: pd.DatetimeIndex, lags: tuple[int, ...] = (0,)
    ) -> tuple[pd.Series, pd.Series]:
        """Origin at which a value built from several inputs became computable, and its weakest tier.

        A value at observation t that uses series s at t − k (k in `lags`) is available only once
        *every* such input has been published: its origin is the latest of their origins. Its timing
        is only as verified as its least-verified input (rule < documented exception < ALFRED).
        """
        rank = {"rule": 0, "documented exception": 1, "ALFRED first release": 2}
        org = pd.Series(pd.Timestamp.min, index=obs_index)
        tier_rank = pd.Series(2, index=obs_index)
        for sid in sids:
            for k in lags:
                src = obs_index - pd.DateOffset(months=k)
                o, tiers = self.origins_and_tiers(sid, pd.DatetimeIndex(sorted(set(src))))
                o_k = pd.Series(o.reindex(src).values, index=obs_index)
                t_k = pd.Series(tiers.reindex(src).map(rank).values, index=obs_index)
                org = pd.Series(np.maximum(org.values, o_k.values.astype("datetime64[ns]")), index=obs_index)
                tier_rank = pd.Series(np.minimum(tier_rank.values, t_k.fillna(0).values), index=obs_index)
        inv = {v: k for k, v in rank.items()}
        return org, tier_rank.map(inv)

    def known_multi(
        self,
        values: pd.Series,
        sids: tuple[str, ...],
        grid: pd.DatetimeIndex | None = None,
        lags: tuple[int, ...] = (0,),
    ) -> pd.Series:
        """`known` for a value computed from several series (e.g. a same-month sum and its y/y lag)."""
        org, _ = self.origins_multi(tuple(sids), values.index, lags)
        return self._known_from_origins(values, org, grid)

    def monthly_mean_known(self, daily: pd.Series, sid: str, grid: pd.DatetimeIndex | None = None) -> pd.Series:
        """Origin-indexed monthly mean of a daily series, using only days published by that month's end.

        At origin m the value is the average of month-m observations whose publication falls within m
        (the month's last business day is published in m+1 and is excluded). Nothing after the cutoff enters.
        """
        d = daily.dropna()
        if d.empty:
            return pd.Series(dtype=float, name=daily.name)
        org = self.origins(sid, d.index)
        own = pd.DatetimeIndex(d.index).to_period("M").to_timestamp()
        keep = org.values == own.values
        m = d[keep].groupby(own[keep]).mean().rename(daily.name)
        m.index.name = "date"
        # Known at its own month; carried forward until a newer month's mean exists (like `known`).
        return self._known_from_origins(m, pd.Series(m.index, index=m.index), grid)

    def known(self, values: pd.Series, sid: str, grid: pd.DatetimeIndex | None = None) -> pd.Series:
        """Origin-indexed series: at each origin m, the value of the newest observation released by m.

        `values` is indexed by observation date and may be a transformation (e.g. y/y growth) whose
        newest input is the observation itself. Missing observations (NaN) are never 'known':
        the previous observation stays current until a newer one is released.
        """
        return self._known_from_origins(values, self.origins(sid, values.index), grid)

    def _known_from_origins(
        self, values: pd.Series, origins: pd.Series, grid: pd.DatetimeIndex | None = None
    ) -> pd.Series:
        v = values.dropna()
        if v.empty:
            return pd.Series(dtype=float, name=values.name)
        org = origins.reindex(v.index)
        df = pd.DataFrame({"origin": org.values, "obs": v.index, "value": v.values}).sort_values(["origin", "obs"])
        last = df.groupby("origin").last()
        if grid is None:
            grid = pd.date_range(last.index.min(), last.index.max(), freq="MS")
        both = align.union(grid, last.index)
        out = last["value"].reindex(both).ffill().reindex(grid)
        obs_used = last["obs"].reindex(both).ffill().reindex(grid)
        out.name = values.name
        out.attrs["obs_date"] = obs_used
        return out

    def release_origin_of(self, sid: str, obs_dates: pd.DatetimeIndex) -> pd.Series:
        """Origin at which each given observation date was (or will be) published."""
        full = pd.date_range(obs_dates.min(), obs_dates.max(), freq="MS")
        meta = catalog.get(sid)
        if meta.freq == "Q":
            full = pd.date_range(obs_dates.min(), obs_dates.max(), freq="QS")
        o = self.origins(sid, align.union(full, obs_dates))
        return o.reindex(obs_dates)


def recession_label_known(month: pd.Timestamp, origin: pd.Timestamp, min_lag: int = 12) -> bool:
    """Was the NBER recession/expansion status of `month` knowable at `origin`?

    Rule: at least `min_lag` months must have passed, and the turning point that governs `month`
    (the last turning point on or before it, or the next peak if the month is a recession month)
    must have been announced by `origin`.
    """
    month, origin = pd.Timestamp(month), pd.Timestamp(origin)
    if month > origin - pd.DateOffset(months=min_lag):
        return False
    tps = [(pd.Timestamp(t), kind, pd.Timestamp(a)) for t, kind, a in NBER_ANNOUNCEMENTS]
    governing = [tp for tp in tps if tp[0] <= month]
    if governing:
        t, kind, ann = governing[-1]
        if month_start(ann) > origin:
            return False
    elif month >= pd.Timestamp("1980-01-01"):
        return False
    elif month > origin - pd.DateOffset(months=24):
        return False
    # a recession month whose peak was announced but whose trough was not: still known (status = 1)
    return True


TIER_LABELS = ("ALFRED first release", "documented exception", "rule")


def _status(tiers: pd.Series) -> str:
    """Rule-only timing is never reported as verified, whatever the kind of data (v0.2.4)."""
    n_rule = int((tiers == "rule").sum())
    n_doc = int((tiers == "documented exception").sum())
    if n_rule == 0:
        return "release dates verified"
    if n_doc:
        return f"rule-based, {n_doc} documented exception(s)"
    return "assumed (rule-based)"


def _share(tiers: pd.Series, tier: str) -> float:
    return float((tiers == tier).mean()) if len(tiers) else float("nan")


def timing_coverage(
    cal: ReleaseCalendar,
    raw: dict[str, pd.Series],
    sids: list[str],
    start: pd.Timestamp,
    end: pd.Timestamp,
    vintage_used: dict[str, str] | None = None,
    lookback: dict[str, int] | None = None,
    composites: dict[str, tuple[tuple[str, ...], tuple[int, ...]]] | None = None,
) -> pd.DataFrame:
    """Release-date coverage of each input, for the training and evaluation slices separately.

    - training slice: observations before the first evaluation origin `start` (what the first fitted
      models learned from; the windows expand, so later refits also use evaluation-period data).
    - evaluation slice: observations from `start` minus the input's lookback (how far back any feature
      reaches, default 12 months for y/y) to `end`.

    For each slice: the share of observations whose release date comes from ALFRED, from a documented
    agency exception, or from a rule (an *assumed* normal schedule). 'values' says whether latest
    revised or first-release values were used. 'real-time inputs' is "yes" only when both the dates
    and the values are those an analyst could have had; everything else is labeled with the reason.
    `composites` adds one row per observation-level composite (e.g. a sum of two series), timed by
    the latest release among its components and lags and verified only as far as its weakest input.
    """
    from . import catalog as _cat

    lookback = lookback or {}
    vintage_used = vintage_used or {}
    start, end = pd.Timestamp(start), pd.Timestamp(end)

    def values_label(sid: str) -> str:
        if sid in vintage_used:
            return "first-release" if str(vintage_used[sid]).startswith("first-release") else "latest revised"
        return "latest revised" if _cat.get(sid).revisable else "not revised"

    def row(series, name, obs, tiers_of, values, market, lb, growth=""):
        train = obs[obs < start]
        ev = obs[(obs >= start - pd.DateOffset(months=lb)) & (obs <= end)]
        if len(ev) == 0:
            return None
        t_tr = tiers_of(train) if len(train) else pd.Series(dtype=object)
        t_ev = tiers_of(ev)
        status = _status(pd.concat([t_tr, t_ev]))
        reasons = []
        if values == "latest revised" or "latest revised" in values:
            reasons.append("revised values")
        if status != "release dates verified":
            reasons.append("assumed release dates")
        if growth and not growth.startswith(("latest", "same vintage")):
            reasons.append("growth unavailable")
        return {
            "series": series,
            "name": name,
            "values": values,
            "training obs": len(train),
            "training: rule-based": _share(t_tr, "rule"),
            "evaluation obs": len(ev),
            "evaluation: ALFRED": _share(t_ev, "ALFRED first release"),
            "evaluation: exceptions": _share(t_ev, "documented exception"),
            "evaluation: rule-based": _share(t_ev, "rule"),
            "release-date status": status,
            "growth basis": growth or "—",
            "real-time inputs": "yes" if not reasons else "no: " + ", ".join(reasons),
        }

    rows = []
    for sid in sids:
        if sid not in raw:
            continue
        meta = _cat.get(sid)
        obs = raw[sid].dropna().index
        r = row(
            sid,
            meta.name,
            obs,
            lambda ix, sid=sid: cal.origins_and_tiers(sid, ix)[1],
            values_label(sid),
            False,
            lookback.get(sid, 12),
            cal.vintages.basis(sid),
        )
        if r:
            rows.append(r)
    for label, (parts, lags) in (composites or {}).items():
        if not all(p in raw for p in parts):
            continue
        obs = raw[parts[0]].dropna().index
        for p in parts[1:]:
            obs = obs.intersection(raw[p].dropna().index)
        for k in lags:  # count only observations where the composite value exists (all lagged inputs present)
            obs = obs[(obs - pd.DateOffset(months=k)).isin(obs)]
        vals = sorted({values_label(p) for p in parts})
        r = row(
            "+".join(parts),
            f"{label}: available when its latest input is released (lags {', '.join(map(str, lags))}m)",
            obs,
            lambda ix, parts=parts, lags=lags: cal.origins_multi(parts, ix, lags)[1],
            " / ".join(vals),
            False,
            max(lags) if lags else 12,
            "; ".join(sorted({cal.vintages.basis(p) for p in parts})),
        )
        if r:
            rows.append(r)
    return pd.DataFrame(rows)
