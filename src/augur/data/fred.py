"""FRED access with a local parquet cache.

Two transports, chosen automatically:
  * FRED API (JSON) when FRED_API_KEY is set in the environment or a .env file.
  * The public, keyless fredgraph CSV endpoint otherwise.

The key is never written to disk, logs or the cache manifest. Errors are
redacted before they are raised.
"""

from __future__ import annotations

import io
import json
import os
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse

import numpy as np
import pandas as pd
import requests

from .. import catalog
from ..temporal import regularize

API_URL = "https://api.stlouisfed.org/fred/series/observations"
META_URL = "https://api.stlouisfed.org/fred/series"
CSV_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv"
DEFAULT_CACHE = Path(os.environ.get("AUGUR_CACHE", Path.cwd() / "data" / "cache"))


def _load_dotenv(path: Path = Path(".env")) -> None:
    """Minimal .env reader (no dependency). Does not override real env vars."""
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def api_key() -> str | None:
    _load_dotenv()
    key = os.environ.get("FRED_API_KEY", "").strip()
    return key or None


def _redact(msg: str, key: str | None) -> str:
    return msg.replace(key, "***") if key else msg


@dataclass
class FetchResult:
    series: pd.Series
    source: str
    fetched_at: str
    release_dates: pd.Series | None = None  # observation date → first publication date (ALFRED only)


def same_vintage_base(history: pd.DataFrame, first_dates: pd.Series, months: int = 12) -> pd.Series:
    """Level of observation t − `months` as published in the vintage that first published t.

    For each observation t first released on r_t, the base is the value of t − months whose real-time period
    contains r_t (realtime_start ≤ r_t ≤ realtime_end). If ALFRED has no such value (series start, or vintages
    not archived that far back) the base is NaN and growth for t is unavailable, never stitched.
    """
    t = first_dates.dropna()
    if t.empty or history.empty:
        return pd.Series(np.nan, index=first_dates.index, name="base12")
    want = pd.DataFrame({"obs": t.index, "lag": t.index - pd.DateOffset(months=months), "vint": t.values})
    m = want.merge(history, left_on="lag", right_on="date", how="inner")
    m = m[(m["realtime_start"] <= m["vint"]) & (m["vint"] <= m["realtime_end"])]
    base = m.sort_values("realtime_start").groupby("obs")["value"].last()
    return base.reindex(first_dates.index).rename("base12")


# ----------------------------------------------------------------------------- manifest schema
# One schema for every cache entry, revised or first-release (v0.2.3). Keys stay backward
# compatible: "<sid>" for latest revised values, "<sid>__first" for ALFRED first-release values.
MANIFEST_FIELDS = ("series", "vintage", "source", "fetched_at", "first", "last", "n")
FIRST_SUFFIX = "__first"


def manifest_entry(sid: str, vintage: str, res: FetchResult) -> dict:
    s = res.series.dropna()
    return {
        "series": sid,
        "vintage": vintage,
        "source": res.source,
        "fetched_at": res.fetched_at,
        "first": str(s.index.min().date()) if s.size else None,
        "last": str(s.index.max().date()) if s.size else None,
        "n": int(s.size),
    }


def normalize_manifest(raw: dict) -> dict:
    """Bring entries written by any earlier version to the current schema; missing fields are None."""
    out = {}
    for key, v in (raw or {}).items():
        if not isinstance(v, dict):
            continue
        first = key.endswith(FIRST_SUFFIX)
        e = {f: v.get(f) for f in MANIFEST_FIELDS}
        e["series"] = e["series"] or (key[: -len(FIRST_SUFFIX)] if first else key)
        e["vintage"] = e["vintage"] or ("first-release" if first else "revised")
        out[key] = e
    return out


def active_manifest(manifest: dict, vintage_used: dict, loaded: list[str] | None = None) -> dict[str, dict]:
    """Per series, the manifest entry for the vintage actually in use (revised unless first-release)."""
    man = normalize_manifest(manifest)
    ids = loaded if loaded is not None else sorted({e["series"] for e in man.values()})
    out = {}
    for sid in ids:
        use_first = str(vintage_used.get(sid, "")).startswith("first-release")
        e = man.get(sid + FIRST_SUFFIX) if use_first else man.get(sid)
        if e is not None:
            out[sid] = e
    return out


class FirstReleaseMissing(RuntimeError):
    """First-release (ALFRED) data was requested but is not cached for some revisable series.

    Augur will not silently substitute revised values: the caller must either fetch the vintages
    (`augur refresh --vintages`) or explicitly accept revised values (`allow_revised_fallback=True`,
    CLI `--allow-revised-fallback`).
    """

    def __init__(self, missing: list[str]):
        self.missing = list(missing)
        super().__init__(
            "First-release data missing for: "
            + ", ".join(self.missing)
            + ". Run `augur refresh --vintages` (needs FRED_API_KEY) or pass --allow-revised-fallback "
            "to use latest revised values for these series."
        )


