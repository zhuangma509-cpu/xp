#!/usr/bin/env python3
"""Regenerate manifest.sha256 for the Phase 4C package (relative POSIX paths)."""
from __future__ import annotations

import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def sha_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    mf = ROOT / "manifest.sha256"
    lines = []
    for p in sorted(ROOT.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(ROOT).as_posix()
        if rel == "manifest.sha256":
            continue
        lines.append(f"{sha_file(p)}  {rel}\n")
    mf.write_text("".join(lines), encoding="utf-8")
    print(f"wrote {mf} files={len(lines)} sha256={sha_file(mf)}")


if __name__ == "__main__":
    raise SystemExit(main())
