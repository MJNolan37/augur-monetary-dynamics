"""Compute every derived dataset once; the app and the report read from here."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from . import align, catalog
from . import transforms as T
from .analytics import credit, leadlag, liquidity, money, recession
from .data.fred import DataStore, FirstReleaseMissing
from .release_calendar import ReleaseCalendar, VintageContext
from .temporal import diff_months


@dataclass
class Link:
    name: str
    x: str
    y: str
    hypothesis: str
    expected_sign: int
    lag: int = 0
    corr: float = np.nan
    band: float = np.nan
    recent: float = np.nan
    n: int = 0
    verdict: str = ""
    p_fw: float = np.nan  # family-wise p-value of the peak, after searching all lags
    null_95: float = np.nan  # 95th pct of the max-correlation null
    second_half: float = np.nan  # corr on 2nd half at the lag chosen on the 1st half
    annual: float = np.nan  # corr using one observation per year (no overlap)
    annual_band: float = np.nan
    method: str = ""
    # v0.2.3: the significance test reports its own lag and sample, and each check has an explicit state.
    p_lag: int | None = None  # lag at which the family-wise p-value was computed
    p_n: int = 0  # observations in the contiguous sample the p-value used
    p_sample: str = ""  # that sample's first–last month
    p_max_lag: int | None = None  # largest lead the test searched (capped at n/4 of the gap-free run)
    checks: dict = field(default_factory=dict)  # check -> "pass" | "fail" | "unavailable"


@dataclass
class Bundle:
    raw: dict[str, pd.Series]
    demo: bool
    errors: dict[str, str]
    manifest: dict
    derived: dict[str, pd.Series | pd.DataFrame] = field(default_factory=dict)
    stats: dict = field(default_factory=dict)
    links: list[Link] = field(default_factory=list)
    vintage: str = "revised"
    vintage_used: dict = field(default_factory=dict)
    calendar: ReleaseCalendar = field(default_factory=ReleaseCalendar)
    arena_raw: dict | None = None  # first-release values for the Arena (first mode); None = same as raw

    @property
    def arena_inputs(self) -> dict[str, pd.Series]:
        return self.arena_raw if self.arena_raw is not None else self.raw

    @property
    def display_calendar(self) -> ReleaseCalendar:
        """Release timing for computations on `raw` (latest revised values): no first-release growth bases,
        which belong only with `arena_inputs`."""
        from dataclasses import replace

        return replace(self.calendar, vintages=VintageContext())

    @property
    def provenance(self) -> str:
        if self.demo:
            return "SYNTHETIC: invented data with a planted structure. Validation only, never evidence."
        if self.vintage == "first":
            return "FRED · Arena: first-release values where available · Observatory & Exploration: latest revised"
        return "FRED, latest revised vintages"

    def s(self, key: str) -> pd.Series:
        return self.derived[key] if key in self.derived else self.raw[key]


# Monthly research series the labs can pick from: label -> (builder, units)
def research_menu(b: Bundle) -> dict[str, pd.Series]:
    r, d = b.raw, b.derived
    out = {}

    def add(label, fn):
        try:
            s = fn()
            if s is not None and s.dropna().size > 36:
                ppy = T.infer_ppy(s.dropna())
                if ppy <= 4:  # quarterly: carry within its quarter only
                    s = s.resample("MS").ffill(limit=2)
                elif ppy > 12:
                    s = s.resample("MS").mean()
                out[label] = T.trim(s.asfreq("MS")).rename(label)  # complete monthly grid; gaps stay NaN
        except KeyError:
            pass

    add("M2 growth (yoy %)", lambda: T.yoy(r["M2SL"]))
    add("M2 growth (6m ann. %)", lambda: T.annualized(r["M2SL"], 6))
    add("M2 gap vs 2010–19 trend (%)", lambda: d["m2_gap"])
    add("M2 excess vs benchmark (pp)", lambda: d["benchmark"]["Excess vs benchmark"])
    add("M2 excess vs velocity-adj. benchmark (pp)", lambda: d["benchmark"]["Excess vs velocity-adjusted"])
    add("Divisia M4 growth (yoy %)", lambda: T.yoy(r["DIVM4"]))
    add("PCE inflation (yoy %)", lambda: T.yoy(r["PCEPI"]))
    add("GDP deflator inflation (yoy %)", lambda: T.yoy(r["GDPDEF"]).resample("MS").ffill(limit=2))
    add("CPI inflation (yoy %)", lambda: T.yoy(r["CPIAUCSL"]))
    add("Core PCE inflation (yoy %)", lambda: T.yoy(r["PCEPILFE"]))
    add("Loan growth (yoy %)", lambda: T.yoy(T.to_monthly(r["TOTLL"])))
    add("C&I loan growth (yoy %)", lambda: T.yoy(r["BUSLOANS"]))
    add("SLOOS net tightening (%)", lambda: r["DRTSCILM"].resample("MS").ffill(limit=2))
    add("Curve 10y−3m (pp)", lambda: T.to_monthly(r["T10Y3M"]))
    add("Curve 10y−2y (pp)", lambda: r["GS10"] - r["GS2"])
    add("Fed funds (%)", lambda: r["FEDFUNDS"])
    add("3m T-bill (%)", lambda: r["TB3MS"])
    add("Real fed funds (FF − CPI yoy, pp)", lambda: r["FEDFUNDS"] - T.yoy(r["CPIAUCSL"]))
    add("Velocity growth (yoy %)", lambda: T.yoy(r["M2V"]).resample("MS").ffill(limit=2))
    add("Nominal GDP growth (yoy %)", lambda: T.yoy(r["GDP"]).resample("MS").ffill(limit=2))
    add("Real GDP growth (yoy %)", lambda: T.yoy(r["GDPC1"]).resample("MS").ffill(limit=2))
    add("Unemployment rate (%)", lambda: r["UNRATE"])
    add("Unemployment Δ12m (pp)", lambda: diff_months(r["UNRATE"], 12))
    add("Industrial production (yoy %)", lambda: T.yoy(r["INDPRO"]))
    add("Credit spread Baa−10y (pp)", lambda: T.to_monthly(r["BAA10Y"]))
    add("Financial conditions NFCI", lambda: T.to_monthly(r["NFCI"]))
    add("Credit impulse (% GDP)", lambda: d["credit_impulse"])
    add("Net liquidity growth (yoy %)", lambda: T.yoy(T.to_monthly(d["net_liq"]["Net liquidity"].rename("NL"), "last")))
    add("S&P 500 (yoy %)", lambda: T.yoy(T.to_monthly(r["SP500"])))
    add("Recession probability (%)", lambda: d["rec_prob"] * 100)
    return out


LINKS = [
    Link(
        "Curve → lending standards",
        "Curve 10y−3m (pp)",
        "SLOOS net tightening (%)",
        "A steeper curve widens lending margins, so banks ease standards.",
        -1,
    ),
    Link(
        "Standards → loan growth",
        "SLOOS net tightening (%)",
        "Loan growth (yoy %)",
        "Tighter standards precede slower loan growth.",
        -1,
    ),
    Link(
        "Loan growth → M2 growth",
        "Loan growth (yoy %)",
        "M2 growth (yoy %)",
        "Loans create deposits: bank lending is how broad money mostly grows.",
        +1,
    ),
    Link(
        "Net liquidity → M2 growth",
        "Net liquidity growth (yoy %)",
        "M2 growth (yoy %)",
        "Fed balance-sheet liquidity reaches broad money.",
        +1,
    ),
    Link(
        "M2 growth → inflation",
        "M2 growth (yoy %)",
        "CPI inflation (yoy %)",
        "Money growth beyond real output growth shows up in prices with a lag.",
        +1,
    ),
    Link(
        "Excess money (benchmark rule) → inflation",
        "M2 excess vs benchmark (pp)",
        "PCE inflation (yoy %)",
        "Money growing faster than trend real growth + 2% raises later inflation.",
        +1,
    ),
    Link(
        "Curve → recession odds",
        "Curve 10y−3m (pp)",
        "Unemployment Δ12m (pp)",
        "Inversion precedes rising unemployment.",
        -1,
    ),
]


def link_checks(L: Link) -> dict[str, str]:
    """Explicit state of each integrity check. A missing statistic is 'unavailable', never a pass."""
    sgn = L.expected_sign
    fin = lambda v: v is not None and np.isfinite(v)
    sig = "unavailable" if not fin(L.p_fw) else ("pass" if L.p_fw < 0.05 else "fail")
    split = "unavailable" if not fin(L.second_half) else ("pass" if L.second_half * sgn > 0 else "fail")
    if not (fin(L.annual) and fin(L.annual_band)):
        annual = "unavailable"
    else:  # same sign as hypothesized and outside the ±1.96/√n band of the annual (non-overlapping) sample
        annual = "pass" if L.annual * sgn > L.annual_band else "fail"
    return {"significance": sig, "split-sample": split, "annual": annual}


def link_verdict(L: Link) -> str:
    c = L.checks or link_checks(L)
    if c["significance"] == "fail":
        return "not distinguishable from noise (after lag search)"
    if c["split-sample"] == "fail":
        return "in-sample only: failed split-sample check"
    if c["annual"] == "fail":
        return "not confirmed in annual (non-overlapping) sample"
    missing = [k for k, v in c.items() if v == "unavailable"]
    if missing:
        return "inconclusive: " + ", ".join(missing) + " check unavailable"
    sgn = L.expected_sign
    if np.isfinite(L.recent) and L.recent * sgn < 0:
        return "held historically; reversed in last 10y"
    if np.isfinite(L.recent) and L.recent * sgn < 0.5 * L.corr * sgn:
        return "held historically; weaker in last 10y"
    return "passes all three checks"


def evaluate_links(
    menu: dict[str, pd.Series], max_lag: int = 30, recent_years: int = 10, n_perm: int = 300
) -> list[Link]:
    """Screen each hypothesized link with three integrity checks.

    1. Family-wise significance of the peak lead (max-statistic permutation null), because the
       lead was *chosen* from 31 candidates.
    2. Split-sample: pick the lag on the first half, measure it on the second.
    3. Annual sampling: removes the 11/12 overlap of monthly year-over-year growth rates; the
       hypothesized sign must clear the ±1.96/√n band.
    Each check is pass, fail or unavailable; any unavailable check makes the verdict inconclusive.
    These remain associations. A link that passes is predictive *evidence*, not a causal estimate.
    """
    out = []
    for proto in LINKS:
        L = Link(**{k: getattr(proto, k) for k in ("name", "x", "y", "hypothesis", "expected_sign")})
        if L.x not in menu or L.y not in menu:
            L.verdict = "data unavailable"
            out.append(L)
            continue
        x, y = menu[L.x], menu[L.y]
        ccf = leadlag.cross_correlation(x, y, max_lag)
        c = ccf[ccf.index >= 0]
        if not c["corr"].notna().any():  # nothing to screen; v0.2.7 says why (see no_lead_diagnosis)
            L.checks = {"significance": "unavailable", "split-sample": "unavailable", "annual": "unavailable"}
            L.verdict = "inconclusive: " + leadlag.no_lead_diagnosis(x, y, ccf, max_lag)["short"]
            out.append(L)
            continue
        k = leadlag.peak_index(c["corr"] * L.expected_sign)
        L.lag, L.corr, L.band, L.n = k, float(c.loc[k, "corr"]), float(c.loc[k, "band"]), int(c.loc[k, "n"])
        ps = leadlag.peak_significance(x, y, max_lag, L.expected_sign, n_perm=n_perm)
        L.method = ps.get("method", "")
        L.p_fw, L.null_95 = ps["p_familywise"], ps.get("null_95", np.nan)
        L.p_lag, L.p_n = ps.get("lag"), int(ps.get("n") or 0)
        L.p_max_lag = ps.get("max_lag_tested")
        if ps.get("start") is not None and ps.get("end") is not None:
            L.p_sample = f"{pd.Timestamp(ps['start']):%Y-%m}–{pd.Timestamp(ps['end']):%Y-%m}"
        L.second_half = leadlag.split_sample_check(x, y, max_lag, L.expected_sign)["corr_second_half"]
        nov = leadlag.nonoverlapping_corr(x, y, k)
        L.annual, L.annual_band = nov["corr"], nov["band"]
        g = leadlag._grid(x, y)
        pair = align.outer({"x": g["x"].shift(k), "y": g["y"]}).dropna()
        rec = pair[pair.index >= pair.index[-1] - pd.DateOffset(years=recent_years)]
        L.recent = leadlag.corr(rec["x"], rec["y"]) if len(rec) > 24 else np.nan
        L.checks = link_checks(L)
        L.verdict = link_verdict(L)
        out.append(L)
    return out


def build(
    mode: str = "auto",
    cache_dir=None,
    vintage: str = "revised",
    n_perm: int = 499,
    calendar_mode: str = "rules",
    allow_revised_fallback: bool = False,
) -> Bundle:
    kw = dict(mode=mode, vintage=vintage, allow_revised_fallback=allow_revised_fallback)
    store = DataStore(cache_dir, **kw) if cache_dir else DataStore(**kw)
    if vintage == "first" and not store.is_demo and not allow_revised_fallback:
        missing = store.missing_first_release()
        if missing:  # surface every affected series at once; never fall back silently
            raise FirstReleaseMissing(missing)
    raw = store.load_many(catalog.CATALOG)
    errors = dict(getattr(store, "errors", {}))
    arena_raw = None
    if vintage == "first" and not store.is_demo:
        # First-release values stitch observations from different vintages, so ratios across them can
        # compare levels on different bases. They feed only the Arena (with same-vintage growth). The
        # Observatory and Exploration use one coherent vintage: the latest revised values (v0.2.4).
        arena_raw = raw
        rev_kw = dict(mode=mode, vintage="revised")
        rev = DataStore(cache_dir, **rev_kw) if cache_dir else DataStore(**rev_kw)
        revisable = [sid for sid, m in catalog.CATALOG.items() if m.revisable and m.source == "fred"]
        raw = {**raw, **rev.load_many(revisable)}
        errors.update({f"revised:{k}": v for k, v in getattr(rev, "errors", {}).items()})
    served_first = frozenset(sid for sid, v in store.vintage_used.items() if v == "first-release")
    b = Bundle(
        raw=raw,
        demo=store.is_demo,
        errors=errors,
        manifest=store.manifest,
        vintage=vintage,
        vintage_used=store.vintage_used,
        calendar=ReleaseCalendar(
            calendar_mode,
            dict(store.first_release_dates),
            VintageContext(served_first, dict(store.vintage_base12)),
        ),
        arena_raw=arena_raw,
    )
    d = b.derived

    def safe(key, fn):
        try:
            d[key] = fn()
        except Exception as e:  # a missing series degrades one view, not the app
            b.errors[f"derived:{key}"] = repr(e)

    safe("net_liq", lambda: liquidity.net_liquidity(raw["WALCL"], raw["WTREGEN"], raw["RRPONTSYD"]))
    safe("net_liq_contrib", lambda: liquidity.contribution_to_change(d["net_liq"]))
    safe("m2_gap_pair", lambda: money.money_gap(raw["M2SL"]))
    if "m2_gap_pair" in d:
        d["m2_trend"], d["m2_gap"] = d.pop("m2_gap_pair")
    safe("exchange", lambda: money.exchange_decomposition(raw["M2SL"], raw["GDP"], raw["GDPC1"]))
    safe("benchmark", lambda: money.growth_benchmark(raw["M2SL"], raw["GDPC1"], raw.get("M2V")))
    if "DIVM4" in raw:
        safe("benchmark_m4", lambda: money.growth_benchmark(raw["DIVM4"], raw["GDPC1"]))
    safe("velocity", lambda: money.implied_velocity(raw["GDP"], raw["M2SL"]))
    safe("credit_impulse", lambda: credit.credit_impulse(raw["TOTLL"], raw["GDP"]))
    safe("lending_chain", lambda: credit.lending_chain(raw["T10Y3M"], raw["DRTSCILM"], raw["TOTLL"]))
    try:
        b.stats["velocity_demand"] = money.velocity_demand(d["velocity"], raw["TB3MS"])
    except Exception as e:
        b.errors["stats:velocity_demand"] = repr(e)
    # v0.2.10 (R8-01): the probit and the episode table are separate results. v0.2.9 stored the fit, then failed
    # on the episodes inside the same try, leaving a half-built pair that the Credit tab could not render.
    try:
        fit = recession.fit_probit(raw["T10Y3M"], raw["USREC"])
        b.stats["probit"] = fit
        d["rec_prob"] = fit["prob"]
    except Exception as e:
        b.errors["stats:probit"] = repr(e)
    try:
        eps = recession.inversion_episodes(raw["T10Y3M"])
        b.stats["inversions"] = recession.months_to_next_recession(eps, raw["USREC"])
    except Exception as e:
        b.errors["stats:inversions"] = repr(e)
    if "M2V" in raw and "velocity" in d:
        both = align.outer([d["velocity"], raw["M2V"]]).dropna()
        b.stats["velocity_check_max_rel_err"] = float((both.iloc[:, 0] / both.iloc[:, 1] - 1).abs().max())
    b.menu = research_menu(b)
    b.links = evaluate_links(b.menu, n_perm=n_perm)
    return b
