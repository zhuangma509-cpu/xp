#!/usr/bin/env python3
"""Two isolated negative mutation tests (never touch formal rtl/ or synthesis).

1. Quantizer tie: remove the round-to-even tie condition in a copied enc8.
   Exhaustive UQ8.8 sweep must fail at the first even-LSB tie raw code (raw 19),
   reported by the checker at raw_index 19 / output edge 20.
2. Array channel order: reverse the K channel wiring in a copied tile4.
   A single 4x4 block must fail at the first emitted score, row 0 column 0,
   output edge 35.
The checker independently compares raw RTL output with the software model and
returns nonzero on every mismatch. Formal rtl/ hashes are checked unchanged.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[2]

def _wsl(p):
    s = str(Path(p).resolve())
    return "/mnt/" + s[0].lower() + s[2:].replace("\\", "/")

sys.path.insert(0, str(ROOT / "model"))
import fp8_model as FP8

MUT_ROOT = ROOT / "runs" / "negative_mutations"
FORMAL = {
    "rtl/fp8.v": ROOT / "rtl" / "fp8.v",
    "rtl/tile.v": ROOT / "rtl" / "tile.v",
    "tb/tb_enc8.v": ROOT / "tb" / "tb_enc8.v",
    "tb/tb_tile_stream.v": ROOT / "tb" / "tb_tile_stream.v",
}


def sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def wsl(cmd: str):
    t0 = time.time()
    p = subprocess.run(["wsl.exe", "-e", "bash", "-lc", cmd],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    return {"cmd": cmd, "rc": p.returncode, "stdout": p.stdout, "stderr": p.stderr,
            "elapsed_s": round(time.time() - t0, 3)}


def run_quant_tie_mutation():
    d = MUT_ROOT / "quant_tie"
    (d / "rtl").mkdir(parents=True, exist_ok=True)
    (d / "tb").mkdir(parents=True, exist_ok=True)
    fp8 = (ROOT / "rtl" / "fp8.v").read_text(encoding="utf-8")
    old = "wire up=norm[11] & ((|norm[10:0])|norm[12]);"
    new = "wire up=norm[11] & (|norm[10:0]); // MUTATION: even-LSB tie now truncates"
    if fp8.count(old) != 1:
        raise RuntimeError("quant mutation anchor not found exactly once")
    mut = fp8.replace(old, new)
    (d / "rtl" / "fp8.v").write_text(mut, encoding="utf-8")
    (d / "tb" / "tb_enc8.v").write_text((ROOT / "tb" / "tb_enc8.v").read_text(encoding="utf-8"), encoding="ascii")
    raw = np.arange(65536, dtype=np.uint16)
    expected = FP8.encode_uq88_e4_bitwise(raw)
    (d / "raw.txt").write_text("\n".join(f"{int(v):04x}" for v in raw) + "\n", encoding="ascii")
    (d / "expected.txt").write_text("\n".join(f"{int(v):02x}" for v in expected) + "\n", encoding="ascii")
    wd = _wsl(d)
    c = wsl(f"cd {wd} && iverilog -g2012 -o sim_mut tb/tb_enc8.v rtl/fp8.v")
    (d / "compile.log").write_text(c["stdout"] + c["stderr"], encoding="utf-8")
    if c["rc"] != 0:
        raise RuntimeError(f"mutation compile failed: {c}")
    s = wsl(f"cd {wd} && vvp sim_mut +N=65536 +IN=raw.txt +EXP=expected.txt +OUT=actual.txt")
    (d / "sim.log").write_text(s["stdout"] + s["stderr"], encoding="utf-8")
    # Independent checker: never trusts DUT/PASS text; compares raw output to model.
    actual = np.array([int(x, 16) for x in (d / "actual.txt").read_text().split()], dtype=np.uint8)
    errors = []
    first = None
    if actual.shape[0] != expected.shape[0]:
        errors.append({"type": "output_count", "expected": int(expected.shape[0]), "actual": int(actual.shape[0])})
    for i in range(min(len(actual), len(expected))):
        if actual[i] != expected[i]:
            errors.append({"raw_index": i, "raw_hex": f"{i:04x}", "output_edge": i + 1,
                           "expected_code": f"0x{int(expected[i]):02x}", "actual_code": f"0x{int(actual[i]):02x}"})
            if first is None:
                first = errors[-1]
    log_fail = ("FAIL enc8" in s["stdout"]) and ("MISMATCH" in s["stdout"])
    checker = {
        "name": "quant_tie_checker",
        "expected_location": {"raw_index": 19, "raw_hex": "0013", "output_edge": 20},
        "first_mismatch": first, "mismatch_count": len(errors), "sample_mismatches": errors[:5],
        "tb_reported_mismatch": log_fail,
        "expected_rc_nonzero": True,
        "checker_rc": 1 if errors else 0,
        "expected_error_at_expected_location": bool(
            first and first["raw_index"] == 19 and first["output_edge"] == 20),
    }
    (d / "checker.json").write_text(json.dumps(checker, indent=2) + "\n", encoding="utf-8")
    assert checker["checker_rc"] != 0 and checker["expected_error_at_expected_location"] and log_fail, checker
    return checker


def run_array_order_mutation():
    d = MUT_ROOT / "array_channel_order"
    (d / "rtl").mkdir(parents=True, exist_ok=True)
    (d / "tb").mkdir(parents=True, exist_ok=True)
    tile = (ROOT / "rtl" / "tile.v").read_text(encoding="utf-8")
    old = "dot8 #(1) pe(clk,rst_n,in_valid,q[8*r+:8],k[8*c+:8],"
    new = "dot8 #(1) pe(clk,rst_n,in_valid,q[8*r+:8],k[8*(N-1-c)+:8], // MUTATION: reversed K channel order"
    if tile.count(old) != 1:
        raise RuntimeError("tile mutation anchor not found exactly once")
    (d / "rtl" / "tile.v").write_text(tile.replace(old, new), encoding="utf-8")
    (d / "rtl" / "fp8.v").write_text((ROOT / "rtl" / "fp8.v").read_text(encoding="utf-8"), encoding="utf-8")
    (d / "tb" / "tb_tile_stream.v").write_text((ROOT / "tb" / "tb_tile_stream.v").read_text(encoding="utf-8"), encoding="utf-8")
    codes = np.load(ROOT / "results" / "codes.npy")
    # First Q/K block (rows 0..3) of sample 0, direct mode; 32 feature beats.
    q = codes[0, 0, 0:4, :]
    k = codes[0, 1, 0:4, :]
    qnan, qv = FP8.decode_e4_array(q)
    knan, kv = FP8.decode_e4_array(k)
    assert not qnan.any() and not knan.any()
    scores = (qv.astype(np.int64) @ kv.astype(np.int64).T).reshape(16)
    in_words = []
    for f in range(32):
        qw = sum(int(q[ch, f]) << (8 * ch) for ch in range(4))
        kw = sum(int(k[ch, f]) << (8 * ch) for ch in range(4))
        in_words.append((kw << 32) | qw)
    (d / "input.txt").write_text("\n".join(f"{w:08x}" for w in in_words) + "\n", encoding="ascii")
    (d / "expected_sum.txt").write_text("\n".join(f"{int(v) & ((1<<42)-1):011x}" for v in scores) + "\n", encoding="ascii")
    (d / "expected_err.txt").write_text("\n".join("0" for _ in range(4)) + "\n", encoding="ascii")
    wd = _wsl(d)
    c = wsl(f"cd {wd} && iverilog -g2012 -DTILEN=4 -DNBEATS=32 -o sim_mut tb/tb_tile_stream.v rtl/fp8.v rtl/tile.v")
    (d / "compile.log").write_text(c["stdout"] + c["stderr"], encoding="utf-8")
    if c["rc"] != 0:
        raise RuntimeError(f"mutation compile failed: {c}")
    s = wsl(f"cd {wd} && vvp sim_mut +IN=input.txt +EXP=expected_sum.txt +ERR=expected_err.txt +OUT=actual_rows.txt")
    (d / "sim.log").write_text(s["stdout"] + s["stderr"], encoding="utf-8")
    lines = (d / "actual_rows.txt").read_text().splitlines()
    errors = []
    first = None
    for li, ln in enumerate(lines):
        toks = ln.split()
        if len(toks) != 7:
            errors.append({"type": "row_format", "line": li})
            continue
        rid = int(toks[1])
        vals = [int(t, 16) for t in toks[3:]]
        for cidx, v in enumerate(vals):
            # sign-extend 42-bit
            sv = v - (1 << 42) if v >= (1 << 41) else v
            exp_i = (li * 4 + cidx)
            expv = int(scores[exp_i]) & ((1 << 42) - 1)
            if v != expv:
                rec = {"row_line": li, "row_id": rid, "col": cidx, "output_edge": 35 + li,
                       "expected_raw": expv, "actual_raw": v,
                       "expected_signed": int(scores[exp_i]), "actual_signed": sv}
                errors.append(rec)
                if first is None:
                    first = rec
    log_fail = ("FAIL tile_stream" in s["stdout"]) and ("MISMATCH" in s["stdout"])
    checker = {
        "name": "array_channel_order_checker",
        "expected_location": {"block": 0, "row": 0, "col": 0, "output_edge": 35},
        "first_mismatch": first, "mismatch_count": len(errors), "sample_mismatches": errors[:8],
        "tb_reported_mismatch": log_fail,
        "checker_rc": 1 if errors else 0,
        "expected_error_at_expected_location": bool(first and first["row_line"] == 0 and first["col"] == 0),
    }
    (d / "checker.json").write_text(json.dumps(checker, indent=2) + "\n", encoding="utf-8")
    assert checker["checker_rc"] != 0 and checker["expected_error_at_expected_location"] and log_fail, checker
    return checker


def main():
    MUT_ROOT.mkdir(parents=True, exist_ok=True)
    before = {k: sha(p) for k, p in FORMAL.items()}
    q = run_quant_tie_mutation()
    a = run_array_order_mutation()
    after = {k: sha(p) for k, p in FORMAL.items()}
    summary = {
        "schema": "phase4b_negative_mutations_v1",
        "formal_hashes_before": before,
        "formal_hashes_after": after,
        "formal_unchanged": before == after,
        "mutations_isolated_under": "runs/negative_mutations/",
        "not_used_in_synthesis": True,
        "cases": [q, a],
        "all_expected_failures_observed": bool(
            before == after and q["checker_rc"] != 0 and a["checker_rc"] != 0
            and q["expected_error_at_expected_location"] and a["expected_error_at_expected_location"]),
    }
    (MUT_ROOT / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: summary[k] for k in ["formal_unchanged", "all_expected_failures_observed"]}, indent=2))
    print("quant first:", q["first_mismatch"])
    print("array first:", a["first_mismatch"])
    return 0 if summary["all_expected_failures_observed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
