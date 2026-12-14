"""Check staged files, all locally reachable Git history or one untrusted ZIP. No extraction."""

import argparse
import hashlib
import re
import stat
import subprocess
import sys
import unicodedata
import zipfile
from pathlib import Path

LIMIT = 12 * 1024 * 1024
BLOCK = re.compile(
    r"(?i)(?:^|/)(?:\.git|\.env(?:\..*)?|\.venv|\.idea|\.vscode|\.codex|\.claude|"
    r"reports?|private|internal|council|artifacts?|secrets?|credentials?|__pycache__|dist|build)(?:$|/)"
    r"|(?:council|handoff|transcript|revalidation-brief|pasted[ _]text|private[-_]|[-_]private|round-\d+-evidence)"
    r"|\.(?:env|pem|pfx|p12|key|kdbx|parquet|feather|xlsx?|sqlite\d*|db|log|zip|gz|tar|whl|pyc|ipynb|html|7z|local)$"
)
DATA = {"data/README.md", "data/external/README.md", "data/cache/.gitkeep"}
CHECKS = {
    "private link": r"(?i)\b(?:app\.)?notion\.(?:so|com|site)/",
    "local path": r"(?i)(?:[a-z]:[\\/]+users[\\/]+|/(?:users|home)/[^/\s]+/|/mnt/user[-]data/)",
    "credential": r"""(?im)^\s*(?:export\s+)?(?:FRED_API_KEY|GITHUB_TOKEN|GH_TOKEN|OPENAI_API_KEY)\s*=\s*["']?[A-Za-z0-9_./+-]{12,}|[?&]api_key=[a-z0-9]{16,}|-----BEGIN (?:RSA |OPENSSH |EC )?PRIVATE KEY-----""",
    "personal email": r"(?i)[\w.%+-]+@(?!(?:users\.)?noreply\.github\.com\b|example\.(?:org|com|invalid)\b)[\w.-]+\.[a-z]{2,}",
    "conversation": r"(?im)^(?:user|assistant|system)\s*:\s+.{10,}",
}


def sha(b):
    return hashlib.sha256(b).hexdigest()


def validate_path(name):
    if any(part in ("", ".", "..") or part.endswith((" ", ".")) for part in name.split("/")) or any(
        c in name for c in "\\:\n\r\x00"
    ):
        raise ValueError("unsafe path")
    if name == ".env.example":
        return
    if BLOCK.search(name):
        raise ValueError("restricted path")
    if name.lower().startswith("data/") and name not in DATA:
        raise ValueError("local data")
    if name.lower().endswith(".csv") and not re.fullmatch(r"validation/results/mc_[a-z_]+\.csv", name):
        raise ValueError("unreviewed tabular data")


def check_text(text, terms):
    for category, pat in CHECKS.items():
        if re.search(pat, text):
            raise ValueError(category)
    if any(t in text.casefold() for t in terms):
        raise ValueError("local exclusion term")


def inspect(name, data, terms):
    validate_path(name)
    check_text(name, terms)
    if len(data) > LIMIT:
        raise ValueError("oversize file")
    if name.startswith("docs/img/") and name.endswith(".png"):
        if not data.startswith(b"\x89PNG\r\n\x1a\n") or not data.endswith(b"IEND\xaeB\x60\x82"):
            raise ValueError("invalid image")
        if any(marker in data for marker in (b"tEXt", b"iTXt", b"zTXt", b"eXIf")):
            raise ValueError("image metadata")
        return
    if b"\0" in data:
        raise ValueError("unreviewed binary")
    text = data.decode("utf-8-sig")
    if name == ".env.example" and any(
        line.strip() and not line.lstrip().startswith("#") and line.strip() != "FRED_API_KEY="
        for line in text.splitlines()
    ):
        raise ValueError("nonempty or unknown example setting")
    if name == "data/cache/.gitkeep" and data:
        raise ValueError("nonempty marker")
    check_text(text, terms)


def git(*args):
    return subprocess.check_output(["git", "--no-replace-objects", *args], stderr=subprocess.DEVNULL)


def entries(raw):
    for rec in raw.split(b"\0"):
        if not rec:
            continue
        meta, path = rec.split(b"\t", 1)
        mode, kind, oid = meta.decode().split()
        if kind != "blob":
            if oid != "0":
                raise ValueError("unmerged index")
            oid = kind
        if mode not in ("100644", "100755"):
            raise ValueError("links and submodules require review")
        yield path.decode(), oid


