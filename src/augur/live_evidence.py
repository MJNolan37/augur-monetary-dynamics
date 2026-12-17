"""Gate 4: is this live-integration evidence valid for *this* release?

The verdict is derived from the evidence, never read from it. Evidence passes only if every
required named check passed through the authenticated FRED API, the HTTP responses are shown to have
come from the FRED API during the run, the run is recent and not in the future, and the evidence was
produced by the candidate release's own source. Anything inconsistent fails; anything incomplete is
NOT RUN. A fixture run (HTTP stubbed) can show the code path works, but it carries no HTTP evidence
from FRED, so it can never satisfy this gate.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta
from pathlib import Path

from . import __version__, catalog
from .release_calendar import KNOWN_RELEASES

PKG = Path(__file__).resolve().parent
FRED_API_HOST = "api.stlouisfed.org"
MAX_AGE = timedelta(days=30)
CLOCK_SKEW = timedelta(minutes=5)


def source_fingerprint(root: Path = PKG) -> str:
    """SHA-256 over every Python source file of the package (relative path and bytes, sorted)."""
    h = hashlib.sha256()
    for p in sorted(root.rglob("*.py")):
        if "__pycache__" in p.parts:
            continue
        h.update(p.relative_to(root).as_posix().encode())
        h.update(b"\0")
        h.update(p.read_bytes())
        h.update(b"\0")
    return h.hexdigest()


def release_identity() -> dict[str, str]:
    return {"augur_version": __version__, "source_sha256": source_fingerprint()}


def required_checks() -> list[str]:
    """Named checks a complete authenticated run must contain, derived from the code, not the evidence."""
    names = [f"fetch {sid}" for sid, m in catalog.CATALOG.items() if m.source == "fred"]
    names += ["CPIAUCSL October 2025 absent (BLS published none)", "catalog units vs FRED metadata"]
    names += [f"calendar {sid} {obs}" for sid, table in KNOWN_RELEASES.items() for obs in table]
    return names


def verdict_from_checks(checks: list[dict]) -> str:
    statuses = {c.get("status") for c in checks}
    return "FAIL" if "FAIL" in statuses else ("NOT RUN" if (not checks or "NOT RUN" in statuses) else "PASS")


def _ts(value) -> datetime | None:
    try:
        t = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None
    return t if t.tzinfo else t.replace(tzinfo=UTC)


def assess(evidence: dict | None, now: datetime | None = None) -> tuple[str, list[str]]:
    """Return (PASS | FAIL | NOT RUN, reasons)."""
    now = now or datetime.now(UTC)
    if not evidence:
        return "NOT RUN", ["no live evidence: run `augur verify-live` with FRED_API_KEY where FRED is reachable"]
    checks = evidence.get("checks")
    started = _ts(evidence.get("started_utc"))
    if not isinstance(checks, list) or started is None or "gate" not in evidence:
        return "FAIL", ["malformed evidence: needs started_utc, gate and a list of checks"]

    # Inconsistency is a failure of the evidence itself.
    by_name: dict[str, set] = {}
    for c in checks:
        by_name.setdefault(str(c.get("check")), set()).add(c.get("status"))
    dup = sorted(n for n, s in by_name.items() if len(s) > 1)
    if dup:
        return "FAIL", [f"contradictory evidence: check(s) recorded with different statuses: {', '.join(dup[:5])}"]
    derived = verdict_from_checks(checks)
    if evidence["gate"] != derived:
        return "FAIL", [f"contradictory evidence: top-level gate {evidence['gate']!r} but its checks give {derived!r}"]
    if started > now + CLOCK_SKEW:
        return "FAIL", [f"future-dated evidence: started {started.isoformat()}"]
    failed = sorted(n for n, s in by_name.items() if "FAIL" in s)
    if failed:
        return "FAIL", [f"failed check(s): {', '.join(failed[:8])}"]

    reasons = []
    if now - started > MAX_AGE:
        reasons.append(f"stale evidence: {(now - started).days} days old (limit {MAX_AGE.days})")
    rel = evidence.get("release") or {}
    if rel != release_identity():
        reasons.append(
            f"evidence is for a different release: {rel.get('augur_version')} / {str(rel.get('source_sha256'))[:12]}"
            f" vs {__version__} / {source_fingerprint()[:12]}"
        )
    if evidence.get("transport") != "fred-api":
        reasons.append(f"not authenticated: transport {evidence.get('transport')!r} cannot verify ALFRED or metadata")
    http = evidence.get("http") or {}
    lo, hi = _ts(http.get("first_server_date")), _ts(http.get("last_server_date"))
    if not (
        http.get("requests", 0) > 0
        and http.get("hosts") == [FRED_API_HOST]
        and http.get("non_200", 1) == 0
        and lo is not None
        and hi is not None
        and started - timedelta(days=1) <= lo <= hi <= now + CLOCK_SKEW
    ):
        reasons.append("no HTTP evidence that the responses came from the FRED API during this run")
    missing = [n for n in required_checks() if by_name.get(n) != {"PASS"}]
    if missing:
        reasons.append(f"{len(missing)} required check(s) missing or not passed, e.g. {', '.join(missing[:4])}")
    return ("NOT RUN", reasons) if reasons else ("PASS", [f"{len(required_checks())} required checks passed"])
