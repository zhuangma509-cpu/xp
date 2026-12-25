#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generate a deterministic manifest.sha256 without self-reference.

Hashes every regular file under ROOT except ROOT/manifest.sha256 and transient
cache/compiled artifacts. Format: '<sha256>  <relative/posix/path>'.
"""
from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def generate(root: Path):
    root = root.resolve()
    out = root / "manifest.sha256"
    files = []
    for p in root.rglob("*"):
        if not p.is_file():
            continue
        rel = p.relative_to(root)
        if p == out:
            continue
        if "__pycache__" in rel.parts:
            continue
        if p.suffix.lower() in (".pyc", ".pyo", ".vvp", ".dcp", ".bit"):
            continue
        files.append((rel.as_posix(), p))
    files.sort(key=lambda x: x[0])
    lines = [f"{sha256_file(p)}  {rel}" for rel, p in files]
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return len(files), out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(Path(__file__).resolve().parents[2]))
    args = ap.parse_args(argv)
    n, out = generate(Path(args.root))
    print(f"manifest written: {out} entries={n}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