def index():
    return dict(entries(git("ls-files", "--stage", "-z")))


def history(terms):
    if git("rev-parse", "--is-shallow-repository").strip() != b"false":
        raise ValueError("full Git history required")
    seen = set()

    def scan(records):
        for name, oid in records:
            if (name, oid) in seen:
                continue
            seen.add((name, oid))
            if int(git("cat-file", "-s", oid)) > LIMIT:
                raise ValueError("oversize Git blob")
            inspect(name, git("cat-file", "blob", oid), terms)

    files = index()
    if not files:
        raise ValueError("empty index")
    scan(files.items())
    refs = git("for-each-ref", "--format=%(refname) %(objecttype) %(objectname)").decode().splitlines()
    for ref in refs:
        name, kind, oid = ref.split()
        check_text(name, terms)
        if kind == "tag":
            check_text(git("cat-file", "tag", oid).decode(), terms)
        if git("cat-file", "-t", oid + "^{}").strip() != b"commit":
            raise ValueError("unexpected ref target")
    commits = git("rev-list", "--all").decode().splitlines()
    for rev in commits:
        check_text(git("cat-file", "commit", rev).decode(), terms)
        scan(entries(git("ls-tree", "-rz", rev)))
    print(f"PASS · {len(files)} indexed files, {len(refs)} refs, {len(commits)} commits, {len(seen)} file versions")


def archive(path, digest, terms, compare):
    if path.stat().st_size > 128 * 1024 * 1024:
        raise ValueError("oversize archive")
    actual = sha(path.read_bytes())
    if digest and actual != digest.lower():
        raise ValueError("archive hash mismatch")
    tracked = index() if compare else {}
    with zipfile.ZipFile(path) as z:
        items = z.infolist()
        if z.comment or len(items) > 3000 or sum(f.file_size for f in items) > 128 * 1024 * 1024:
            raise ValueError("archive metadata or size")
        seen = set()
        roots = set()
        files = {}
        manifest = None
        for f in items:
            top, sep, name = f.filename.partition("/")
            if not sep or not re.fullmatch(r"augur-[0-9][0-9A-Za-z.-]*", top):
                raise ValueError("unexpected root")
            roots.add(top)
            normalized = unicodedata.normalize("NFC", name).casefold()
            if normalized in seen:
                raise ValueError("duplicate or case-colliding member")
            seen.add(normalized)
            if (
                f.is_dir()
                or f.flag_bits & 1
                or f.comment
                or f.extra
                or f.file_size > LIMIT
                or stat.S_IFMT(f.external_attr >> 16) not in (0, stat.S_IFREG)
            ):
                raise ValueError("unsupported member or metadata")
            data = z.read(f)
            inspect(name, data, terms)
            if name == "MANIFEST.sha256":
                manifest = data.decode()
                continue
            if compare and (name not in tracked or data != git("cat-file", "blob", tracked[name])):
                raise ValueError("archive differs from Git index")
            files[name] = sha(data)
        if len(roots) != 1 or not files or not manifest:
            raise ValueError("missing manifest or invalid root")
        expected = sorted(h + "  " + n for n, h in files.items())
        if sorted(manifest.splitlines()) != expected:
            raise ValueError("incomplete or incorrect manifest")
    print(f"PASS · {len(files)} payload files, SHA-256 {actual}")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--archive", type=Path)
    ap.add_argument("--sha256")
    ap.add_argument("--terms", type=Path, help="Private UTF-8 list, one literal per line, outside Git")
    ap.add_argument("--compare-index", action="store_true")
    a = ap.parse_args()
    if not a.archive and (a.sha256 or a.compare_index):
        ap.error("archive options require --archive")
    if a.archive and not (a.sha256 or a.compare_index):
        ap.error("provide --sha256 or --compare-index")
    terms = []
    if a.terms:
        terms = [t.strip().casefold() for t in a.terms.read_text(encoding="utf-8-sig").splitlines() if t.strip()]
        if not terms:
            raise ValueError("empty exclusion list")
    if a.archive:
        archive(a.archive, a.sha256, terms, a.compare_index)
    else:
        history(terms)
    if not terms:
        print("Generic checks only. Private terms and manual review remain outstanding.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, subprocess.CalledProcessError, zipfile.BadZipFile, UnicodeError):
        sys.exit("BLOCKED · unreadable input or unavailable Git history")
    except ValueError as e:
        sys.exit("BLOCKED · " + str(e))
