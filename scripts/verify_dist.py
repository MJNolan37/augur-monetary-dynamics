"""Inspect a built archive against release/policy.toml. Checks the artifact itself, not the source tree.

    python scripts/verify_dist.py dist/augur-0.2.1.zip

Checks: forbidden paths, required members, forbidden text content (local paths, credentials, key-like
literals, e-mail addresses), single top-level folder whose name matches the package version, and per-file
checksums against the embedded manifest.

Private identifiers (v0.2.8): the names and workspace hosts that must never appear in a public release are
not written in this repository, because listing them in a public policy would itself publish them. The
maintainer keeps them in a terms file outside the distribution and supplies its path in AUGUR_PRIVATE_TERMS
(or --private-terms). Every text member and every member path is then checked against every term, with no
exemptions, and a match is reported by term number only. Without the file this check is reported NOT RUN,
never as passed.

Coverage (v0.2.9, review finding R7-03). v0.2.8 chose the members to read by file suffix, and the list
omitted `.example` and `.sha256`: a term in `.env.example` or `MANIFEST.sha256` passed. Members are now
classified by content, not by name. Every member is either UTF-8 text (strict decoding, no NUL bytes), which
receives the pattern scan and the private-term scan, or a binary of a type the policy allows
(`[content] binary`), whose raw bytes still receive the private-term scan. Any other member — an unknown
binary type, or text in another encoding such as UTF-16 — fails as unreadable, so a new file type or
encoding can never be skipped silently. Text is NFKC-normalized and case-folded before the term match.
The manifest must be present and well-formed and must list every member exactly once, and every member must
be matched by the release allowlist.
"""

from __future__ import annotations

import hashlib
import os
import re
import sys
import tomllib
import unicodedata
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PRIVATE_TERMS_ENV = "AUGUR_PRIVATE_TERMS"
sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_dist import _match, patterns  # noqa: E402  (the allowlist rules the build itself uses)


def _norm(s: str) -> str:
    return unicodedata.normalize("NFKC", s).casefold()


def as_text(data: bytes) -> str | None:
    """The member's text if it is strict UTF-8 without NUL bytes, else None (binary or another encoding)."""
    if b"\x00" in data:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def load_private_terms(path: str | Path | None = None) -> list[str] | None:
    """Maintainer-held exclusion terms: one literal per line, '#' comments; matched case-insensitively.

    Returns None when no file is supplied (the private-term check is then NOT RUN).
    """
    p = path or os.environ.get(PRIVATE_TERMS_ENV)
    if not p:
        return None
    raw = Path(p).read_bytes()
    # v0.2.10 (review finding R8-05): editors on Windows often write an encoding signature (byte-order mark).
    # v0.2.9 decoded as plain UTF-8, so the signature stayed glued to the first term and that term could never
    # match. Signatures are now honoured, and a file that cannot be decoded is an error, never a silent pass.
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = raw.decode("utf-16")
    else:
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError as e:
            raise ValueError(f"private terms file is not UTF-8 or UTF-16 text ({e.reason})") from None
    terms = []
    for line in text.splitlines():
        line = line.strip().lstrip("\ufeff").strip()
        if line and not line.startswith("#"):
            term = _norm(line)
            if term and term not in terms:
                terms.append(term)
    if not terms:
        raise ValueError(f"private terms file {PRIVATE_TERMS_ENV} is empty")
    return terms


WINDOWS_RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}


def name_problems(names: list[str]) -> list[str]:
    """Member names that are duplicated, ambiguous, or unsafe on a supported operating system (v0.2.10, R8-06).

    v0.2.9 kept one entry per name and read contents by name, so of two entries with the same name only the
    last was checked, and an earlier one passed or failed depending on order. Now: an exact duplicate fails;
    so do names that become the same on a case-insensitive or Unicode-normalizing file system (Windows,
    macOS), and names that are absolute, climb with '..', use a backslash, a drive letter, a control
    character, a Windows device name, or a segment ending in a dot or a space.
    """
    problems = []
    seen: dict[str, int] = {}
    for n in names:
        seen[n] = seen.get(n, 0) + 1
    for n, k in seen.items():
        if k > 1:
            problems.append(f"duplicate member name ({k} entries): {n}")
    folded: dict[str, set] = {}
    for n in seen:
        folded.setdefault(unicodedata.normalize("NFC", n).casefold(), set()).add(n)
    for group in folded.values():
        if len(group) > 1:
            problems.append(f"member names that collide on case-insensitive file systems: {sorted(group)}")
    for n in seen:
        segs = n.rstrip("/").split("/")
        if (
            n.startswith("/")
            or "\\" in n
            or re.match(r"^[A-Za-z]:", n)
            or ".." in segs
            or any(ord(ch) < 32 for ch in n)
        ):
            problems.append(f"unsafe member path: {n!r}")
        elif any(s.split(".")[0].casefold() in WINDOWS_RESERVED or (s and s[-1] in ". ") for s in segs):
            problems.append(f"member path not portable to Windows: {n!r}")
    return problems


