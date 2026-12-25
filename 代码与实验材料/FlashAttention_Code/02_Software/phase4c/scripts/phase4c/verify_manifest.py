#!/usr/bin/env python3
"""Verify manifest.sha256 of the extracted Phase 4C package (relative paths)."""
from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def sha_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def verify(root: Path, manifest_name: str = "manifest.sha256") -> dict:
    mf = root / manifest_name
    expected = {}
    for line in mf.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.split(None, 1)
        if len(parts) != 2:
            raise ValueError(f"bad manifest line: {line}")
        digest, rel = parts
        rel = rel.lstrip("*")
        expected[rel.replace("\\", "/")] = digest.lower()
    actual = {}
    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(root).as_posix()
        if rel == manifest_name:
            continue
        actual[rel] = sha_file(p)
    missing = sorted(set(expected) - set(actual))
    extra = sorted(set(actual) - set(expected))
    bad = []
    for rel in sorted(set(expected) & set(actual)):
        if expected[rel] != actual[rel]:
            bad.append({"path": rel, "expected": expected[rel], "actual": actual[rel]})
    res = {
        "root": str(root),
        "manifest": manifest_name,
        "manifest_sha256": sha_file(mf),
        "files_expected": len(expected),
        "files_actual": len(actual),
        "missing": missing,
        "extra": extra,
        "bad": bad,
        "ok": not missing and not extra and not bad,
    }
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(ROOT))
    ap.add_argument("--manifest", default="manifest.sha256")
    args = ap.parse_args()
    r = verify(Path(args.root), args.manifest)
    import json
    print(json.dumps({k: v for k, v in r.items() if k != "root"}, indent=2))
    print("MANIFEST " + ("PASS" if r["ok"] else "FAIL"))
    return 0 if r["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