class FredClient:
    def __init__(self, key: str | None = None, timeout: float = 30, retries: int = 3):
        self.key = key if key is not None else api_key()
        self.timeout = timeout
        self.retries = retries
        self.session = requests.Session()
        self.session.headers["User-Agent"] = "augur-monetary-dynamics/0.1 (research)"
        self.http_log: list[dict] = []  # host, status and server Date of every real HTTP response

    def _get(self, url: str, params: dict) -> requests.Response:
        last: Exception | None = None
        for attempt in range(self.retries):
            try:
                r = self.session.get(url, params=params, timeout=self.timeout)
                self.http_log.append(
                    {"host": urlparse(r.url).hostname, "status": r.status_code, "date": r.headers.get("Date")}
                )
                if r.status_code == 429:  # rate limited: back off
                    time.sleep(2**attempt * 2)
                    continue
                r.raise_for_status()
                return r
            except requests.RequestException as e:
                last = e
                time.sleep(2**attempt)
        raise RuntimeError(_redact(f"FRED request failed: {last}", self.key))

    def fetch(self, series_id: str, start: str = "1947-01-01") -> FetchResult:
        now = datetime.now(UTC).isoformat(timespec="seconds")
        if self.key:
            r = self._get(
                API_URL, {"series_id": series_id, "api_key": self.key, "file_type": "json", "observation_start": start}
            )
            obs = r.json()["observations"]
            s = pd.Series({pd.Timestamp(o["date"]): o["value"] for o in obs}, dtype="object")
            source = "fred-api"
        else:
            r = self._get(CSV_URL, {"id": series_id, "cosd": start})
            df = pd.read_csv(io.StringIO(r.text))
            df.columns = ["date", "value"]
            s = pd.Series(df["value"].values, index=pd.to_datetime(df["date"]), dtype="object")
            source = "fredgraph-csv"
        # FRED encodes missing values as "." — coerce, then drop.
        s = pd.to_numeric(s, errors="coerce").dropna().sort_index()
        s.name = series_id
        s.index.name = "date"
        return FetchResult(s, source, now)

    def fetch_first_release(self, series_id: str, start: str = "1947-01-01") -> FetchResult:
        """ALFRED 'initial release only' values: each observation as it was first published.

        This approximates the real-time data an analyst would have seen. It is not a full
        real-time dataset (at any origin, *earlier* observations had already been revised),
        but it removes the largest revision look-ahead for the newest data points.
        Requires FRED_API_KEY.
        """
        if not self.key:
            raise RuntimeError("First-release (ALFRED) data needs FRED_API_KEY.")
        r = self._get(
            API_URL,
            {
                "series_id": series_id,
                "api_key": self.key,
                "file_type": "json",
                "observation_start": start,
                "realtime_start": "1776-07-04",
                "realtime_end": "9999-12-31",
                "output_type": 4,
            },
        )
        df = pd.DataFrame(r.json()["observations"])
        df["date"] = pd.to_datetime(df["date"])
        df["value"] = pd.to_numeric(df["value"], errors="coerce")
        df = df.dropna(subset=["value"]).sort_values(["date", "realtime_start"]).groupby("date").first()
        s = df["value"].rename(series_id)
        s.index.name = "date"
        # Release date of each observation's first vintage, returned as data (not in .attrs, which
        # pandas serializes into parquet metadata and which cannot hold a Series).
        rel = pd.to_datetime(df["realtime_start"]).rename("realtime_start")
        rel.index.name = "date"
        return FetchResult(s, "alfred-first-release", datetime.now(UTC).isoformat(timespec="seconds"), rel)

    def fetch_vintage_history(self, series_id: str, start: str = "1947-01-01") -> pd.DataFrame:
        """Every value each observation has had, with the real-time period it was current (ALFRED output_type=1).

        Columns: date, realtime_start, realtime_end, value. Paged (the API returns at most 100,000 rows).
        Used to read the year-earlier level *as published in the same vintage* as each first release, so that
        first-release growth rates never divide levels from different vintages (e.g. across a rebasing).
        """
        if not self.key:
            raise RuntimeError("ALFRED vintage history needs FRED_API_KEY.")
        rows, offset = [], 0
        while True:
            r = self._get(
                API_URL,
                {
                    "series_id": series_id,
                    "api_key": self.key,
                    "file_type": "json",
                    "observation_start": start,
                    "realtime_start": "1776-07-04",
                    "realtime_end": "9999-12-31",
                    "output_type": 1,
                    "limit": 100000,
                    "offset": offset,
                },
            )
            js = r.json()
            obs = js["observations"]
            rows += obs
            offset += len(obs)
            if not obs or offset >= int(js.get("count", offset)):
                break
        df = pd.DataFrame(rows, columns=["date", "realtime_start", "realtime_end", "value"])
        if df.empty or df[["realtime_start", "realtime_end"]].isna().any().any():
            raise ValueError("ALFRED response carried no real-time periods (output_type=1 expected)")
        df["date"] = pd.to_datetime(df["date"])
        df["realtime_start"] = pd.to_datetime(df["realtime_start"])
        df["realtime_end"] = pd.to_datetime(df["realtime_end"].replace("9999-12-31", "2262-04-10"))
        df["value"] = pd.to_numeric(df["value"], errors="coerce")
        return df.dropna(subset=["value"]).reset_index(drop=True)

    def metadata(self, series_id: str) -> dict:
        if not self.key:
            raise RuntimeError("Series metadata needs FRED_API_KEY.")
        r = self._get(META_URL, {"series_id": series_id, "api_key": self.key, "file_type": "json"})
        return r.json()["seriess"][0]


