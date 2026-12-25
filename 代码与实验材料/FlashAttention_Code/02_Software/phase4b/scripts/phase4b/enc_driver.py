#!/usr/bin/env python3
"""Run Icarus enc8 exhaustive and dataset encoding; write arrays from RTL output only."""
from __future__ import annotations
import hashlib, json, subprocess, sys, time
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "model"))
import fp8_model as FP8

RUNS = ROOT / "runs" / "icarus" / "enc8"
TB = ROOT / "tb" / "tb_enc8.v"

def _wsl(p):
    s = str(Path(p).resolve())
    return "/mnt/" + s[0].lower() + s[2:].replace("\\", "/")

RTL = ROOT / "rtl" / "fp8.v"


def wsl(cmd: str):
    t0 = time.time()
    p = subprocess.run(["wsl.exe", "-e", "bash", "-lc", cmd], capture_output=True, text=True, encoding="utf-8", errors="replace")
    return {"cmd": cmd, "rc": p.returncode, "stdout": p.stdout, "stderr": p.stderr,
            "elapsed_s": round(time.time() - t0, 3)}


def run_phase(name: str, raw: np.ndarray, expected: np.ndarray):
    d = RUNS / name
    d.mkdir(parents=True, exist_ok=True)
    (d / "raw.txt").write_text("\n".join(f"{int(v):04x}" for v in raw.ravel()) + "\n", encoding="ascii")
    (d / "expected.txt").write_text("\n".join(f"{int(v):02x}" for v in expected.ravel()) + "\n", encoding="ascii")
    wsl_dir = _wsl(d)
    # compile from the run directory with relative source paths back to tree
    compile_cmd = (f"cd {wsl_dir} && iverilog -g2012 -o sim_enc8 "
                   f"{_wsl(TB)} {_wsl(RTL)}")
    c = wsl(compile_cmd)
    (d / "compile.log").write_text(c["stdout"] + c["stderr"], encoding="utf-8")
    if c["rc"] != 0:
        raise RuntimeError(f"compile failed: {c}")
    n = int(raw.size)
    sim_cmd = (f"cd {wsl_dir} && vvp sim_enc8 +N={n} +IN=raw.txt +EXP=expected.txt +OUT=actual.txt")
    s = wsl(sim_cmd)
    (d / "sim.log").write_text(s["stdout"] + s["stderr"], encoding="utf-8")
    log = {
        "phase": name, "n": n,
        "compile": c, "sim": s,
        "inputs": ["raw.txt", "expected.txt"],
        "input_sha256": {f: FP8.sha_file(d / f) for f in ["raw.txt", "expected.txt"]},
        "actual_sha256": FP8.sha_file(d / "actual.txt") if (d / "actual.txt").exists() else None,
        "rtl_sha256": FP8.sha_file(RTL), "tb_sha256": FP8.sha_file(TB),
    }
    (d / "run.json").write_text(json.dumps(log, indent=2) + "\n", encoding="utf-8")
    if s["rc"] != 0 or "PASS enc8" not in s["stdout"]:
        raise RuntimeError(f"sim failed: {log}")
    actual = np.array([int(x, 16) for x in (d / "actual.txt").read_text().split()], dtype=np.uint8)
    if actual.shape != expected.ravel().shape:
        raise RuntimeError(f"shape mismatch {actual.shape} vs {expected.ravel().shape}")
    diff = int(np.count_nonzero(actual != expected.ravel()))
    return actual.reshape(expected.shape), diff


def main():
    raw_all = np.arange(65536, dtype=np.uint16)
    exp_all = FP8.encode_uq88_e4_bitwise(raw_all)
    actual_all, diff_all = run_phase("exhaustive", raw_all, exp_all)
    if diff_all:
        raise RuntimeError(f"exhaustive mismatches={diff_all}")
    np.save(ROOT / "results" / "encE4.npy", actual_all)

    raw200, meta = FP8.load_cases()
    exp_codes = FP8.encode_uq88_e4_bitwise(raw200)
    actual_codes, diff_codes = run_phase("sequences", raw200, exp_codes)
    if diff_codes:
        raise RuntimeError(f"sequences mismatches={diff_codes}")
    np.save(ROOT / "results" / "codes.npy", actual_codes)

    raw_codes_flat = raw200.ravel()
    # software E5 and midpoint outputs are separate sources (not RTL)
    encE5 = FP8.encode_uq88_e5_bitwise(np.arange(65536, dtype=np.uint16))
    np.save(ROOT / "results" / "encE5.npy", encE5)
    _, mid = FP8.build_codes_and_mid(raw200)
    np.save(ROOT / "results" / "mid.npy", mid)

    def data_sha(name: str) -> str:
        arr = np.load(ROOT / "results" / name)
        return hashlib.sha256(arr.tobytes()).hexdigest()

    official = json.loads((ROOT / "handoff" / "qa4b" / "digests.json").read_text())
    summary = {
        "data_sha256": {n: data_sha(n) for n in ["encE4.npy", "encE5.npy", "codes.npy", "mid.npy"]},
        "file_sha256": {n: FP8.sha_file(ROOT / "results" / n) for n in ["encE4.npy", "encE5.npy", "codes.npy", "mid.npy"]},
        "official_data_sha256": {n: official[n][2] for n in ["encE4.npy", "encE5.npy", "codes.npy", "mid.npy"]},
        "matches_official_data_digest": {n: data_sha(n) == official[n][2] for n in ["encE4.npy", "encE5.npy", "codes.npy", "mid.npy"]},
        "exhaustive_mismatches": diff_all, "sequences_mismatches": diff_codes,
        "tb_sha256": FP8.sha_file(TB), "rtl_sha256": FP8.sha_file(RTL),
    }
    (ROOT / "reports" / "enc_runs.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
