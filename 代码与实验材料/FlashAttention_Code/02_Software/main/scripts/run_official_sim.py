#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Run official untouched tb_flash_attention.v on frozen V4-RH RTL (LUT or BASE2).

Supports Icarus Verilog (native or WSL) and Vivado 2018.1 XSim.
Verifies frozen RTL SHA-256 against manifests/V4-RH.json, generates expected.mem
via the independent Python Golden (model/phase3/reference.py), runs simulation in
an isolated work directory, and performs an independent 512-word comparison with
first-mismatch reporting.
"""
from __future__ import annotations

import argparse
import glob
import hashlib
import json
import os
import re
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


def verify_v4rh_rtl() -> dict:
    m = json.loads((CAND_ROOT / "manifests" / "V4-RH.json").read_text(encoding="utf-8"))
    for rel, exp in m["source_sha256"].items():
        fp = CAND_ROOT / rel
        if not fp.is_file():
            raise FileNotFoundError(f"Missing frozen RTL source: {rel}")
        got = sha256_file(fp)
        if got != exp:
            raise RuntimeError(f"Frozen RTL SHA-256 mismatch for {rel}: got {got}, expected {exp}")
    return m


def to_wsl_path(p: Path) -> str:
    s = str(p.resolve()).replace("\\", "/")
    if len(s) >= 2 and s[1] == ":":
        return f"/mnt/{s[0].lower()}{s[2:]}"
    return s


def find_vivado_bin(explicit: str = "") -> Path | None:
    cands = []
    if explicit:
        cands.append(Path(explicit))
    if os.environ.get("VIVADO_BIN"):
        cands.append(Path(os.environ["VIVADO_BIN"]))
    for pat in ("D:/Xilinx/Vivado/*/bin", "C:/Xilinx/Vivado/*/bin", "E:/Xilinx/Vivado/*/bin"):
        cands.extend(Path(x) for x in sorted(glob.glob(pat)))
    for c in cands:
        if (c / "xvlog.bat").exists() or (c / "xvlog").exists():
            return c
    return None


def parse_tb_log(text: str) -> dict:
    m_pass = re.search(r"PASS:\s+all\s+(\d+)\s+output words match golden\s+\((\d+)\s+compute cycles\)", text)
    m_fail = re.search(r"FAIL:.*", text)
    return {
        "tb_pass": bool(m_pass),
        "matched_words": int(m_pass.group(1)) if m_pass else None,
        "compute_cycles": int(m_pass.group(2)) if m_pass else None,
        "first_fail_line": m_fail.group(0).strip() if m_fail else None,
    }


def run_icarus(work: Path, sim_files: list[Path], mode: str, icarus_mode: str) -> dict:
    native_iv = shutil.which("iverilog")
    native_vvp = shutil.which("vvp")
    use_native = (icarus_mode == "native") or (icarus_mode == "auto" and bool(native_iv and native_vvp))
    files_to_compile = list(sim_files)
    top_flags = ["-s", "tb_flash_attention"]
    if mode == "base2":
        files_to_compile.append(CAND_ROOT / "sim" / "tb_override_base2.v")
        top_flags.extend(["-s", "tb_override_base2"])

    if use_native:
        if not native_iv or not native_vvp:
            return {"status": "BLOCKED", "reason": "native iverilog/vvp not found in PATH",
                    "compile_rc": -1, "sim_rc": -1}
        vvp_path = work / "sim.vvp"
        comp_cmd = [native_iv, "-g2012", *top_flags, "-o", str(vvp_path)] + [str(p) for p in files_to_compile]
        c = subprocess.run(comp_cmd, cwd=str(work), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
        c_out, c_err = (c.stdout or "").replace("\x00", ""), (c.stderr or "").replace("\x00", "")
        (work / "compile.log").write_text(f"CMD: {' '.join(comp_cmd)}\nRC: {c.returncode}\n--- STDOUT ---\n{c_out}\n--- STDERR ---\n{c_err}\n", encoding="utf-8")
        if c.returncode != 0:
            return {"status": "FAIL", "reason": "iverilog compile failed", "compile_rc": c.returncode, "sim_rc": -1}
        s = subprocess.run([native_vvp, "-n", str(vvp_path)], cwd=str(work), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
        s_out, s_err = (s.stdout or "").replace("\x00", ""), (s.stderr or "").replace("\x00", "")
        (work / "sim.log").write_text(f"CMD: {native_vvp} -n sim.vvp\nRC: {s.returncode}\n--- STDOUT ---\n{s_out}\n--- STDERR ---\n{s_err}\n", encoding="utf-8")
        return {"status": "RAN", "backend": "icarus_native", "compile_rc": c.returncode, "sim_rc": s.returncode,
                "sim_stdout": s_out, "sim_stderr": s_err}

    # WSL Icarus path
    w_work = to_wsl_path(work)
    w_files = " ".join(f'"{to_wsl_path(p)}"' for p in files_to_compile)
    top_str = " ".join(top_flags)
    comp_sh = f'cd "{w_work}" && iverilog -g2012 {top_str} -o sim.vvp {w_files}'
    c = subprocess.run(["wsl", "-e", "bash", "-lc", comp_sh], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
    c_out, c_err = (c.stdout or "").replace("\x00", ""), (c.stderr or "").replace("\x00", "")
    (work / "compile.log").write_text(f"CMD: wsl -e bash -lc {comp_sh}\nRC: {c.returncode}\n--- STDOUT ---\n{c_out}\n--- STDERR ---\n{c_err}\n", encoding="utf-8")
    if c.returncode != 0:
        return {"status": "FAIL" if "ACCESSDENIED" not in (c_out + c_err).upper() else "BLOCKED",
                "reason": "wsl iverilog compile failed", "compile_rc": c.returncode, "sim_rc": -1}
    sim_sh = f'cd "{w_work}" && vvp -n sim.vvp'
    s = subprocess.run(["wsl", "-e", "bash", "-lc", sim_sh], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    s_out, s_err = (s.stdout or "").replace("\x00", ""), (s.stderr or "").replace("\x00", "")
    (work / "sim.log").write_text(f"CMD: wsl -e bash -lc {sim_sh}\nRC: {s.returncode}\n--- STDOUT ---\n{s_out}\n--- STDERR ---\n{s_err}\n", encoding="utf-8")
    return {"status": "RAN", "backend": "icarus_wsl", "compile_rc": c.returncode, "sim_rc": s.returncode,
            "sim_stdout": s_out, "sim_stderr": s_err}


def run_xsim(work: Path, sim_files: list[Path], mode: str, vivado_bin_arg: str) -> dict:
    vbin = find_vivado_bin(vivado_bin_arg)
    if vbin is None:
        return {"status": "BLOCKED", "reason": "Vivado bin (xvlog/xelab/xsim) not found",
                "compile_rc": -1, "sim_rc": -1}

    def tool(name: str) -> str:
        bat = vbin / f"{name}.bat"
        return str(bat if bat.exists() else (vbin / name))

    stage = work / "src_stage"
    stage.mkdir(parents=True, exist_ok=True)
    staged_names = []
    files_to_stage = list(sim_files)
    if mode == "base2":
        files_to_stage.append(CAND_ROOT / "sim" / "tb_override_base2.v")
    for idx, src in enumerate(files_to_stage):
        dst_name = f"{idx:02d}_{src.name}"
        shutil.copy2(src, stage / dst_name)
        staged_names.append(f"src_stage/{dst_name}")

    xvlog_argv = ["cmd.exe", "/c", tool("xvlog"), *staged_names]
    c1 = subprocess.run(xvlog_argv, cwd=str(work), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
    tops = ["work.tb_flash_attention", "work.tb_override_base2"] if mode == "base2" else ["work.tb_flash_attention"]
    xelab_argv = ["cmd.exe", "/c", tool("xelab"), *tops, "-s", "sim_fa"]
    c2 = subprocess.run(xelab_argv, cwd=str(work), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=240) if c1.returncode == 0 else None

    c1_out, c1_err = (c1.stdout or ""), (c1.stderr or "")
    comp_log = [f"XVLOG_CMD: {' '.join(xvlog_argv)}", f"XVLOG_RC: {c1.returncode}", c1_out, c1_err]
    if c2 is not None:
        c2_out, c2_err = (c2.stdout or ""), (c2.stderr or "")
        comp_log.extend([f"XELAB_CMD: {' '.join(xelab_argv)}", f"XELAB_RC: {c2.returncode}", c2_out, c2_err])
    else:
        c2_out, c2_err = "", ""
    (work / "compile.log").write_text("\n".join(comp_log) + "\n", encoding="utf-8")

    comp_ok = (c1.returncode == 0 and "ERROR:" not in (c1_out + c1_err)
               and c2 is not None and c2.returncode == 0 and "ERROR:" not in (c2_out + c2_err))
    if not comp_ok:
        return {"status": "FAIL", "reason": "xvlog/xelab failed",
                "compile_rc": c1.returncode if c1.returncode != 0 else (c2.returncode if c2 else -1), "sim_rc": -1}

    (work / "run.tcl").write_text("run all\nquit\n", encoding="ascii")
    xsim_argv = ["cmd.exe", "/c", tool("xsim"), "sim_fa", "-tclbatch", "run.tcl"]
    s = subprocess.run(xsim_argv, cwd=str(work), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    s_out, s_err = (s.stdout or ""), (s.stderr or "")
    (work / "sim.log").write_text(f"XSIM_CMD: {' '.join(xsim_argv)}\nXSIM_RC: {s.returncode}\n--- STDOUT ---\n{s_out}\n--- STDERR ---\n{s_err}\n", encoding="utf-8")
    return {"status": "RAN", "backend": "xsim_vivado", "compile_rc": 0, "sim_rc": s.returncode,
            "sim_stdout": s_out, "sim_stderr": s_err}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Run official TB smoke test on frozen V4-RH RTL")
    ap.add_argument("--mode", choices=["lut", "base2"], default="lut")
    ap.add_argument("--sim", choices=["icarus", "xsim"], default="icarus")
    ap.add_argument("--work-dir", default="")
    ap.add_argument("--vivado-bin", default="")
    ap.add_argument("--icarus-mode", choices=["auto", "native", "wsl"], default="auto")
    args = ap.parse_args(argv)

    manifest = verify_v4rh_rtl()
    sim_rels = [ln.strip() for ln in (CAND_ROOT / "filelist_sim.f").read_text(encoding="utf-8").splitlines() if ln.strip()]
    sim_files = [CAND_ROOT / rel for rel in sim_rels]

    tmp_ctx = None
    if args.work_dir:
        work = Path(args.work_dir).resolve()
        work.mkdir(parents=True, exist_ok=True)
    else:
        tmp_ctx = tempfile.TemporaryDirectory(prefix=f"fa_v4rh_{args.sim}_{args.mode}_")
        work = Path(tmp_ctx.name)

    try:
        build = work / "build"
        build.mkdir(parents=True, exist_ok=True)
        for nm in ("q.mem", "k.mem", "v.mem"):
            shutil.copy2(CAND_ROOT / "official" / "code" / "build" / nm, build / nm)

        # 1. Independent Golden reference generation
        ref_py = CAND_ROOT / "model" / "phase3" / "reference.py"
        g_cmd = [
            sys.executable, "-B", str(ref_py),
            "--q", str(build / "q.mem"),
            "--k", str(build / "k.mem"),
            "--v", str(build / "v.mem"),
            "--mode", args.mode,
            "--write-expected", str(build / "expected.mem"),
            "--report", str(work / "golden_gen.json"),
        ]
        g = subprocess.run(g_cmd, cwd=str(CAND_ROOT), capture_output=True, text=True, check=True)
        golden_meta = json.loads((work / "golden_gen.json").read_text(encoding="utf-8"))

        # 2. Run simulator
        if args.sim == "icarus":
            sim_res = run_icarus(work, sim_files, args.mode, args.icarus_mode)
        else:
            sim_res = run_xsim(work, sim_files, args.mode, args.vivado_bin)

        result = {
            "version": manifest["version"],
            "build_id": manifest["build_id"],
            "mode": args.mode,
            "exp_mode_param": 0 if args.mode == "lut" else 1,
            "prefetch_param": 1,
            "cross_q_param": 1,
            "simulator": args.sim,
            "sim_backend": sim_res.get("backend"),
            "compile_rc": sim_res.get("compile_rc"),
            "sim_rc": sim_res.get("sim_rc"),
            "expected_sha256_be_u16": golden_meta["out_sha256"],
            "tb_parse": None,
            "independent_compare": None,
            "status": "FAIL",
        }

        if sim_res["status"] == "BLOCKED":
            result["status"] = "BLOCKED"
            result["reason"] = sim_res.get("reason")
        elif sim_res["status"] == "RAN":
            tb_info = parse_tb_log(sim_res.get("sim_stdout", "") + "\n" + sim_res.get("sim_stderr", ""))
            result["tb_parse"] = tb_info
            rtl_out = build / "rtl_output.mem"
            if rtl_out.is_file():
                chk_cmd = [
                    sys.executable, "-B", str(ref_py),
                    "--q", str(build / "q.mem"),
                    "--k", str(build / "k.mem"),
                    "--v", str(build / "v.mem"),
                    "--mode", args.mode,
                    "--output", str(rtl_out),
                    "--report", str(work / "golden_check.json"),
                ]
                chk = subprocess.run(chk_cmd, cwd=str(CAND_ROOT), capture_output=True, text=True)
                chk_data = json.loads((work / "golden_check.json").read_text(encoding="utf-8"))
                oc = chk_data["output_check"]
                result["independent_compare"] = {
                    "rc": chk.returncode,
                    "status": oc["status"],
                    "mismatches": oc["mismatches"],
                    "first_mismatch": oc["first_mismatch"],
                    "rtl_digest_be_u16": oc["digest"],
                    "expected_digest_be_u16": oc["expected_digest"],
                }
                if (sim_res["compile_rc"] == 0 and sim_res["sim_rc"] == 0
                        and tb_info["tb_pass"] and tb_info["matched_words"] == 512
                        and chk.returncode == 0 and oc["status"] == "PASS" and oc["mismatches"] == 0):
                    result["status"] = "PASS"

        (work / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0 if result["status"] == "PASS" else 1
    finally:
        if tmp_ctx is not None:
            tmp_ctx.cleanup()


if __name__ == "__main__":
    raise SystemExit(main())
