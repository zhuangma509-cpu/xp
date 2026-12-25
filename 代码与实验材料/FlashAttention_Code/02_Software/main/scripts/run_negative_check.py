#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Isolated negative check: flip 1 expected word on a copy and verify comparator fails with first mismatch.

Original official inputs and reference files are never modified.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True

CAND_ROOT = Path(__file__).resolve().parents[1]


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Negative check: tamper one word on isolated copy")
    ap.add_argument("--mode", choices=["lut", "base2"], default="lut")
    ap.add_argument("--flip-index", type=int, default=257)
    ap.add_argument("--rtl-output", default="", help="Optional existing rtl_output.mem to compare against tampered expected")
    ap.add_argument("--report", default="")
    args = ap.parse_args(argv)

    protected = [
        CAND_ROOT / "official" / "code" / "build" / "q.mem",
        CAND_ROOT / "official" / "code" / "build" / "k.mem",
        CAND_ROOT / "official" / "code" / "build" / "v.mem",
        CAND_ROOT / "official" / "code" / "tb" / "tb_flash_attention.v",
        CAND_ROOT / "official" / "code" / "rtl" / "simple_sram_8port.v",
    ]
    before = {str(p.relative_to(CAND_ROOT).as_posix()): sha256_file(p) for p in protected}

    ref_py = CAND_ROOT / "model" / "phase3" / "reference.py"
    with tempfile.TemporaryDirectory(prefix="fa_cand_neg_") as td:
        work = Path(td)
        for nm in ("q.mem", "k.mem", "v.mem"):
            shutil.copy2(CAND_ROOT / "official" / "code" / "build" / nm, work / nm)
        exp_path = work / "expected.mem"
        subprocess.run([
            sys.executable, "-B", str(ref_py),
            "--q", str(work / "q.mem"),
            "--k", str(work / "k.mem"),
            "--v", str(work / "v.mem"),
            "--mode", args.mode,
            "--write-expected", str(exp_path),
        ], cwd=str(CAND_ROOT), check=True, capture_output=True, text=True)

        # Build mutated output copy (either from real rtl_output or from clean expected)
        src_words = Path(args.rtl_output).read_text(encoding="utf-8").splitlines() if args.rtl_output else exp_path.read_text(encoding="utf-8").splitlines()
        src_words = [w.strip() for w in src_words if w.strip()]
        idx = args.flip_index
        orig_word = int(src_words[idx], 16)
        mut_word = orig_word ^ 0x0001
        mut_words = list(src_words)
        mut_words[idx] = f"{mut_word:04x}"
        mut_path = work / "mutated_output.mem"
        mut_path.write_text("\n".join(mut_words) + "\n", encoding="ascii")

        rep_path = work / "neg_check.json"
        p = subprocess.run([
            sys.executable, "-B", str(ref_py),
            "--q", str(work / "q.mem"),
            "--k", str(work / "k.mem"),
            "--v", str(work / "v.mem"),
            "--mode", args.mode,
            "--output", str(mut_path),
            "--report", str(rep_path),
        ], cwd=str(CAND_ROOT), capture_output=True, text=True)
        chk = json.loads(rep_path.read_text(encoding="utf-8"))

    after = {str(p.relative_to(CAND_ROOT).as_posix()): sha256_file(p) for p in protected}
    untouched = (before == after)
    oc = chk.get("output_check", {})
    fm = oc.get("first_mismatch") or {}
    ok = (
        p.returncode != 0
        and chk.get("status") == "FAIL"
        and oc.get("mismatches") == 1
        and fm.get("index") == idx
        and fm.get("expected") == orig_word
        and fm.get("got") == mut_word
        and untouched
    )
    out = {
        "status": "PASS" if ok else "FAIL",
        "mode": args.mode,
        "flip_index": idx,
        "orig_word_hex": f"{orig_word:04x}",
        "mutated_word_hex": f"{mut_word:04x}",
        "comparator_rc": p.returncode,
        "comparator_status": chk.get("status"),
        "observed_mismatches": oc.get("mismatches"),
        "observed_first_mismatch": fm,
        "originals_untouched": untouched,
    }
    if args.report:
        Path(args.report).write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(out, indent=2, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
