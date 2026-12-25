#!/usr/bin/env python3
"""Verify manifest.sha256 of an unpacked Phase-3.5 review archive."""
from __future__ import annotations

import hashlib
import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parents[1]).resolve()


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def main():
    mf = ROOT / "manifest.sha256"
    if not mf.exists():
        print(f"FAIL: manifest missing: {mf}")
        return 1
    listed = set()
    bad = []
    n = 0
    for ln in mf.read_text(encoding="utf-8").splitlines():
        if not ln.strip():
            continue
        want, rel = ln.split(None, 1)
        rel = rel.strip()
        if rel.startswith("/") or "\\" in rel or ".." in Path(rel).parts:
            bad.append(f"bad-relative-path:{rel}")
            continue
        p = (ROOT / rel).resolve()
        try:
            p.relative_to(ROOT)
        except ValueError:
            bad.append(f"path-escape:{rel}")
            continue
        if not p.exists():
            bad.append(f"missing:{rel}")
        elif sha256(p) != want:
            bad.append(f"hash-mismatch:{rel}")
        listed.add(rel)
        n += 1
    # Every delivered file except manifest and zip should be covered.
    for p in sorted(ROOT.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(ROOT).as_posix()
        if rel == "manifest.sha256" or (p.parent == ROOT and p.suffix.lower() == ".zip"):
            continue
        if rel not in listed:
            bad.append(f"unlisted:{rel}")
    print(f"manifest_entries={n} failures={len(bad)}")
    for b in bad[:50]:
        print("  " + b)
    print("MANIFEST_PASS" if not bad else "MANIFEST_FAIL")
    return 0 if not bad else 1


if __name__ == "__main__":
    raise SystemExit(main())
