#!/usr/bin/env python3
"""Generate the 26 frozen Phase-3.5 input cases and independent Golden outputs.

Vectors and expected memory come from the validated Phase-2 integer model.
The digests are checked against qa/vectors.csv before any file is accepted.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "model"))
sys.path.insert(0, str(ROOT))

from phase2.chain_cases import (  # noqa: E402
    chain_case_suite,
    golden_for_case,
    random_chain_cases,
)


def write_words(path: Path, words) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if len(words) != 512:
        raise ValueError(f"expected 512 words, got {len(words)}")
    path.write_text("".join(f"{int(x):04x}\n" for x in words), encoding="ascii", newline="\n")


def words_digest(path: Path) -> str:
    toks = path.read_text(encoding="ascii").split()
    if len(toks) != 512 or not all(re.fullmatch(r"[0-9A-Fa-f]{4}", t) for t in toks):
        raise ValueError(f"invalid 512x4hex memory file: {path}")
    return hashlib.sha256(bytes.fromhex("".join(toks))).hexdigest()


def all_cases():
    cases = {}
    for name, qkv in chain_case_suite().items():
        cases[name] = qkv
    for group, n in (("near", 10), ("full", 2), ("constant_max", 2)):
        for cname, qkv in random_chain_cases(n, seed=20261220, group=group):
            cases[cname] = qkv
    return cases


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="runs/shared")
    ap.add_argument("--no-verify", action="store_true")
    args = ap.parse_args()
    out = Path(args.out)
    if not out.is_absolute():
        out = ROOT / out
    out.mkdir(parents=True, exist_ok=True)
    cases = all_cases()
    qa_rows = {}
    with (ROOT / "qa" / "vectors.csv").open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            qa_rows[r["case"]] = r
    manifest = {}
    for name, (q, k, v) in sorted(cases.items()):
        cdir = out / name
        for nm, arr in (("q", q), ("k", k), ("v", v)):
            write_words(cdir / f"{nm}.mem", [int(x) for x in arr.reshape(-1)])
        rec = {"case": name}
        for nm in ("q", "k", "v"):
            rec[f"{nm}_sha"] = words_digest(cdir / f"{nm}.mem")
        for exp, mode in ((0, "lut"), (1, "base2")):
            g = golden_for_case((q, k, v), mode)
            words = [int(x) for x in g["output"].reshape(-1)]
            ep = cdir / f"expected_e{exp}.mem"
            write_words(ep, words)
            digest = words_digest(ep)
            if digest != g["out_sha256"]:
                raise AssertionError(f"model digest mismatch {name} e{exp}")
            rec[f"e{exp}_sha"] = digest
        if not args.no_verify:
            qr = qa_rows.get(name)
            if qr is None:
                raise AssertionError(f"case {name} missing in qa/vectors.csv")
            for nm in ("q", "k", "v"):
                if rec[f"{nm}_sha"] != qr[f"{nm}_sha"]:
                    raise AssertionError(f"{name} {nm} digest differs from qa")
            for exp, field in ((0, "lut_sha"), (1, "base2_sha")):
                if rec[f"e{exp}_sha"] != qr[field]:
                    raise AssertionError(f"{name} e{exp} digest differs from qa")
        manifest[name] = rec
    if not args.no_verify:
        missing = set(qa_rows) - set(manifest)
        if missing:
            raise AssertionError(f"missing cases from qa: {sorted(missing)}")
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"OK: generated {len(manifest)} cases in {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
