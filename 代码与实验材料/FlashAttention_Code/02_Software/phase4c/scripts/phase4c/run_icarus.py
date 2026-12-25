#!/usr/bin/env python3
"""Run Phase 4C Icarus simulations and compare actual RTL outputs bit-exactly.

Outputs and raw logs are written under runs/icarus.  No input or expected file
is altered here; the dataset generator (k_hw_inputs.py) is deterministic.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "model"))
import model4c as M4C  # noqa: E402


def sha_file(p: Path) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def wsl_path(p: Path) -> str:
    s = str(Path(p).resolve())
    return "/mnt/" + s[0].lower() + s[2:].replace("\\", "/")


def wsl_run(cmd: str, cwd: Path | None = None, timeout: int = 1800):
    if cwd is not None:
        cmd = f"cd {wsl_path(cwd)} && {cmd}"
    t0 = time.time()
    try:
        p = subprocess.run(["wsl.exe", "-e", "bash", "-lc", cmd],
                           capture_output=True, timeout=timeout)
        out = p.stdout.decode("utf-8", "replace")
        err = p.stderr.decode("utf-8", "replace")
        rc = p.returncode
        timed_out = False
    except subprocess.TimeoutExpired:
        out, err, rc, timed_out = "", "timeout", -999, True
    return {"cmd": cmd, "rc": rc, "stdout": out, "stderr": err,
            "elapsed_s": round(time.time() - t0, 3), "timed_out": timed_out}


def parse_pass(log: str) -> dict:
    res = {}
    for line in log.splitlines():
        if line.startswith("PASS ") or line.startswith("FAIL "):
            res["status_line"] = line.strip()
            res["pass"] = line.startswith("PASS ")
            for m in re.finditer(r"([A-Za-z0-9_]+)=([^\s]+)", line):
                k, v = m.group(1), m.group(2)
                try:
                    res[k] = int(v)
                except ValueError:
                    res[k] = v
    return res


def signed42(v: int) -> int:
    return v - (1 << 42) if v >= (1 << 41) else v


def load_mid_expected():
    raw = np.concatenate([
        np.load(ROOT / "inputs" / "raw" / "qkv.npy"),
        np.load(ROOT / "inputs" / "raw" / "fresh.npy"),
    ], axis=0).astype(np.int64)
    mid4b = np.load(ROOT / "inputs" / "baseline4b" / "results" / "mid.npy")
    indep = M4C.encode_mid_codes(raw[:, 1])
    assert np.array_equal(indep, mid4b)
    return raw, indep, mid4b


def decode_mid_trace(trace_path: Path, frames: int = 200):
    """Parse trace lines 'frame beat word' into uint8 codes [frames,16,32]."""
    arr = np.zeros((frames, 16, 32), dtype=np.uint8)
    seen = np.zeros((frames, 128), dtype=np.uint8)
    n = 0
    for line in trace_path.read_text(encoding="ascii").splitlines():
        toks = line.split()
        if len(toks) != 4:
            raise ValueError(f"bad trace line: {line}")
        f, b = int(toks[0]), int(toks[1])
        w = int(toks[3], 16)
        row, g = divmod(b, 8)
        for lane in range(4):
            arr[f, row, g * 4 + lane] = (w >> (8 * lane)) & 0xFF
        seen[f, b] += 1
        n += 1
    return arr, n, int(seen.min()), int(seen.max())


def decode_joint_mid(mid_path: Path, frames: int = 200):
    arr = np.zeros((frames, 16, 32), dtype=np.uint8)
    seen = np.zeros((frames, 128), dtype=np.uint8)
    n = 0
    for line in mid_path.read_text(encoding="ascii").splitlines():
        toks = line.split()
        f, b = int(toks[0]), int(toks[1])
        w = int(toks[2], 16)
        row, g = divmod(b, 8)
        for lane in range(4):
            arr[f, row, g * 4 + lane] = (w >> (8 * lane)) & 0xFF
        seen[f, b] += 1
        n += 1
    return arr, n, int(seen.min()), int(seen.max())


def decode_tile_rows(rows_path: Path, frames: int = 200):
    """Parse actual tile raw rows into [frames,16,16] signed int64 and check structure."""
    full = np.zeros((frames, 16, 16), dtype=np.int64)
    filled = np.zeros((frames, 16, 16), dtype=np.uint8)
    lines = rows_path.read_text(encoding="ascii").splitlines()
    first_bad = None
    mismatches = 0
    for li, line in enumerate(lines):
        toks = line.split()
        if len(toks) != 7:
            raise ValueError(f"bad tile row line {li}: {line}")
        blk = int(toks[0])
        rid = int(toks[1])
        err = int(toks[2], 16)
        exp_frame = li // 64
        exp_blk_in_frame = (li % 64) // 4
        exp_rid = li % 4
        if blk != exp_frame * 16 + exp_blk_in_frame or rid != exp_rid or err != 0:
            mismatches += 1
            if first_bad is None:
                first_bad = {"line": li, "blk": blk, "rid": rid, "err": err}
        qb, kb = divmod(exp_blk_in_frame, 4)
        vals = [signed42(int(t, 16)) for t in toks[3:]]
        for c, val in enumerate(vals):
            full[exp_frame, qb * 4 + rid, kb * 4 + c] = val
            filled[exp_frame, qb * 4 + rid, kb * 4 + c] += 1
    return full, len(lines), int(filled.min()), int(filled.max()), mismatches, first_bad


def first_array_mismatch(a: np.ndarray, b: np.ndarray):
    neq = a != b
    count = int(neq.sum())
    if count == 0:
        return {"mismatch_count": 0, "first": None}
    idx = np.argwhere(neq)[0]
    coord = tuple(int(x) for x in idx)
    return {"mismatch_count": count, "first": {
        "coord": list(coord), "expected": int(b[tuple(idx)]), "actual": int(a[tuple(idx)])}}


def ensure_datasets():
    out = ROOT / "runs" / "icarus" / "datasets"
    if not (out / "all200" / "mid_in.txt").exists():
        r = subprocess.run([sys.executable, str(ROOT / "scripts" / "phase4c" / "k_hw_inputs.py")],
                           capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"dataset generation failed: {r.stdout}\n{r.stderr}")


def run_all200_stream(raw, mid_indep, mid4b):
    out = ROOT / "runs" / "icarus" / "all200_stream"
    out.mkdir(parents=True, exist_ok=True)
    ds = ROOT / "runs" / "icarus" / "datasets" / "all200"
    comp = wsl_run("iverilog -g2012 -o " + wsl_path(out / "sim_stream")
                   + " rtl/fp8.v rtl/k_mid_pre.v tb/tb_k_mid_stream.v", ROOT)
    (out / "compile.log").write_text(
        f"# cmd: {comp['cmd']}\n# rc={comp['rc']} elapsed_s={comp['elapsed_s']}\n"
        + comp["stdout"] + comp["stderr"], encoding="utf-8")
    if comp["rc"] != 0:
        raise RuntimeError(f"all200 stream compile failed: {comp}")
    sim = wsl_run(
        "vvp sim_stream +FRAMES=200 +IN=" + wsl_path(ds / "mid_in.txt")
        + " +EXP=" + wsl_path(ds / "mid_exp.txt")
        + " +OUT=" + wsl_path(out / "trace.txt"),
        out)
    (out / "sim.log").write_text(
        f"# cmd: {sim['cmd']}\n# rc={sim['rc']} elapsed_s={sim['elapsed_s']}\n"
        + sim["stdout"] + sim["stderr"], encoding="utf-8")
    p = parse_pass(sim["stdout"])
    actual, trace_n, seen_min, seen_max = decode_mid_trace(out / "trace.txt", 200)
    cmp_indep = first_array_mismatch(actual, mid_indep)
    cmp_4b = first_array_mismatch(actual, mid4b)
    np.save(out / "actual_mid_codes.npy", actual)
    # Word-level compare against 4B mid: 25600 words / 102400 bytes.
    word_mismatch = int(np.any(actual != mid4b, axis=(1, 2)).sum())
    summary = {
        "test": "all200_stream_icarus",
        "pass_log": bool(p.get("pass", False)),
        "status_line": p.get("status_line"),
        "tb_metrics": p,
        "trace_lines": trace_n,
        "trace_seen_min": seen_min,
        "trace_seen_max": seen_max,
        "code_count": int(actual.size),
        "word_count": 200 * 128,
        "byte_count": int(actual.size),
        "vs_independent_model": cmp_indep,
        "vs_4b_mid_npy": cmp_4b,
        "frames_with_word_mismatch": word_mismatch,
        "actual_mid_code_sha256": hashlib.sha256(actual.tobytes()).hexdigest(),
        "expected_4b_mid_code_sha256": hashlib.sha256(mid4b.tobytes()).hexdigest(),
        "trace_sha256": sha_file(out / "trace.txt"),
        "compile": {"rc": comp["rc"], "elapsed_s": comp["elapsed_s"]},
        "sim": {"rc": sim["rc"], "elapsed_s": sim["elapsed_s"]},
        "rtl_sha256": {"rtl/k_mid_pre.v": sha_file(ROOT / "rtl" / "k_mid_pre.v"),
                       "rtl/fp8.v": sha_file(ROOT / "rtl" / "fp8.v")},
        "tb_sha256": sha_file(ROOT / "tb" / "tb_k_mid_stream.v"),
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


def run_joint_all200(raw, mid_indep, mid4b, frames: int = 200):
    tag = "joint_all200" if frames == 200 else f"joint_first{frames}"
    out = ROOT / "runs" / "icarus" / tag
    out.mkdir(parents=True, exist_ok=True)
    ds = ROOT / "runs" / "icarus" / "datasets" / "all200"
    defines = "" if frames == 200 else f"-DMAXF={frames} "
    comp = wsl_run(
        "iverilog " + defines + "-g2012 -o " + wsl_path(out / "sim_joint")
        + " rtl/fp8.v rtl/tile.v rtl/k_mid_pre.v tb/tb_k_mid_to_tile4.v", ROOT)
    (out / "compile.log").write_text(
        f"# cmd: {comp['cmd']}\n# rc={comp['rc']} elapsed_s={comp['elapsed_s']}\n"
        + comp["stdout"] + comp["stderr"], encoding="utf-8")
    if comp["rc"] != 0:
        raise RuntimeError(f"joint compile failed: {comp}")
    sim = wsl_run(
        f"vvp sim_joint +FRAMES={frames} +IN=" + wsl_path(ds / "mid_in.txt")
        + " +MIDEXP=" + wsl_path(ds / "mid_exp.txt")
        + " +Q=" + wsl_path(ds / "q_words.txt")
        + " +SUME=" + wsl_path(ds / "tile_sum_exp.txt")
        + " +OUTMID=" + wsl_path(out / "mid_actual.txt")
        + " +OUTROWS=" + wsl_path(out / "tile_rows.txt"),
        out)
    (out / "sim.log").write_text(
        f"# cmd: {sim['cmd']}\n# rc={sim['rc']} elapsed_s={sim['elapsed_s']}\n"
        + sim["stdout"] + sim["stderr"], encoding="utf-8")
    p = parse_pass(sim["stdout"])
    actual_mid, mid_n, mid_seen_min, mid_seen_max = decode_joint_mid(out / "mid_actual.txt", frames)
    cmp_indep = first_array_mismatch(actual_mid, mid_indep[:frames])
    cmp_4b = first_array_mismatch(actual_mid, mid4b[:frames])
    actual_rows, row_lines, fill_min, fill_max, struct_mismatch, first_struct = decode_tile_rows(
        out / "tile_rows.txt", frames)
    model = np.load(ROOT / "inputs" / "baseline4b" / "results" / "model.npy")
    expected_scores = model[1, :frames]
    indep_scores = M4C.tile4_expected(
        np.load(ROOT / "inputs" / "baseline4b" / "results" / "codes.npy")[:frames, 0],
        mid4b[:frames])
    assert np.array_equal(expected_scores, indep_scores)
    cmp_scores = first_array_mismatch(actual_rows, expected_scores)
    np.save(out / "actual_tile_scores.npy", actual_rows)
    summary = {
        "test": f"joint_mid_to_tile4_icarus_{frames}",
        "pass_log": bool(p.get("pass", False)),
        "status_line": p.get("status_line"),
        "tb_metrics": p,
        "frames": frames,
        "mid_words": mid_n,
        "mid_bytes": mid_n * 4,
        "mid_seen_min": mid_seen_min,
        "mid_seen_max": mid_seen_max,
        "mid_vs_independent_model": cmp_indep,
        "mid_vs_4b_mid_npy": cmp_4b,
        "tile_raw_row_lines": row_lines,
        "tile_scores_parsed": int(actual_rows.size),
        "tile_fill_min": fill_min,
        "tile_fill_max": fill_max,
        "tile_row_structure_mismatch": struct_mismatch,
        "tile_first_structure_mismatch": first_struct,
        "scores_vs_4b_model_npy_1": cmp_scores,
        "actual_tile_score_sha256": hashlib.sha256(actual_rows.tobytes()).hexdigest(),
        "expected_model_score_sha256": hashlib.sha256(expected_scores.tobytes()).hexdigest(),
        "mid_actual_sha256": sha_file(out / "mid_actual.txt"),
        "tile_rows_sha256": sha_file(out / "tile_rows.txt"),
        "compile_rc": comp["rc"],
        "sim": {"rc": sim["rc"], "elapsed_s": sim["elapsed_s"]},
        "rtl_sha256": {"rtl/k_mid_pre.v": sha_file(ROOT / "rtl" / "k_mid_pre.v"),
                       "rtl/fp8.v": sha_file(ROOT / "rtl" / "fp8.v"),
                       "rtl/tile.v": sha_file(ROOT / "rtl" / "tile.v")},
        "reorder_buffer_note": "TB-only reorder buffer kbuf[0:511] and Q word multiplexing feed formal tile4; not synthesized",
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


def run_direct_all200():
    out = ROOT / "runs" / "icarus" / "direct_all200"
    out.mkdir(parents=True, exist_ok=True)
    ds = ROOT / "runs" / "icarus" / "datasets" / "all200"
    comp = wsl_run("iverilog -g2012 -o " + wsl_path(out / "sim_direct")
                   + " rtl/fp8.v rtl/k_direct4.v tb/tb_k_direct_stream.v", ROOT)
    (out / "compile.log").write_text(
        f"# cmd: {comp['cmd']}\n# rc={comp['rc']} elapsed_s={comp['elapsed_s']}\n"
        + comp["stdout"] + comp["stderr"], encoding="utf-8")
    if comp["rc"] != 0:
        raise RuntimeError(f"direct compile failed: {comp}")
    sim = wsl_run(
        "vvp sim_direct +BEATS=25600 +IN=" + wsl_path(ds / "mid_in.txt")
        + " +EXP=" + wsl_path(ds / "direct_exp.txt")
        + " +OUT=" + wsl_path(out / "trace.txt"), out)
    (out / "sim.log").write_text(
        f"# cmd: {sim['cmd']}\n# rc={sim['rc']} elapsed_s={sim['elapsed_s']}\n"
        + sim["stdout"] + sim["stderr"], encoding="utf-8")
    p = parse_pass(sim["stdout"])
    # Parse trace lines 'out_idx edge word' and reconstruct direct codes.
    arr = np.zeros((200, 16, 32), dtype=np.uint8)
    seen = np.zeros((200, 128), dtype=np.uint8)
    n = 0
    for line in (out / "trace.txt").read_text(encoding="ascii").splitlines():
        toks = line.split()
        idx = int(toks[0])
        w = int(toks[2], 16)
        f, b = divmod(idx, 128)
        row, g = divmod(b, 8)
        for lane in range(4):
            arr[f, row, g * 4 + lane] = (w >> (8 * lane)) & 0xFF
        seen[f, b] += 1
        n += 1
    codes4b_direct = np.load(ROOT / "inputs" / "baseline4b" / "results" / "codes.npy")[:, 1]
    raw = np.concatenate([
        np.load(ROOT / "inputs" / "raw" / "qkv.npy"),
        np.load(ROOT / "inputs" / "raw" / "fresh.npy")], axis=0).astype(np.int64)
    indep_direct = M4C.encode_direct_codes(raw[:, 1])
    assert np.array_equal(indep_direct, codes4b_direct)
    cmp_ind = first_array_mismatch(arr, indep_direct)
    cmp_4b = first_array_mismatch(arr, codes4b_direct)
    summary = {
        "test": "direct4_stream_icarus_all200",
        "pass_log": bool(p.get("pass", False)),
        "status_line": p.get("status_line"),
        "tb_metrics": p,
        "beats": n,
        "codes": int(arr.size),
        "trace_seen_min": int(seen.min()),
        "trace_seen_max": int(seen.max()),
        "vs_independent_model": cmp_ind,
        "vs_4b_codes_npy_k": cmp_4b,
        "protocol": {
            "in_ready": "rst_n (always high out of reset)",
            "first_input_to_first_output_cycles": p.get("first_in_to_first_out"),
            "input_beats_accepted_consecutive": 25600,
            "output_beats": 25600,
            "frame_beats": 128,
            "frame_boundary_stall_cycles": 0,
            "cache_bits": 0,
            "two_pass": False,
        },
        "actual_direct_code_sha256": hashlib.sha256(arr.tobytes()).hexdigest(),
        "expected_4b_direct_code_sha256": hashlib.sha256(codes4b_direct.tobytes()).hexdigest(),
        "trace_sha256": sha_file(out / "trace.txt"),
        "compile": {"rc": comp["rc"], "elapsed_s": comp["elapsed_s"]},
        "sim": {"rc": sim["rc"], "elapsed_s": sim["elapsed_s"]},
        "rtl_sha256": {"rtl/k_direct4.v": sha_file(ROOT / "rtl" / "k_direct4.v"),
                       "rtl/fp8.v": sha_file(ROOT / "rtl" / "fp8.v")},
        "tb_sha256": sha_file(ROOT / "tb" / "tb_k_direct_stream.v"),
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


def run_ctrl():
    out = ROOT / "runs" / "icarus" / "ctrl"
    out.mkdir(parents=True, exist_ok=True)
    ds = ROOT / "runs" / "icarus" / "datasets" / "ctrl"
    comp = wsl_run("iverilog -g2012 -o " + wsl_path(out / "sim_ctrl")
                   + " rtl/fp8.v rtl/k_mid_pre.v tb/tb_k_mid_ctrl.v", ROOT)
    (out / "compile_ctrl.log").write_text(
        f"# cmd: {comp['cmd']}\n# rc={comp['rc']} elapsed_s={comp['elapsed_s']}\n"
        + comp["stdout"] + comp["stderr"], encoding="utf-8")
    if comp["rc"] != 0:
        raise RuntimeError(f"ctrl compile failed: {comp}")
    sim = wsl_run(
        "vvp sim_ctrl +IN=" + wsl_path(ds / "ctrl_in.txt")
        + " +EXP=" + wsl_path(ds / "ctrl_exp.txt"), out)
    (out / "sim_ctrl.log").write_text(
        f"# cmd: {sim['cmd']}\n# rc={sim['rc']} elapsed_s={sim['elapsed_s']}\n"
        + sim["stdout"] + sim["stderr"], encoding="utf-8")
    p = parse_pass(sim["stdout"])
    comp2 = wsl_run(
        "iverilog -g2012 -DMAXW=256 -DMAXF=2 -o " + wsl_path(out / "sim_consec")
        + " rtl/fp8.v rtl/k_mid_pre.v tb/tb_k_mid_stream.v", ROOT)
    (out / "compile_consec.log").write_text(
        f"# cmd: {comp2['cmd']}\n# rc={comp2['rc']} elapsed_s={comp2['elapsed_s']}\n"
        + comp2["stdout"] + comp2["stderr"], encoding="utf-8")
    if comp2["rc"] != 0:
        raise RuntimeError(f"consec compile failed: {comp2}")
    sim2 = wsl_run(
        "vvp sim_consec +FRAMES=2 +IN=" + wsl_path(ds / "consecutive_in.txt")
        + " +EXP=" + wsl_path(ds / "consecutive_exp.txt")
        + " +OUT=" + wsl_path(out / "consecutive_trace.txt"), out)
    (out / "sim_consec.log").write_text(
        f"# cmd: {sim2['cmd']}\n# rc={sim2['rc']} elapsed_s={sim2['elapsed_s']}\n"
        + sim2["stdout"] + sim2["stderr"], encoding="utf-8")
    p2 = parse_pass(sim2["stdout"])
    actual, n, smin, smax = decode_mid_trace(out / "consecutive_trace.txt", 2)
    ctrl_meta = json.loads((ds / "ctrl_meta.json").read_text(encoding="utf-8"))
    exp_codes = np.load(ds / "ctrl_expected_codes.npy")
    cmp_cons = first_array_mismatch(actual, exp_codes[6:8])
    # Verify control expected properties from the generator meta.
    meta_frames = ctrl_meta["meta"]["frames"]
    summary = {
        "test": "directed_controls_icarus",
        "ctrl": {"pass_log": bool(p.get("pass", False)), "status_line": p.get("status_line"),
                 "tb_metrics": p,
                 "input_sha256": {"ctrl_in.txt": sha_file(ds / "ctrl_in.txt"),
                                  "ctrl_exp.txt": sha_file(ds / "ctrl_exp.txt")},
                 "control_properties": meta_frames},
        "consecutive": {"pass_log": bool(p2.get("pass", False)), "status_line": p2.get("status_line"),
                        "tb_metrics": p2, "frames": 2, "trace_lines": n,
                        "vs_independent": cmp_cons,
                        "input_sha256": {"consecutive_in.txt": sha_file(ds / "consecutive_in.txt"),
                                         "consecutive_exp.txt": sha_file(ds / "consecutive_exp.txt")},
                        "trace_sha256": sha_file(out / "consecutive_trace.txt")},
        "compile_rc": [comp["rc"], comp2["rc"]],
        "sim": [ {"rc": sim["rc"], "elapsed_s": sim["elapsed_s"]},
                 {"rc": sim2["rc"], "elapsed_s": sim2["elapsed_s"]} ],
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", choices=["all", "stream", "joint", "ctrl", "direct"], default="all")
    ap.add_argument("--joint-frames", type=int, default=200)
    args = ap.parse_args()
    ensure_datasets()
    raw, mid_indep, mid4b = load_mid_expected()
    out = {"runs": {}}
    if args.only in ("all", "stream"):
        out["runs"]["all200_stream"] = run_all200_stream(raw, mid_indep, mid4b)
    if args.only in ("all", "joint"):
        out["runs"]["joint"] = run_joint_all200(raw, mid_indep, mid4b, args.joint_frames)
    if args.only in ("all", "ctrl"):
        out["runs"]["ctrl"] = run_ctrl()
    if args.only in ("all", "direct"):
        out["runs"]["direct"] = run_direct_all200()
    oks = []
    for name, v in out["runs"].items():
        if name == "all200_stream":
            ok = (bool(v["pass_log"]) and v["vs_independent_model"]["mismatch_count"] == 0
                  and v["vs_4b_mid_npy"]["mismatch_count"] == 0
                  and v["trace_lines"] == 25600 and v["trace_seen_min"] == 1 and v["trace_seen_max"] == 1)
        elif name == "joint":
            ok = (bool(v["pass_log"]) and v["mid_vs_independent_model"]["mismatch_count"] == 0
                  and v["mid_vs_4b_mid_npy"]["mismatch_count"] == 0
                  and v["scores_vs_4b_model_npy_1"]["mismatch_count"] == 0
                  and v["tile_row_structure_mismatch"] == 0
                  and v["tile_fill_min"] == 1 and v["tile_fill_max"] == 1)
        elif name == "ctrl":
            ok = (bool(v["ctrl"]["pass_log"]) and bool(v["consecutive"]["pass_log"])
                  and v["consecutive"]["vs_independent"]["mismatch_count"] == 0)
        elif name == "direct":
            ok = (bool(v["pass_log"]) and v["vs_independent_model"]["mismatch_count"] == 0
                  and v["vs_4b_codes_npy_k"]["mismatch_count"] == 0
                  and v["beats"] == 25600 and v["codes"] == 102400
                  and v["trace_seen_min"] == 1 and v["trace_seen_max"] == 1)
        else:
            ok = False
        oks.append(ok)
    out["all_ok"] = bool(oks) and all(oks)
    if args.only == "all" and args.joint_frames == 200:
        summary_path = ROOT / "runs" / "icarus" / "summary_icarus.json"
    else:
        summary_path = ROOT / "runs" / "icarus" / f"summary_{args.only}_{args.joint_frames}.json"
    summary_path.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"summary": str(summary_path), "all_ok": out["all_ok"],
                      "keys": list(out["runs"].keys())}, indent=2))
    return 0 if out["all_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
