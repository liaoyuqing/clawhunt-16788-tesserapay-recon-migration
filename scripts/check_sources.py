#!/usr/bin/env python3
"""Verify docs/provenance.md against the repository tree.

Checks per-file author/source/licence/sha256 rows for every tracked file
(evidence under reports/ and the provenance document itself are excluded),
licence policy for self-written vs upstream notice files, required packaged
artifacts and absence of high-confidence real-secret patterns.

Exit 0 prints: PROVENANCE PASS files=<n> upstream_notices=<n>
"""
import hashlib
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PROV = REPO / "docs" / "provenance.md"
EXCLUDE_DIRS = {".git", "reports", "__pycache__", ".pytest_cache", "_scratch", "node_modules"}
EXCLUDE_FILES = {"docs/provenance.md"}
SELF_LICENSE = "Apache-2.0"
UPSTREAM_LICENSES = {"PostgreSQL", "GPL-2.0", "PSF-2.0", "LGPL-3.0-or-later", "MIT", "Ubuntu-mixed"}


def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def tracked_files():
    out = []
    for p in sorted(REPO.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(REPO).as_posix()
        parts = rel.split("/")
        if any(part in EXCLUDE_DIRS for part in parts):
            continue
        if rel in EXCLUDE_FILES or rel.endswith(".pyc"):
            continue
        out.append(rel)
    return out


def main():
    errors = []
    if not PROV.exists():
        print("PROVENANCE FAIL missing docs/provenance.md")
        return 1
    text = PROV.read_text(encoding="utf-8")
    rows = {}
    for line in text.splitlines():
        if not line.startswith("| ") or line.startswith("| ---") or line.startswith("| path "):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) != 5:
            continue
        path, author, source, lic, digest = cells
        path = path.strip("\x60")
        if path in rows:
            errors.append("duplicate provenance row: " + path)
        rows[path] = {"author": author, "source": source, "license": lic, "sha256": digest}

    files = tracked_files()
    for rel in files:
        if rel not in rows:
            errors.append("missing provenance row: " + rel)
            continue
        rec = rows[rel]
        actual = sha(REPO / rel)
        if rec["sha256"] != actual:
            errors.append("sha256 mismatch: %s recorded=%s actual=%s" % (rel, rec["sha256"], actual))
        if not rec["author"] or not rec["source"] or not rec["license"]:
            errors.append("empty author/source/license: " + rel)
        if rel.startswith("docs/licenses/"):
            if rec["license"] not in UPSTREAM_LICENSES or not rec["author"].startswith("Upstream"):
                errors.append("bad upstream licence row: " + rel)
        else:
            if rec["license"] != SELF_LICENSE or "AlpineForge" not in rec["author"]:
                errors.append("bad self-written licence/author row: " + rel)
    for rel in rows:
        if rel not in files:
            errors.append("stale provenance row for missing file: " + rel)

    required = ["task.toml", "instruction.md", "TASK.md", "README.md", "LICENSE", "THIRD_PARTY.md", "environment/Dockerfile", "environment/schemas/v3.sql", "environment/schemas/v1.mysql.sql", "environment/scripts/seedgen.py", "verifier/check_env.sh", "verifier/grade.sh", "checkpoints/checkpoints.json", "docs/phases.md", "docs/dependency-graph.svg", "docs/migration-plan.md", "docs/provenance.md", "reports/checkpoints.json", "reports/mutation.json"]
    for rel in required:
        if not (REPO / rel).exists():
            errors.append("required artifact missing: " + rel)
    tests = sorted((REPO / "tests").glob("test_*.py"))
    if len(tests) != 7:
        errors.append("expected 7 pytest modules, found %d" % len(tests))
    sol = sorted((REPO / "solution" / "tesserarecon").glob("*.py"))
    if len(sol) < 10:
        errors.append("reference solution looks incomplete: %d modules" % len(sol))
    notices = sorted((REPO / "docs" / "licenses").glob("*.copyright.txt"))
    if len(notices) < 6:
        errors.append("third-party copyright notices missing: %d" % len(notices))

    tb = (REPO / "THIRD_PARTY.md").read_text(encoding="utf-8").lower()
    for kw in ("synthetic", "fictional", "ai model training", "gpl-2.0", "postgresql license", "mit"):
        if kw not in tb:
            errors.append("THIRD_PARTY.md lacks declaration: " + kw)
    lic_text = (REPO / "LICENSE").read_text(encoding="utf-8")
    for kw in ("Apache License, Version 2.0", "AI model training", "perpetual", "synthetic"):
        if kw.lower() not in lic_text.lower():
            errors.append("LICENSE lacks grant clause: " + kw)

    secret_patterns = [r"-----BEGIN [A-Z ]*PRIVATE KEY-----", r"AKIA[0-9A-Z]{16}", r"sk-[A-Za-z0-9]{24,}", r"ghp_[A-Za-z0-9]{30,}", r"xox[baprs]-[A-Za-z0-9-]{20,}"]
    for rel in files:
        p = REPO / rel
        try:
            body = p.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        if rel in ("scripts/check_sources.py", "docs/provenance.md"):
            continue
        for pat in secret_patterns:
            if re.search(pat, body):
                errors.append("credential-like pattern %s in %s" % (pat, rel))

    if errors:
        for e in errors:
            print("PROVENANCE ERROR " + e)
        print("PROVENANCE FAIL errors=%d" % len(errors))
        return 1
    print("PROVENANCE PASS files=%d upstream_notices=%d required=%d" % (len(files), len(notices), len(required)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
