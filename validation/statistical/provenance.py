"""Provenance for Monte Carlo evidence: which source, which environment, which configuration.

Every Monte Carlo script records the SHA-256 of the source files it exercises, the package versions it
ran under, and its configuration next to the runtime defaults it is meant to stand for. The validation
gate recomputes the hashes: evidence produced by different source code is stale and fails the gate.
"""

from __future__ import annotations

import hashlib
import platform
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# Source files each study exercises (transitively, within the package).
# v0.2.8: align.py added (nulls.py and leadlag.py align dates through it).
EXERCISES = {
    "mc_lag_screen": ["src/augur/analytics/nulls.py", "src/augur/align.py"],
    "mc_application_path": ["src/augur/analytics/nulls.py", "src/augur/analytics/leadlag.py", "src/augur/align.py"],
    "mc_inference_checks": [
        "src/augur/align.py",
        "src/augur/analytics/nulls.py",
        "src/augur/analytics/leadlag.py",
        "src/augur/arena/scoring.py",
        "src/augur/causal/localproj.py",
    ],
}

PACKAGES = ("numpy", "pandas", "scipy", "statsmodels")


def source_hashes(study: str, root: Path = ROOT) -> dict[str, str]:
    return {p: hashlib.sha256((root / p).read_bytes()).hexdigest() for p in EXERCISES[study]}


def environment() -> dict[str, str]:
    env = {"python": platform.python_version()}
    for pkg in PACKAGES:
        try:
            env[pkg] = metadata.version(pkg)
        except metadata.PackageNotFoundError:
            env[pkg] = "not installed"
    return env


def record(study: str, config: dict) -> dict:
    """Metadata block written beside a study's results."""
    return {"study": study, "source_sha256": source_hashes(study), "environment": environment(), **config}


def check(meta: dict, study: str, root: Path = ROOT) -> list[str]:
    """Problems that make recorded evidence inapplicable to the current source (empty list = current)."""
    rec = meta.get("source_sha256")
    if not rec:
        return [f"{study}: no source provenance recorded (rerun the study)"]
    now = source_hashes(study, root)
    return [f"{study}: {p} changed since the study ran" for p in now if rec.get(p) != now[p]]


def environment_note(meta: dict) -> str:
    rec, now = meta.get("environment", {}), environment()
    diff = [f"{k} {rec.get(k)}→{now[k]}" for k in now if rec.get(k) != now[k]]
    return "same environment" if not diff else "recorded under a different environment: " + ", ".join(diff)
