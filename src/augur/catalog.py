"""Series catalog: the single source of truth for what Augur loads and how.

Every series declares its units *as a scale factor to billions of USD* where
relevant, its native frequency, and how it must be aggregated to monthly.
Mixing millions (WALCL) with billions (RRPONTSYD) is the classic FRED bug;
`to_billions` exists so analytics never have to remember.

`augur validate-catalog` compares the `units` text here with FRED's own
metadata (requires FRED_API_KEY), so catalog drift is caught, not assumed.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Series:
    id: str
    name: str
    category: str
    units: str  # human-readable, as FRED reports it
    freq: str  # D, W, M, Q
    agg: str = "mean"  # how to resample to monthly: mean | last | sum
    to_billions: float | None = None  # multiply by this to get USD billions
    transform_hint: str = "level"  # default display transform
    notes: str = ""
    tags: tuple[str, ...] = field(default_factory=tuple)
    source: str = "fred"  # fred | external (user-supplied CSV in data/external/<id>.csv)
    pub_lag_m: int | None = None  # months after the observation's index date until it is public (None = by freq)
    revisable: bool = False  # materially revised after first release (eligible for ALFRED first-release mode)

    @property
    def publication_lag(self) -> int:
        """Conservative months between an observation's (period-start) date and its public release.

        Augur indexes periods by their start date and treats a forecast origin dated
        month m as 'information available at the end of month m'. A monthly series
        for January is released during February, so it is usable from the February
        origin: lag 1. Quarterly national accounts for Q1 arrive late April: lag 3.
        """
        if self.pub_lag_m is not None:
            return self.pub_lag_m
        return {"D": 0, "W": 0, "M": 1, "Q": 3}[self.freq]


_S = Series
CATALOG: dict[str, Series] = {
    s.id: s
    for s in [
        # --- Fed balance sheet & plumbing -------------------------------------------------
        _S(
            "WALCL",
            "Fed total assets",
            "plumbing",
            "Millions of U.S. Dollars",
            "W",
            "last",
            1e-3,
            notes="Wednesday level. Balance-sheet size; QE/QT.",
        ),
        _S(
            "WTREGEN",
            "Treasury General Account (TGA)",
            "plumbing",
            "Millions of U.S. Dollars",
            "W",
            "last",
            1e-3,
            notes="Treasury's cash at the Fed. Rising TGA drains reserves.",
        ),
        _S(
            "RRPONTSYD",
            "Overnight reverse repo (ON RRP)",
            "plumbing",
            "Billions of U.S. Dollars",
            "D",
            "mean",
            1.0,
            notes="Daily. Cash parked at the Fed by money funds; drains reserves.",
        ),
        _S(
            "WRESBAL",
            "Reserve balances with Fed",
            "plumbing",
            "Millions of U.S. Dollars",
            "W",
            "mean",
            1e-3,
            notes="Week average.",
        ),
        # --- Money --------------------------------------------------------------------------
        _S(
            "M2SL",
            "M2 money stock",
            "money",
            "Billions of Dollars",
            "M",
            "last",
            1.0,
            "yoy",
            notes="Seasonally adjusted.",
            revisable=True,
        ),
        _S(
            "M1SL",
            "M1 money stock",
            "money",
            "Billions of Dollars",
            "M",
            "last",
            1.0,
            "yoy",
            notes="STRUCTURAL BREAK May 2020: savings deposits reclassified into M1. "
            "Growth rates across the break are meaningless.",
            revisable=True,
        ),
        _S(
            "M2V",
            "Velocity of M2 (FRED)",
            "money",
            "Ratio",
            "Q",
            "last",
            None,
            notes="Quarterly; FRED computes GDP / M2. Augur recomputes and checks.",
            pub_lag_m=4,
        ),
        _S(
            "DIVM4",
            "Divisia M4 (CFS)",
            "money",
            "Billions of Dollars",
            "M",
            "last",
            1.0,
            "yoy",
            notes="Center for Financial Stability's Divisia M4, a broad, user-cost-weighted aggregate. Not on FRED: download "
            "from centerforfinancialstability.org and save as data/external/DIVM4.csv (columns: date,value).",
            source="external",
        ),
        _S("BOGMBASE", "Monetary base", "money", "Millions of Dollars", "M", "last", 1e-3, "yoy"),
        # --- Bank credit --------------------------------------------------------------------
        _S(
            "TOTLL",
            "Loans & leases, all commercial banks",
            "credit",
            "Billions of U.S. Dollars",
            "W",
            "last",
            1.0,
            "yoy",
            notes="H.8 weekly, SA.",
            revisable=True,
            pub_lag_m=1,
        ),
        _S(
            "BUSLOANS",
            "C&I loans, all commercial banks",
            "credit",
            "Billions of U.S. Dollars",
            "M",
            "last",
            1.0,
            "yoy",
            revisable=True,
        ),
        _S(
            "REALLN",
            "Real estate loans, all commercial banks",
            "credit",
            "Billions of U.S. Dollars",
            "M",
            "last",
            1.0,
            "yoy",
            notes="Asset-directed credit in the quantity-theory-of-credit split.",
            revisable=True,
        ),
        _S(
            "CONSUMER",
            "Consumer loans, all commercial banks",
            "credit",
            "Billions of U.S. Dollars",
            "M",
            "last",
            1.0,
            "yoy",
            notes="With C&I loans: credit directed at GDP transactions.",
            revisable=True,
        ),
        _S(
            "DRTSCILM",
            "Net % banks tightening C&I standards",
            "credit",
            "Percent",
            "Q",
            "last",
            None,
            notes="Senior Loan Officer Opinion Survey (SLOOS). Positive = tightening.",
            pub_lag_m=1,
        ),
        # --- Activity & prices --------------------------------------------------------------
        _S(
            "GDP",
            "Nominal GDP",
            "activity",
            "Billions of Dollars",
            "Q",
            "last",
            1.0,
            "yoy",
            notes="SAAR.",
            revisable=True,
        ),
        _S(
            "GDPC1",
            "Real GDP",
            "activity",
            "Billions of Chained 2017 Dollars",
            "Q",
            "last",
            None,
            "yoy",
            revisable=True,
        ),
        _S(
            "GDPDEF",
            "GDP implicit price deflator",
            "prices",
            "Index 2017=100",
            "Q",
            "last",
            None,
            "yoy",
            notes="The price measure consistent with nominal GDP in MV = PY.",
            revisable=True,
            pub_lag_m=3,
        ),
        _S(
            "PCEPI",
            "PCE price index",
            "prices",
            "Index 2017=100",
            "M",
            "last",
            None,
            "yoy",
            notes="The Fed's 2% target is defined on PCE inflation.",
            revisable=True,
        ),
        _S("CPIAUCSL", "CPI, all items", "prices", "Index 1982-1984=100", "M", "last", None, "yoy", revisable=True),
        _S("PCEPILFE", "Core PCE price index", "prices", "Index 2017=100", "M", "last", None, "yoy", revisable=True),
        _S("UNRATE", "Unemployment rate", "activity", "Percent", "M", "last", revisable=True),
        _S("INDPRO", "Industrial production", "activity", "Index 2017=100", "M", "last", None, "yoy", revisable=True),
        _S(
            "GFDEGDQ188S",
            "Federal debt as % of GDP",
            "fiscal",
            "Percent of GDP",
            "Q",
            "last",
            pub_lag_m=6,
            notes="Total public debt as % of GDP. Fiscal state variable for the fiscal-theory competitor. "
            "Verify the definition with `augur validate-catalog`.",
        ),
        # --- Rates & curve ------------------------------------------------------------------
        # Monthly averages of daily rates are published on the first business day of the next month
        # (e.g. January 2024 FEDFUNDS first appears in ALFRED on February 1, 2024): lag 1, not 0.
        _S("FEDFUNDS", "Effective fed funds rate", "rates", "Percent", "M", "mean", pub_lag_m=1),
        _S(
            "TB3MS",
            "3-month T-bill (secondary market)",
            "rates",
            "Percent",
            "M",
            "mean",
            notes="Used as the opportunity cost of holding money.",
            pub_lag_m=1,
        ),
        _S("GS10", "10-year Treasury (constant maturity)", "rates", "Percent", "M", "mean", pub_lag_m=1),
        _S("GS2", "2-year Treasury (constant maturity)", "rates", "Percent", "M", "mean", pub_lag_m=1),
        _S(
            "T10Y3M",
            "10y minus 3m Treasury spread",
            "rates",
            "Percent",
            "D",
            "mean",
            notes="Estrella–Mishkin recession predictor.",
        ),
        _S("BAA10Y", "Baa corporate minus 10y Treasury", "rates", "Percent", "D", "mean", notes="Credit risk premium."),
        _S(
            "NFCI",
            "Chicago Fed National Financial Conditions",
            "rates",
            "Index",
            "W",
            "mean",
            notes="Positive = tighter than average.",
        ),
        # --- Reference ----------------------------------------------------------------------
        _S(
            "USREC",
            "NBER recession indicator",
            "reference",
            "+1 or 0",
            "M",
            "last",
            notes="Assigned with long lags; the most recent months may still be revised.",
            pub_lag_m=12,
        ),
        _S(
            "SP500",
            "S&P 500 index",
            "markets",
            "Index",
            "D",
            "last",
            None,
            "yoy",
            notes="FRED only carries about 10 years for licensing reasons.",
        ),
    ]
}

CATEGORIES = ["plumbing", "money", "credit", "activity", "prices", "fiscal", "rates", "markets", "reference"]


def get(series_id: str) -> Series:
    try:
        return CATALOG[series_id]
    except KeyError as e:
        raise KeyError(f"{series_id!r} is not in the Augur catalog") from e
