#!/usr/bin/env python3
"""Verify manifest.sha256 (relative POSIX paths, sha256sum text format)."""
from __future__ import annotations
import argparse
import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", default="manifest.sha256")
    ap.add_argument("--extra", action="store_true", help="also report files not listed in manifest")
    a = ap.parse_args()
    mp = ROOT / a.manifest if not Path(a.manifest).is_absolute() else Path(a.manifest)
    if not mp.is_file():
        print(f"FAIL manifest missing: {a.manifest}")
        return 1
    listed = {}
    bad = []
    for ln, line in enumerate(mp.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        if "  " not in line:
            bad.append({"line": ln, "reason": "format"})
            continue
        expect, rel = line.split("  ", 1)
        rel = rel.strip()
        if rel.startswith("/") or ":" in rel or "\\" in rel or rel.startswith("../"):
            bad.append({"line": ln, "path": rel, "reason": "not_relative_posix"})
            continue
        if rel in listed:
            bad.append({"line": ln, "path": rel, "reason": "duplicate"})
            continue
        listed[rel] = expect
        p = ROOT / rel
        if not p.is_file():
            bad.append({"line": ln, "path": rel, "reason": "missing"})
            continue
        got = sha(p)
        if got != expect:
            bad.append({"line": ln, "path": rel, "reason": "sha_mismatch", "expected": expect, "actual": got})
    extra = []
    if a.extra:
        for p in sorted(ROOT.rglob("*")):
            if p.is_file() and p.name != mp.name:
                rel = p.relative_to(ROOT).as_posix()
                if rel not in listed:
                    extra.append(rel)
    print(f"manifest={a.manifest} files={len(listed)} bad={len(bad)} extra={len(extra)}")
    for x in bad[:20]:
        print("BAD", x)
    for x in extra[:50]:
        print("EXTRA", x)
    if bad:
        return 1
    print("PASS manifest")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
