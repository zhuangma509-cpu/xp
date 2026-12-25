#!/usr/bin/env python3
"""XSim full-flow evidence required by 5.2:
1. sample 0 direct: actual enc8 encodes all 512 Q + 512 K raw UQ8.8 values in
   one XSim run, stores its own output bytes, then feeds tile4 for all 16 blocks
   (256 scores). Wave (.wdb) and logs retained.
2. sample 0 mid: one tile4 block with explicit negative 42-bit two's-complement
   signed readback decode (row 0 col 0 is -196608 raw). Log/trace retained.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import sys
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "model"))
sys.path.insert(0, str(ROOT / "scripts" / "phase4b"))
import fp8_model as FP8
import xsim_runner as XR

RTL_FP8 = ROOT / "rtl" / "fp8.v"
RTL_TILE = ROOT / "rtl" / "tile.v"
TB_FLOW = ROOT / "tb" / "tb_enc_to_tile4.v"
TB_MID = ROOT / "tb" / "tb_tile4_mid_negative.v"
MASK42 = (1 << 42) - 1


def sha(p: Path) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def hex42(v: int) -> str:
    return f"{int(v) & MASK42:011x}"


def run_flow():
    d = ROOT / "runs" / "xsim" / "flows" / "enc8_to_tile4_sample0_direct"
    if d.exists():
        shutil.rmtree(d)
    d.mkdir(parents=True)
    raw200, _ = FP8.load_cases()
    raw_q = raw200[0, 0].reshape(-1)
    raw_k = raw200[0, 1].reshape(-1)
    raw = np.concatenate([raw_q, raw_k])
    exp_codes = FP8.encode_uq88_e4_bitwise(raw)
    qnan, qv = FP8.decode_e4_array(exp_codes[:512].reshape(16, 32))
    knan, kv = FP8.decode_e4_array(exp_codes[512:].reshape(16, 32))
    assert not qnan.any() and not knan.any()
    exp_mat = qv.astype(np.int64) @ kv.astype(np.int64).T
    model = np.load(ROOT / "results" / "model.npy")
    assert np.array_equal(exp_mat, model[0, 0])
    (d / "raw_qk.txt").write_text("\n".join(f"{int(v):04x}" for v in raw) + "\n", encoding="ascii")
    (d / "expected_codes.txt").write_text("\n".join(f"{int(v):02x}" for v in exp_codes) + "\n", encoding="ascii")
    # block-major expected order used by the TB: qb, kb, r, c
    exp_lines = []
    for qb in range(4):
        for kb in range(4):
            for r in range(4):
                for c in range(4):
                    exp_lines.append(hex42(exp_mat[qb * 4 + r, kb * 4 + c]))
    (d / "expected_scores.txt").write_text("\n".join(exp_lines) + "\n", encoding="ascii")
    inputs = [d / "raw_qk.txt", d / "expected_codes.txt", d / "expected_scores.txt"]
    res = XR.run_case("flow_enc_to_tile4", d, [TB_FLOW, RTL_FP8, RTL_TILE], "tb_enc_to_tile4",
                      plusargs=["RAW=raw_qk.txt", "CODES=expected_codes.txt", "EXP=expected_scores.txt",
                                "OUT=flow_trace.txt"], inputs=inputs, wave=True, timeout=900)
    log = (res["sim"].get("stdout", "") or "") + (res["sim"].get("stderr", "") or "")
    (d / "sim.log").write_text(log, encoding="utf-8")
    passed = "PASS enc_to_tile4" in log and "ENC_PHASE PASS" in log
    trace = (d / "flow_trace.txt").read_text().splitlines() if (d / "flow_trace.txt").is_file() else []
    rows = [ln for ln in trace if ln and not ln.startswith("ENC_PHASE")]
    valid_rows = 0
    err = 0
    got = []
    for ln in rows:
        toks = ln.split()
        if len(toks) == 8 and toks[1] == "1":
            valid_rows += 1
            got.extend(int(t, 16) for t in toks[4:8])
    expected_flat = []
    for qb in range(4):
        for kb in range(4):
            for r in range(4):
                for c in range(4):
                    expected_flat.append(int(exp_mat[qb * 4 + r, kb * 4 + c]) & MASK42)
    matched = got == expected_flat
    info = {
        "test": "enc8_to_tile4_sample0_direct", "simulator": "XSim 2018.1",
        "sample": "sample", "case_index": 0, "mode": "direct",
        "flow": "actual enc8 encode 1024 raw codes -> TB byte buffers -> tile4 16 blocks x 32 beats",
        "pass_in_log": passed, "valid_rows": valid_rows, "scores_checked": len(got),
        "expected_scores": 256, "values_match_independent_model": matched,
        "rc": res["sim"].get("rc"),
        "inputs_sha256": {p.name: sha(p) for p in inputs},
        "trace_sha256": sha(d / "flow_trace.txt") if (d / "flow_trace.txt").is_file() else None,
        "rtl_sha256": {"rtl/fp8.v": sha(RTL_FP8), "rtl/tile.v": sha(RTL_TILE)},
        "tb_sha256": sha(TB_FLOW),
        "wave_files": [x for x in res.get("copied", []) if x.endswith(".wdb")],
        "wave_sha256": {x: sha(d / x) for x in res.get("copied", []) if (d / x).is_file() and x.endswith(".wdb")},
        "log_snippet": [ln for ln in log.splitlines() if "PASS" in ln or "FAIL" in ln or "MISMATCH" in ln][:10],
    }
    (d / "run.json").write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
    if not (passed and matched and valid_rows == 64 and len(got) == 256):
        raise RuntimeError(f"flow failed: {info}")
    return info


def run_mid_negative():
    d = ROOT / "runs" / "xsim" / "flows" / "mid_negative_readback_sample0"
    if d.exists():
        shutil.rmtree(d)
    d.mkdir(parents=True)
    codes = np.load(ROOT / "results" / "codes.npy")
    mid = np.load(ROOT / "results" / "mid.npy")
    q = codes[0, 0, 0:4, :]
    k = mid[0, 0:4, :]
    model = np.load(ROOT / "results" / "model.npy")
    exp = model[1, 0, 0:4, 0:4]
    in_words = []
    for f in range(32):
        qw = sum(int(q[ch, f]) << (8 * ch) for ch in range(4))
        kw = sum(int(k[ch, f]) << (8 * ch) for ch in range(4))
        in_words.append((kw << 32) | qw)
    (d / "input_mid_block0.txt").write_text("\n".join(f"{w:016x}" for w in in_words) + "\n", encoding="ascii")
    (d / "expected_sum.txt").write_text("\n".join(hex42(int(v)) for v in exp.reshape(-1)) + "\n", encoding="ascii")
    inputs = [d / "input_mid_block0.txt", d / "expected_sum.txt"]
    res = XR.run_case("flow_mid_negative", d, [TB_MID, RTL_FP8, RTL_TILE], "tb_tile4_mid_negative",
                      plusargs=["IN=input_mid_block0.txt", "EXP=expected_sum.txt", "TRACE=trace.txt"],
                      inputs=inputs, wave=True, timeout=600)
    log = (res["sim"].get("stdout", "") or "") + (res["sim"].get("stderr", "") or "")
    (d / "sim.log").write_text(log, encoding="utf-8")
    passed = "PASS tile4_mid_negative" in log
    trace = (d / "trace.txt").read_text().splitlines() if (d / "trace.txt").is_file() else []
    signed_lines = [ln for ln in trace if ln.startswith("SIGNED_READBACK")]
    row_lines = [ln for ln in trace if ln.startswith("ROW")]
    first_example = next((ln for ln in signed_lines if "row=0 col=0" in ln), None)
    expected_signed = int(exp[0, 0])
    info = {
        "test": "mid_negative_readback_sample0", "simulator": "XSim 2018.1",
        "sample": "sample", "case_index": 0, "mode": "mid",
        "block": {"q_block": 0, "k_block": 0},
        "pass_in_log": passed, "rc": res["sim"].get("rc"),
        "row_lines": len(row_lines), "signed_readback_lines": len(signed_lines),
        "first_negative_example": first_example,
        "expected_row0_col0_signed": expected_signed,
        "example_matches_model": bool(first_example and f"signed={expected_signed}" in first_example),
        "signed_examples": signed_lines[:8],
        "inputs_sha256": {p.name: sha(p) for p in inputs},
        "trace_sha256": sha(d / "trace.txt") if (d / "trace.txt").is_file() else None,
        "rtl_sha256": {"rtl/fp8.v": sha(RTL_FP8), "rtl/tile.v": sha(RTL_TILE)},
        "tb_sha256": sha(TB_MID),
        "wave_files": [x for x in res.get("copied", []) if x.endswith(".wdb")],
        "log_snippet": [ln for ln in log.splitlines() if "PASS" in ln or "FAIL" in ln or "MISMATCH" in ln or "SIGNED_READBACK" in ln][:12],
    }
    (d / "run.json").write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
    if not (passed and info["example_matches_model"] and len(row_lines) == 4 and len(signed_lines) > 0):
        raise RuntimeError(f"mid negative flow failed: {info}")
    return info


def main():
    f = run_flow()
    m = run_mid_negative()
    out = {"flow": f, "mid_negative": m,
           "all_pass": bool(f["pass_in_log"] and f["values_match_independent_model"]
                            and m["pass_in_log"] and m["example_matches_model"])}
    (ROOT / "reports" / "xsim_flows.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"flow_pass": f["pass_in_log"], "flow_scores": f["scores_checked"],
                      "flow_wave": f["wave_files"], "mid_pass": m["pass_in_log"],
                      "mid_example": m["first_negative_example"]}, indent=2))
    return 0 if out["all_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
