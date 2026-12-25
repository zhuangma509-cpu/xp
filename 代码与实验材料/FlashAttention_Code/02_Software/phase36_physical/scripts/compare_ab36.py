#!/usr/bin/env python3
"""Compare protected inputs between package pass A and pass B."""
from __future__ import annotations

import argparse
import hashlib
import zipfile
from pathlib import Path

PROTECTED_PREFIXES = (
    "rtl/", "model/", "verification/", "manifests/", "constraints/",
    "scripts/", "qa36/", "official/", "runs/_unit_vectors/",
)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def scan(zp: Path):
    data = {}
    with zipfile.ZipFile(zp) as zf:
        names = zf.namelist()
        bad = [n for n in names if n.startswith("/") or ".." in Path(n).parts or "\\" in n]
        nested = [n for n in names if n.lower().endswith(".zip")]
        for n in names:
            if n == "manifest.sha256":
                continue
            if not any(n.startswith(p) for p in PROTECTED_PREFIXES):
                continue
            data[n] = sha256_bytes(zf.read(n))
    return data, bad, nested, len(names)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("a")
    ap.add_argument("b")
    ap.add_argument("--report")
    args = ap.parse_args()
    da, bada, nesta, na = scan(Path(args.a))
    db, badb, nestb, nb = scan(Path(args.b))
    only_a = sorted(set(da) - set(db))
    only_b = sorted(set(db) - set(da))
    diff = sorted(k for k in set(da) & set(db) if da[k] != db[k])
    ok = not (only_a or only_b or diff or bada or badb or nesta or nestb)
    lines = [
        f"A={args.a} entries={na}",
        f"B={args.b} entries={nb}",
        f"protected_files_A={len(da)} protected_files_B={len(db)}",
        f"only_A={len(only_a)} only_B={len(only_b)} hash_mismatch={len(diff)}",
        f"unsafe_paths_A={len(bada)} unsafe_paths_B={len(badb)} nested_zip_A={len(nesta)} nested_zip_B={len(nestb)}",
        f"RESULT={'PASS' if ok else 'FAIL'}",
    ]
    for label, items in (("ONLY_A", only_a), ("ONLY_B", only_b), ("MISMATCH", diff)):
        for item in items[:50]:
            lines.append(f"{label} {item}")
    text = "\n".join(lines) + "\n"
    print(text, end="")
    if args.report:
        p = Path(args.report)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    main()
