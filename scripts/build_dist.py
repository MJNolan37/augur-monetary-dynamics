"""Build the distributable archive from the release allowlist, then verify it.

    python scripts/build_dist.py            # → dist/augur-<version>.zip (+ .sha256, manifest)

Only files matched by release/allowlist.txt enter the archive. Git ignore rules are *not*
consulted: they describe the working tree, not what is safe to distribute (ADR 0011).
The archive is then inspected by scripts/verify_dist.py; a failing check deletes the archive.
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import sys
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXED_TIME = (2026, 1, 1, 0, 0, 0)  # reproducible archives: identical inputs → identical bytes


def version(root: Path) -> str:
    return tomllib.loads((root / "pyproject.toml").read_text())["project"]["version"]


def patterns(root: Path) -> list[str]:
    lines = (root / "release" / "allowlist.txt").read_text().splitlines()
    return [ln.strip() for ln in lines if ln.strip() and not ln.strip().startswith("#")]


def _match(rel: str, pat: str) -> bool:
    if "**" in pat:
        head, tail = pat.split("**", 1)
        return rel.startswith(head) and fnmatch.fnmatch(rel[len(head) :].split("/")[-1], tail.lstrip("/"))
    return fnmatch.fnmatch(rel, pat) and rel.count("/") == pat.count("/")


def select(root: Path) -> list[Path]:
    pats = patterns(root)
    out = []
    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(root).as_posix()
        if any(_match(rel, pat) for pat in pats):
            out.append(p)
    return out


def build(root: Path = ROOT, out_dir: Path | None = None) -> Path:
    v = version(root)
    out_dir = out_dir or root / "dist"
    out_dir.mkdir(parents=True, exist_ok=True)
    top = f"augur-{v}"
    archive = out_dir / f"{top}.zip"
    files = select(root)
    manifest = []
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
        for p in files:
            rel = p.relative_to(root).as_posix()
            data = p.read_bytes()
            info = zipfile.ZipInfo(f"{top}/{rel}", FIXED_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, data)
            manifest.append(f"{hashlib.sha256(data).hexdigest()}  {rel}")
        info = zipfile.ZipInfo(f"{top}/MANIFEST.sha256", FIXED_TIME)
        z.writestr(info, "\n".join(manifest) + "\n")
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    (out_dir / f"{top}.zip.sha256").write_text(f"{digest}  {archive.name}\n")
    return archive


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    archive = build(ROOT, Path(a.out) if a.out else None)
    sys.path.insert(0, str(ROOT / "scripts"))
    from verify_dist import load_private_terms, verify

    terms = load_private_terms()  # maintainer-held, outside the repository (v0.2.8)
    problems = verify(archive, ROOT, private_terms=terms)
    print(f"private-term scan: {'ran (' + str(len(terms)) + ' terms)' if terms else 'NOT RUN'}")
    if problems:
        print(f"RELEASE BLOCKED: {len(problems)} problem(s) in {archive.name}")
        for p in problems:
            print("  -", p)
        archive.unlink()
        return 1
    print(f"OK  {archive}  ({len(zipfile.ZipFile(archive).namelist())} members)")
    print((archive.parent / f"{archive.name}.sha256").read_text().strip())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
