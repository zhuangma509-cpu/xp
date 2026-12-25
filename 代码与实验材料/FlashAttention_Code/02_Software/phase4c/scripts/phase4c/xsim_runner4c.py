#!/usr/bin/env python3
"""XSim 2018.1 cross-simulation for Phase 4C preprocessor cases and controls.

Uses short ASCII work directories because XSim 2018.1 dislikes long/non-ASCII paths.
Raw xvlog/xelab/xsim logs, outputs, and one retained waveform are copied to runs/xsim.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "model"))
import model4c as M4C  # noqa: E402

VIVADO_BIN = Path(os.environ.get("FA4C_VIVADO_BIN", "D:/Xilinx/Vivado/2018.1/bin"))
WORK_ROOT = Path(os.environ.get("FA4C_XSIM_WORK", "C:/fa4c_xsim_work"))
SNAPSHOT = "sim4c"


def sha_file(p: Path) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def _run(argv, cwd, timeout=1200):
    t0 = time.time()
    timed_out = False
    try:
        proc = subprocess.Popen(argv, cwd=str(cwd), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            ob, eb = proc.communicate(timeout=timeout)
            rc = proc.returncode
        except subprocess.TimeoutExpired:
            timed_out = True
            rc = -999
            try:
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)
            except Exception:
                pass
            ob, eb = b"", b""
        out = (ob or b"").decode("utf-8", "replace")
        err = (eb or b"").decode("utf-8", "replace")
    except OSError as exc:
        rc, out, err = -998, "", f"OSError: {exc}"
    return {"argv": [str(a) for a in argv], "rc": rc, "stdout": out, "stderr": err,
            "elapsed_s": round(time.time() - t0, 3), "timed_out": timed_out}


def tool(name: str) -> str:
    return str(VIVADO_BIN / f"{name}.bat")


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


def decode_trace(trace_path: Path, frames: int):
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


def first_mismatch(a, b):
    neq = a != b
    c = int(neq.sum())
    if c == 0:
        return {"mismatch_count": 0, "first": None}
    idx = tuple(int(x) for x in np.argwhere(neq)[0])
    return {"mismatch_count": c, "first": {"coord": list(idx),
                                           "expected": int(b[idx]), "actual": int(a[idx])}}


def run_case(tag: str, out_dir: Path, sources: list[Path], top: str,
             plusargs: list[str], inputs: list[Path], defines: list[str] | None = None,
             wave: bool = False, timeout: int = 1800):
    out_dir = Path(out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    work = WORK_ROOT / f"xs_{tag.replace('/', '_')}"
    if work.exists():
        shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    staged = []
    for s in sources:
        p = Path(s).resolve()
        shutil.copy2(p, work / p.name)
        staged.append(p.name)
    if defines:
        lines = []
        for d in defines:
            if "=" in d:
                n, v = d.split("=", 1)
                lines.append(f"`define {n} {v}\n")
            else:
                lines.append(f"`define {d} 1\n")
        (work / "000_xsim_defines.vh").write_text("".join(lines), encoding="ascii")
        staged.insert(0, "000_xsim_defines.vh")
    for p in inputs:
        shutil.copy2(Path(p), work / Path(p).name)
    run_tcl = "log_wave -r /*\nrun all\nquit\n" if wave else "run all\nquit\n"
    (work / "run.tcl").write_text(run_tcl, encoding="ascii")

    def cmd(c):
        return ["cmd.exe", "/c", c]

    xvlog = _run(cmd(f"{tool('xvlog')} -sv " + " ".join(staged)), work, timeout=600)
    (out_dir / "xvlog.log").write_text(
        f"# argv: {' '.join(xvlog['argv'])}\n# rc={xvlog['rc']} elapsed_s={xvlog['elapsed_s']}\n"
        + xvlog["stdout"] + xvlog["stderr"], encoding="utf-8")
    if xvlog["rc"] != 0 or "ERROR:" in (xvlog["stdout"] + xvlog["stderr"]):
        return {"tag": tag, "ok": False, "stage": "xvlog", "xvlog": xvlog, "out": str(out_dir)}
    xelab_cmd = f"{tool('xelab')} work.{top} -s {SNAPSHOT}"
    if wave:
        xelab_cmd += " -debug typical"
    xelab = _run(cmd(xelab_cmd), work, timeout=900)
    (out_dir / "xelab.log").write_text(
        f"# argv: {' '.join(xelab['argv'])}\n# rc={xelab['rc']} elapsed_s={xelab['elapsed_s']}\n"
        + xelab["stdout"] + xelab["stderr"], encoding="utf-8")
    if xelab["rc"] != 0 or "ERROR:" in (xelab["stdout"] + xelab["stderr"]):
        return {"tag": tag, "ok": False, "stage": "xelab", "xelab": xelab, "out": str(out_dir)}
    sim_argv = cmd(f"{tool('xsim')} {SNAPSHOT} -tclbatch run.tcl "
                   + " ".join(f'-testplusarg "{p}"' for p in plusargs))
    xsim = _run(sim_argv, work, timeout=timeout)
    (out_dir / "xsim.log").write_text(
        f"# argv: {' '.join(xsim['argv'])}\n# rc={xsim['rc']} elapsed_s={xsim['elapsed_s']}\n"
        + xsim["stdout"] + xsim["stderr"], encoding="utf-8")
    copied = []
    keep_suffix = (".txt", ".log", ".wdb", ".jou", ".pb")
    for f in work.iterdir():
        if f.is_file() and not f.name.startswith("000_xsim") and f.name != "run.tcl":
            if f.suffix.lower() in keep_suffix or f.name.startswith("trace"):
                shutil.copy2(f, out_dir / f.name)
                copied.append(f.name)
    shutil.rmtree(work, ignore_errors=True)
    p = parse_pass(xsim["stdout"])
    return {"tag": tag, "ok": xsim["rc"] == 0 and bool(p.get("pass", False)),
            "pass_log": bool(p.get("pass", False)), "status_line": p.get("status_line"),
            "tb_metrics": p, "xvlog_rc": xvlog["rc"], "xelab_rc": xelab["rc"],
            "xsim_rc": xsim["rc"], "copied": copied,
            "elapsed_s": [xvlog["elapsed_s"], xelab["elapsed_s"], xsim["elapsed_s"]],
            "out": str(out_dir)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="all")
    args = ap.parse_args()

    raw = np.concatenate([
        np.load(ROOT / "inputs" / "raw" / "qkv.npy"),
        np.load(ROOT / "inputs" / "raw" / "fresh.npy")], axis=0).astype(np.int64)
    mid4b = np.load(ROOT / "inputs" / "baseline4b" / "results" / "mid.npy")
    indep_mid = M4C.encode_mid_codes(raw[:, 1])
    assert np.array_equal(indep_mid, mid4b)
    ds = ROOT / "runs" / "icarus" / "datasets"
    if not (ds / "cases" / "sample" / "input.txt").exists():
        r = subprocess.run([sys.executable, str(ROOT / "scripts" / "phase4c" / "k_hw_inputs.py")],
                           capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(r.stdout + r.stderr)

    xroot = ROOT / "runs" / "xsim"
    xroot.mkdir(parents=True, exist_ok=True)
    stream_src = [ROOT / "rtl" / "fp8.v", ROOT / "rtl" / "k_mid_pre.v", ROOT / "tb" / "tb_k_mid_stream.v"]
    ctrl_src = [ROOT / "rtl" / "fp8.v", ROOT / "rtl" / "k_mid_pre.v", ROOT / "tb" / "tb_k_mid_ctrl.v"]
    cases = [("sample", 0), ("edge_k_lsb", 146), ("fresh_near_00", 176), ("fresh_wide_02", 170)]
    out = {"runs": {}, "tools": {}}
    try:
        vr = _run(["cmd.exe", "/c", f"{tool('xsim')} --version"], xroot, timeout=60)
        out["tools"]["xsim_version_probe"] = {"rc": vr["rc"], "text": (vr["stdout"] + vr["stderr"])[:400]}
    except Exception as exc:
        out["tools"]["xsim_version_probe"] = {"error": str(exc)}

    for tag, idx in cases:
        if args.only not in ("all", "cases"):
            continue
        cdir = ds / "cases" / tag
        od = xroot / tag
        wave = (tag == "sample")  # retain one key waveform
        res = run_case(
            tag, od, stream_src, "tb_k_mid_stream",
            plusargs=["FRAMES=1", "IN=input.txt", "EXP=expected_mid.txt", "OUT=trace.txt"],
            inputs=[cdir / "input.txt", cdir / "expected_mid.txt"],
            defines=["MAXW=128", "MAXF=1"], wave=wave)
        trace = od / "trace.txt"
        if trace.exists():
            actual, n, smin, smax = decode_trace(trace, 1)
            cmp_ind = first_mismatch(actual, indep_mid[idx:idx + 1])
            cmp_4b = first_mismatch(actual, mid4b[idx:idx + 1])
            res.update({"raw_index": idx, "trace_lines": n, "trace_seen_min": smin,
                        "trace_seen_max": smax, "vs_independent_model": cmp_ind,
                        "vs_4b_mid_npy": cmp_4b,
                        "trace_sha256": sha_file(trace)})
            res["ok"] = bool(res["ok"] and cmp_ind["mismatch_count"] == 0 and cmp_4b["mismatch_count"] == 0
                             and n == 128 and smin == 1 and smax == 1)
        out["runs"][tag] = res

    if args.only in ("all", "ctrl"):
        cdir = ds / "ctrl"
        od = xroot / "ctrl"
        res = run_case(
            "ctrl", od, ctrl_src, "tb_k_mid_ctrl",
            plusargs=["IN=ctrl_in.txt", "EXP=ctrl_exp.txt"],
            inputs=[cdir / "ctrl_in.txt", cdir / "ctrl_exp.txt"])
        out["runs"]["ctrl"] = res
        od2 = xroot / "consecutive"
        res2 = run_case(
            "consecutive", od2, stream_src, "tb_k_mid_stream",
            plusargs=["FRAMES=2", "IN=consecutive_in.txt", "EXP=consecutive_exp.txt", "OUT=trace.txt"],
            inputs=[cdir / "consecutive_in.txt", cdir / "consecutive_exp.txt"],
            defines=["MAXW=256", "MAXF=2"])
        trace = od2 / "trace.txt"
        if trace.exists():
            exp_codes = np.load(cdir / "ctrl_expected_codes.npy")[6:8]
            actual, n, smin, smax = decode_trace(trace, 2)
            cmp_ind = first_mismatch(actual, exp_codes)
            res2.update({"trace_lines": n, "trace_seen_min": smin, "trace_seen_max": smax,
                         "vs_independent": cmp_ind, "trace_sha256": sha_file(trace)})
            res2["ok"] = bool(res2["ok"] and cmp_ind["mismatch_count"] == 0
                              and n == 256 and smin == 1 and smax == 1)
        out["runs"]["consecutive"] = res2

    out["all_ok"] = bool(out["runs"]) and all(v.get("ok", False) for v in out["runs"].values())
    sp = xroot / "summary_xsim.json"
    sp.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"summary": str(sp), "all_ok": out["all_ok"],
                      "runs": {k: {"ok": v.get("ok"), "status": v.get("status_line"),
                                   "out": v.get("out"), "copied": v.get("copied")}
                               for k, v in out["runs"].items()}}, indent=2))
    return 0 if out["all_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