def private_term_problems(archive: Path, terms: list[str]) -> list[str]:
    """Every member path and every member's contents (text, or the raw bytes of an allowed binary) against
    every private term; no exemptions; terms never printed."""
    problems: list[str] = []
    with zipfile.ZipFile(archive) as z:
        for info in z.infolist():  # each entry by its own record (R8-06)
            full = info.filename
            rel = full.split("/", 1)[1] if "/" in full else full
            hay = [_norm(rel)]
            if not full.endswith("/"):
                data = z.read(info)
                text = as_text(data)
                hay.append(_norm(text) if text is not None else data.decode("latin-1").casefold())
            for i, term in enumerate(terms, 1):
                if any(term in h for h in hay):
                    problems.append(f"private term #{i} in {rel}")
    return problems


def _manifest(text: str) -> tuple[dict[str, str], list[str]]:
    entries: dict[str, str] = {}
    problems: list[str] = []
    for n, line in enumerate(text.splitlines(), 1):
        h, sep, path = line.partition("  ")
        if not sep or not re.fullmatch(r"[0-9a-f]{64}", h) or not path:
            problems.append(f"MANIFEST.sha256:{n}: malformed line")
        elif path in entries:
            problems.append(f"MANIFEST.sha256:{n}: {path} listed twice")
        else:
            entries[path] = h
    if not entries:
        problems.append("MANIFEST.sha256 lists no members")
    return entries, problems


def verify(archive: Path, root: Path = ROOT, private_terms: list[str] | None = None) -> list[str]:
    policy = tomllib.loads((root / "release" / "policy.toml").read_text())
    version = tomllib.loads((root / "pyproject.toml").read_text())["project"]["version"]
    allow = patterns(root)
    binary_ok = {s.lower() for s in policy["content"].get("binary", [])}
    problems: list[str] = []
    with zipfile.ZipFile(archive) as z:
        names = z.namelist()
        problems += name_problems(names)
        tops = {n.split("/", 1)[0] for n in names}
        if tops != {f"augur-{version}"}:
            problems.append(f"top-level folder(s) {sorted(tops)} != ['augur-{version}']")
        rels = {n.split("/", 1)[1]: n for n in names if "/" in n and not n.endswith("/")}
        for rel in rels:
            for pat in policy["paths"]["forbidden"]:
                if re.search(pat, rel):
                    problems.append(f"forbidden path: {rel}  (rule {pat})")
            if rel != "MANIFEST.sha256" and not any(_match(rel, pat) for pat in allow):
                problems.append(f"not in release/allowlist.txt: {rel}")
        for req in policy["paths"]["required"]:
            if req not in rels:
                problems.append(f"missing required member: {req}")
        cpats = [re.compile(p, re.IGNORECASE) for p in policy["content"]["forbidden"]]
        exempt = set(policy["content"].get("exempt", []))
        manifest: dict[str, str] = {}
        if "MANIFEST.sha256" not in rels:
            problems.append("missing MANIFEST.sha256: member checksums cannot be verified")
        else:
            mtext = as_text(z.read(rels["MANIFEST.sha256"]))
            if mtext is None:
                problems.append("MANIFEST.sha256 is not UTF-8 text")
            else:
                manifest, mprob = _manifest(mtext)
                problems += mprob
            for path in sorted(set(manifest) - set(rels)):
                problems.append(f"MANIFEST.sha256 lists a member the archive does not contain: {path}")
        for info in z.infolist():  # every entry, read by its own record: duplicates are all checked (R8-06)
            if info.is_dir() or "/" not in info.filename:
                continue
            rel = info.filename.split("/", 1)[1]
            data = z.read(info)
            if rel != "MANIFEST.sha256" and manifest.get(rel) != hashlib.sha256(data).hexdigest():
                problems.append(f"checksum mismatch or unlisted member: {rel}")
            for pat in cpats:  # member paths get the pattern scan too
                if pat.search(rel):
                    problems.append(f"forbidden content in member path {rel}: pattern {pat.pattern!r}")
            text = as_text(data)
            if text is None:
                if Path(rel).suffix.lower() not in binary_ok:
                    problems.append(f"unreadable member (not UTF-8 text, not an allowed binary type): {rel}")
                continue
            if rel in exempt:
                # Narrow exemption (v0.2.9): only the pattern definitions themselves are removed; the rest of
                # an exempt member is still scanned.
                for literal in policy["content"]["forbidden"]:
                    text = text.replace(literal, "")
            for pat in cpats:
                m = pat.search(text)
                if m:
                    line = text[: m.start()].count("\n") + 1
                    problems.append(f"forbidden content in {rel}:{line}: pattern {pat.pattern!r}")
    if private_terms:
        problems += private_term_problems(archive, private_terms)
    return problems


def main() -> int:
    args = sys.argv[1:]
    terms_path = None
    if "--private-terms" in args:
        i = args.index("--private-terms")
        terms_path = args[i + 1]
        del args[i : i + 2]
    archive = Path(args[0])
    try:
        terms = load_private_terms(terms_path)
    except (OSError, ValueError) as e:  # an unreadable terms file is an error, never a pass (R8-05)
        print(f"FAIL: cannot read the private-terms file: {e}")
        return 2
    problems = verify(archive, private_terms=terms)
    for p in problems:
        print("  -", p)
    print(
        f"private-term scan: {'ran (' + str(len(terms)) + ' terms)' if terms else 'NOT RUN (no ' + PRIVATE_TERMS_ENV + ')'}"
    )
    print("PASS" if not problems else f"FAIL ({len(problems)} problems)")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
