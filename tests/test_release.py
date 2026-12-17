"""Gate 6 — release integrity: build the real archive and inspect it (reviewer finding P0-4).

v0.2.8: the private identifiers a release must exclude are held by the maintainer outside the repository
(AUGUR_PRIVATE_TERMS; see scripts/verify_dist.py). The negative tests below therefore use invented terms and
a workspace URL on the reserved .invalid domain, so they prove the detection works without naming anything
real. Synthetic credential fixtures are assembled at run time, so no key-shaped literal is stored in source;
they exist only to prove the verifier rejects them.
"""

import shutil
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from build_dist import build, select  # noqa: E402
from verify_dist import load_private_terms, verify  # noqa: E402

# Invented for these tests; they name nothing real.
SYNTHETIC_TERMS = ["Quillfeather Partners", "workspace.example.invalid"]
# Synthetic local paths, assembled at run time so this file itself contains none.
FAKE_HOME = "/".join(["", "home", "someone", "notes"])
FAKE_WINDOWS = "\\".join(["C:", "Users", "someone", "Desktop"])
FAKE_SANDBOX = "/".join(["", "mnt", "user" + "-data", "x"])


def _copy_project(tmp_path):
    proj = tmp_path / "proj"
    for p in select(ROOT):
        dst = proj / p.relative_to(ROOT)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, dst)
    return proj


def _terms_file(tmp_path):
    f = tmp_path / "private-terms.txt"
    f.write_text("# synthetic test terms\n" + "\n".join(SYNTHETIC_TERMS) + "\n")
    return load_private_terms(f)


@pytest.fixture(scope="module")
def archive(tmp_path_factory):
    return build(ROOT, tmp_path_factory.mktemp("dist"))


def test_built_archive_passes_policy(archive):
    # With the maintainer's terms file (AUGUR_PRIVATE_TERMS) the private-term check runs too; without it, the
    # generic checks still run and the private-term check is reported NOT RUN by the gate, never as passed.
    assert verify(archive, ROOT, private_terms=load_private_terms()) == []


def test_archive_contains_no_private_or_data_files(archive):
    names = zipfile.ZipFile(archive).namelist()
    assert not [n for n in names if "/council/" in n or n.endswith(".parquet") or n.endswith("/.env")]


def test_regression_planted_private_file_is_caught(tmp_path):
    """Copy the project, plant a private council note *and* sneak it into the allowlist: must fail."""
    proj = _copy_project(tmp_path)
    (proj / "council").mkdir()
    (proj / "council" / "NOTES.md").write_text(
        f"Quillfeather Partners review, see https://workspace.example.invalid/p/abc and {FAKE_HOME}\n"
    )
    with open(proj / "release" / "allowlist.txt", "a") as f:
        f.write("\ncouncil/*.md\n")
    arch = build(proj, tmp_path / "dist")
    problems = verify(arch, proj, private_terms=_terms_file(tmp_path))
    assert any("forbidden path: council/NOTES.md" in p for p in problems)
    assert any("forbidden content in council/NOTES.md" in p for p in problems)  # the local path, generic rule
    assert "private term #1 in council/NOTES.md" in problems and "private term #2 in council/NOTES.md" in problems
    assert not any(term.casefold() in p.casefold() for p in problems for term in SYNTHETIC_TERMS)  # never echoed


def test_private_terms_have_no_exemptions(tmp_path):
    """The pattern scan exempts the policy file; the private-term scan exempts nothing (v0.2.8)."""
    proj = _copy_project(tmp_path)
    with open(proj / "release" / "policy.toml", "a") as f:
        f.write("\n# Quillfeather Partners\n")
    problems = verify(build(proj, tmp_path / "dist"), proj, private_terms=_terms_file(tmp_path))
    assert "private term #1 in release/policy.toml" in problems
    # The only other member carrying the invented terms is this test file, where they are defined.
    assert all(
        p == "private term #1 in release/policy.toml" or p.endswith(" in tests/test_release.py") for p in problems
    )


def test_private_terms_in_member_names_are_caught(tmp_path):
    proj = _copy_project(tmp_path)
    (proj / "docs" / "quillfeather-partners-notes.md").write_text("plain\n")
    (proj / "release" / "allowlist.txt").write_text(
        (proj / "release" / "allowlist.txt").read_text() + "\ndocs/quillfeather-partners-notes.md\n"
    )
    terms = load_private_terms(_write(tmp_path / "t.txt", "quillfeather-partners\n"))
    problems = verify(build(proj, tmp_path / "dist"), proj, private_terms=terms)
    assert "private term #1 in docs/quillfeather-partners-notes.md" in problems


def _write(path, text):
    path.write_text(text)
    return path


def test_without_terms_file_generic_checks_still_run(tmp_path, monkeypatch):
    monkeypatch.delenv("AUGUR_PRIVATE_TERMS", raising=False)
    assert load_private_terms() is None
    proj = _copy_project(tmp_path)
    (proj / "docs" / "local.md").write_text(f"Copied from {FAKE_WINDOWS} and {FAKE_SANDBOX}\n")
    (proj / "release" / "allowlist.txt").write_text(
        (proj / "release" / "allowlist.txt").read_text() + "\ndocs/local.md\n"
    )
    problems = verify(build(proj, tmp_path / "dist"), proj)
    assert len([p for p in problems if "forbidden content in docs/local.md" in p]) == 2


def test_regression_secret_in_source_is_caught(tmp_path):
    proj = _copy_project(tmp_path)
    leak = proj / "src" / "augur" / "leak.py"
    # Synthetic credential fixture, assembled at run time (no key-shaped literal in this source file).
    fake = "abcdef0123456789" * 2
    leak.write_text(f'KEY = "{fake}"\n')
    problems = verify(build(proj, tmp_path / "dist"), proj)
    assert any("leak.py" in p for p in problems)


def test_allowlist_excludes_files_gitignore_would_also_exclude():
    rels = {p.relative_to(ROOT).as_posix() for p in select(ROOT)}
    assert not any(r.startswith(("dist/", "council/", "data/cache/x")) for r in rels)
    assert "src/augur/__init__.py" in rels and "release/allowlist.txt" in rels


def test_build_is_reproducible(tmp_path):
    a = build(ROOT, tmp_path / "a").read_bytes()
    b = build(ROOT, tmp_path / "b").read_bytes()
    assert a == b