class DataStore:
    """Loads catalog series from cache, FRED, or labeled synthetic data.

    mode:
      auto  – cache if fresh (< max_age_hours), else FRED, falling back to stale cache
      live  – always FRED
      cache – cache only (offline)
      demo  – synthetic data with known structure (clearly labeled in the UI)
    """

    def __init__(
        self,
        cache_dir: Path | str = DEFAULT_CACHE,
        mode: str = "auto",
        max_age_hours: float = 24,
        vintage: str = "revised",
        allow_revised_fallback: bool = False,
    ):
        self.cache_dir = Path(cache_dir)
        self.mode = mode
        self.vintage = vintage  # "revised" (latest) | "first" (ALFRED first release)
        self.allow_revised_fallback = allow_revised_fallback
        self.vintage_used: dict[str, str] = {}
        self.first_release_dates: dict[str, pd.Series] = {}
        self.vintage_base12: dict[str, pd.Series] = {}  # first-release series → same-vintage t−12 level
        self.max_age_hours = max_age_hours
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.manifest_path = self.cache_dir / "manifest.json"
        self.manifest = normalize_manifest(
            json.loads(self.manifest_path.read_text()) if self.manifest_path.exists() else {}
        )
        self._client: FredClient | None = None
        self._demo: dict[str, pd.Series] | None = None

    @property
    def is_demo(self) -> bool:
        return self.mode == "demo"

    @property
    def client(self) -> FredClient:
        if self._client is None:
            self._client = FredClient()
        return self._client

    def _path(self, sid: str) -> Path:
        return self.cache_dir / f"{sid}.parquet"

    def _fresh(self, sid: str) -> bool:
        m = self.manifest.get(sid)
        if not m or not m.get("fetched_at") or not self._path(sid).exists():
            return False
        age = datetime.now(UTC) - datetime.fromisoformat(m["fetched_at"])
        return age.total_seconds() < self.max_age_hours * 3600

    def _read_cache(self, sid: str) -> pd.Series:
        return pd.read_parquet(self._path(sid))[sid]

    def _write_cache(self, res: FetchResult) -> None:
        sid = res.series.name
        res.series.to_frame().to_parquet(self._path(sid))
        self.manifest[sid] = manifest_entry(sid, "revised", res)
        self.manifest_path.write_text(json.dumps(self.manifest, indent=2))

    def load(self, sid: str) -> pd.Series:
        """Series by observation date; monthly/quarterly series on a complete grid (gaps = NaN)."""
        s = self._load_raw(sid)
        return regularize(s.rename(sid), catalog.get(sid).freq)

    def _load_raw(self, sid: str) -> pd.Series:
        meta = catalog.get(sid)  # fail loudly on unknown ids
        if meta.source == "external":
            return self._load_external(sid)
        first = self._read_first_release(sid) if self.mode != "demo" else None
        rel = self.release_dates(sid) if first is not None else None
        if rel is not None:
            # Release *timing* is a fact about the world, used whichever value vintage is chosen.
            # A cache without release dates keeps its values; timing then falls back to the
            # documented-exception and rule tiers and the Arena reports it as such.
            self.first_release_dates[sid] = rel
        if self.vintage == "first" and meta.revisable and self.mode != "demo":
            if first is not None:
                self.vintage_used[sid] = "first-release"
                if "base12" in first:
                    self.vintage_base12[sid] = first["base12"]
                return first[sid]
            if not self.allow_revised_fallback:
                raise FirstReleaseMissing([sid])
            self.vintage_used[sid] = "revised (explicitly accepted fallback: no first-release cache)"
        if self.mode == "demo":
            if self._demo is None:
                from .synthetic import generate

                self._demo = generate()
            return self._demo[sid].copy()
        if self.mode == "cache" or (self.mode == "auto" and self._fresh(sid)):
            return self._read_cache(sid)
        try:
            res = self.client.fetch(sid)
            self._write_cache(res)
            return res.series
        except Exception:
            if self.mode == "auto" and self._path(sid).exists():
                return self._read_cache(sid)  # stale beats nothing; UI shows the date
            raise

    def _load_external(self, sid: str) -> pd.Series:
        """User-supplied series (e.g., CFS Divisia M4): data/external/<id>.csv with date,value columns."""
        path = Path(os.environ.get("AUGUR_EXTERNAL", Path.cwd() / "data" / "external")) / f"{sid}.csv"
        if not path.exists():
            raise FileNotFoundError(f"{sid} is user-supplied; place it at {path} (see catalog notes)")
        df = pd.read_csv(path)
        # Snap any in-month date (e.g. month-end) to the month start; never bridge gaps.
        idx = pd.DatetimeIndex(pd.to_datetime(df.iloc[:, 0])).to_period("M").to_timestamp()
        s = pd.Series(pd.to_numeric(df.iloc[:, 1], errors="coerce").values, index=idx, name=sid)
        s = s[~s.index.duplicated(keep="last")].dropna().sort_index()
        s.index.name = "date"
        return s

    def load_many(self, ids) -> dict[str, pd.Series]:
        out, errors = {}, {}
        for sid in ids:
            try:
                out[sid] = self.load(sid)
            except Exception as e:  # keep going; the UI reports missing series
                errors[sid] = str(e)
        self.errors = errors
        return out

    def first_release_path(self, sid: str) -> Path:
        return self.cache_dir / f"{sid}__first.parquet"

    def _read_first_release(self, sid: str) -> pd.DataFrame | None:
        fp = self.first_release_path(sid)
        if not fp.exists():
            return None
        frame = pd.read_parquet(fp)
        frame.index = pd.to_datetime(frame.index)
        if "realtime_start" in frame:
            frame["realtime_start"] = pd.to_datetime(frame["realtime_start"])
        return frame

    def release_dates(self, sid: str) -> pd.Series | None:
        """First-publication date of each observation from the ALFRED cache, or None if not cached."""
        first = self._read_first_release(sid)
        if first is None or "realtime_start" not in first or not first["realtime_start"].notna().any():
            return None
        return first["realtime_start"].dropna()

    def missing_first_release(self) -> list[str]:
        """Revisable FRED series with no first-release cache (what 'first' mode would lack)."""
        return [
            sid
            for sid, m in catalog.CATALOG.items()
            if m.revisable and m.source == "fred" and not self.first_release_path(sid).exists()
        ]

    def refresh_first_release(self, ids: list[str] | None = None) -> dict[str, str]:
        """Fetch ALFRED first-release values and release dates into the cache (all revisable series by default)."""
        status = {}
        for sid, meta in catalog.CATALOG.items():
            # By default only revisable series; an explicit id list (e.g. release-date verification)
            # may also name non-revisable FRED series whose release timing still matters (M2V).
            wanted = (sid in ids) if ids is not None else meta.revisable
            if meta.source != "fred" or not wanted:
                continue
            try:
                res = self.client.fetch_first_release(sid)
                if res.release_dates is None:
                    raise ValueError("ALFRED response carried no release dates")
                frame = pd.DataFrame({sid: res.series, "realtime_start": res.release_dates.reindex(res.series.index)})
                frame.index.name = "date"
                frame.attrs = {}
                # Same-vintage year-earlier levels, so first-release growth never mixes vintages (v0.2.4).
                note = ""
                try:
                    hist = self.client.fetch_vintage_history(sid)
                    frame["base12"] = same_vintage_base(hist, frame["realtime_start"]).values
                    note = f"  same-vintage bases {int(frame['base12'].notna().sum())}/{len(frame)}"
                except Exception as e:  # keep the first releases; growth for this series becomes unavailable
                    note = f"  same-vintage bases unavailable ({str(e)[:80]})"
                frame.to_parquet(self.first_release_path(sid))
                self.manifest[sid + FIRST_SUFFIX] = manifest_entry(sid, "first-release", res)
                self.manifest_path.write_text(json.dumps(self.manifest, indent=2))
                status[sid] = f"ok  first-release  n={res.series.size}{note}"
            except Exception as e:
                status[sid] = f"ERR {e}"
            time.sleep(0.25)
        return status

    def refresh_all(self) -> dict[str, str]:
        status = {}
        for sid, meta in catalog.CATALOG.items():
            if meta.source != "fred":
                continue
            try:
                res = self.client.fetch(sid)
                self._write_cache(res)
                status[sid] = f"ok  {res.series.index.max().date()}  n={res.series.size}"
            except Exception as e:
                status[sid] = f"ERR {e}"
            time.sleep(0.25)  # be polite to FRED
        return status
