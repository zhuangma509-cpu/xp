#!/usr/bin/env python3
"""Clean-extract smoke verification used for Phase-3.6 package A evidence.

Run from the extracted delivery root:
    python scripts/smoke36_verify.py
It removes any local row/build outputs for the selected cases, recompiles from
the extracted sources, runs three Icarus official samples plus one XSim case and
one directed H test, and writes raw evidence under runs/smoke36/.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

OUT = ROOT / "runs" / "smoke36"
PY = sys.executable


def sha(p: Path) -> str:
    import hashlib
    return hashlib.sha256(p.read_bytes()).hexdigest()


def copy_evidence(src: Path, dst: Path):
    skip_dirs = {"xsim.dir", "__pycache__", ".Xil", "_build"}
    skip_suffix = {".pb", ".jou", ".str", ".wdb", ".vvp", ".dcp", ".bit"}
    for p in sorted(src.rglob("*")):
        rel = p.relative_to(src)
        if set(rel.parts) & skip_dirs or p.suffix.lower() in skip_suffix:
            continue
        if p.is_file():
            q = dst / rel
            q.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, q)


def env_log() -> str:
    lines = [f"time={time.strftime('%Y-%m-%dT%H:%M:%S%z')}", f"root={ROOT}",
             f"python={sys.version.split()[0]} executable={PY}",
             f"platform={sys.platform}"]
    cmds = [
        ("wsl_iverilog", ["wsl", "bash", "-lc", "iverilog -V | head -1"]),
        ("wsl_yosys", ["wsl", "bash", "-lc", "yosys -V | head -1"]),
        ("vivado", [r"D:\Xilinx\Vivado\2018.1\bin\vivado.bat", "-version"]),
        ("xsim", [r"D:\Xilinx\Vivado\2018.1\bin\xsim.bat", "-version"]),
    ]
    for name, cmd in cmds:
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=120,
                               encoding="utf-8", errors="replace")
            out = " | ".join((r.stdout + "\n" + r.stderr).splitlines()[:4])
            lines.append(f"{name} rc={r.returncode} :: {out}")
        except Exception as exc:
            lines.append(f"{name} ERROR {exc}")
    return "\n".join(lines) + "\n"


def run_matrix_case(row_id: str, label: str, row_dir_name: str):
    dst = OUT / label
    dst.mkdir(parents=True, exist_ok=True)
    row_dir = ROOT / "runs" / "matrix" / row_dir_name
    if row_dir.exists():
        shutil.rmtree(row_dir)
    for p in (ROOT / "runs").glob("_build36_p*"):
        shutil.rmtree(p, ignore_errors=True)
    cmd = [PY, str(ROOT / "scripts" / "run_matrix36.py"), "--only-row", row_id]
    t0 = time.time()
    r = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=1800)
    elapsed = round(time.time() - t0, 2)
    (dst / "runner.stdout.log").write_text(r.stdout, encoding="utf-8", errors="replace")
    (dst / "runner.stderr.log").write_text(r.stderr, encoding="utf-8", errors="replace")
    (dst / "command.txt").write_text(
        f"cwd={ROOT}\nargv={cmd}\nrc={r.returncode}\nelapsed_s={elapsed}\n", encoding="utf-8")
    if row_dir.exists():
        copy_evidence(row_dir, dst / "row")
    rr = row_dir / "row_result.json"
    res = json.loads(rr.read_text(encoding="utf-8")) if rr.exists() else {}
    import common36 as C
    ver = row_id.split("_")[0]
    man = C.load_manifest(ver)
    ok = (r.returncode == 0 and res.get("result", {}).get("status") == "PASS")
    meta = {
        "label": label, "row_id": row_id, "row_dir": row_dir_name,
        "command": cmd, "cwd": str(ROOT), "runner_rc": r.returncode,
        "elapsed_s": elapsed, "build_id": man["build_id"],
        "manifest_source_sha256": man["source_sha256"],
        "result": res.get("result"), "summary": res.get("summary"),
        "pass": ok,
    }
    (dst / "smoke_summary.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    print(f"[smoke36] {label} rc={r.returncode} status={res.get('result', {}).get('status')} elapsed={elapsed}s", flush=True)
    return ok, meta


def run_h_test(label: str = "H_queue_head"):
    import common36 as C
    import run_extra36 as E
    dst = OUT / label
    dst.mkdir(parents=True, exist_ok=True)
    cdir = ROOT / "runs" / "extra36" / "backend_h_V4-H"
    ver = "V4-H"
    man = C.load_manifest(ver)
    sources = C.manifest_source_list(man) + ["verification/phase36/units/tb_p36_backend_h.sv"]
    for relp, h in man["source_sha256"].items():
        if sha(ROOT / relp) != h:
            raise RuntimeError(f"manifest hash mismatch {relp}")
    comp, sim, text = E.run_icarus_case(cdir, ver, sources, "tb_p36_backend_h",
                                        list(man.get("tb_defines", [])))
    pass_ln = next((l.strip() for l in text.splitlines() if l.strip().startswith("PASS: tb_p36_backend_h")), "")
    fails = [l.strip() for l in text.splitlines() if l.strip().startswith("FAIL") or "ERROR" in l]
    ok = comp["rc"] == 0 and sim["rc"] == 0 and bool(pass_ln) and not fails
    copy_evidence(cdir, dst / "row")
    meta = {
        "label": label, "test": "tb_p36_backend_h (H FIFO/head independent reference queue)",
        "version": ver, "build_id": man["build_id"], "sources": sources,
        "manifest_source_sha256": man["source_sha256"],
        "compile_rc": comp["rc"], "sim_rc": sim["rc"],
        "pass_line": pass_ln, "fails": fails[:5], "pass": ok,
        "command": f"compile+sim via scripts/run_extra36.py run_icarus_case; compile_cmd={comp.get('cmd_echo')} sim_cmd={sim.get('cmd')}",
        "compile_log": "row/compile.log", "sim_log": "row/sim.log", "run_log": "row/run.log",
    }
    (dst / "smoke_summary.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    print(f"[smoke36] {label} comp={comp['rc']} sim={sim['rc']} {pass_ln}", flush=True)
    return ok, meta


def main():
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "env.log").write_text(env_log(), encoding="utf-8")
    vm = subprocess.run([PY, str(ROOT / "scripts" / "verify_manifest36.py")],
                        cwd=str(ROOT), capture_output=True, text=True,
                        encoding="utf-8", errors="replace")
    (OUT / "verify_manifest.log").write_text(vm.stdout + vm.stderr + f"\nrc={vm.returncode}\n", encoding="utf-8")
    ck = subprocess.run([PY, str(ROOT / "qa36" / "check36.py"), str(ROOT)],
                        cwd=str(ROOT), capture_output=True, text=True,
                        encoding="utf-8", errors="replace")
    (OUT / "check36.log").write_text(ck.stdout + ck.stderr + f"\nrc={ck.returncode}\n", encoding="utf-8")
    cases = [
        ("V3_lut_official_sample", "V3_icarus_sample_e0p1c1_normal", "V3_icarus_sample_e0p1c1_normal"),
        ("V4-RH_lut_official_sample", "V4-RH_icarus_sample_e0p1c1_normal", "V4-RH_icarus_sample_e0p1c1_normal"),
        ("V4-RH_base2_stress", "V4-RH_icarus_sample_e1p1c1_stress", "V4-RH_icarus_sample_e1p1c1_stress"),
        ("V4-RH_lut_official_sample_xsim", "V4-RH_xsim_sample_e0p1c1_normal", "V4-RH_xsim_sample_e0p1c1_normal"),
    ]
    metas = []
    all_ok = vm.returncode == 0 and ck.returncode == 0
    for label, row_id, row_dir in cases:
        ok, meta = run_matrix_case(row_id, label, row_dir)
        all_ok = all_ok and ok
        metas.append(meta)
    ok, meta = run_h_test()
    all_ok = all_ok and ok
    metas.append(meta)
    rec = {
        "started_or_finished": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "root": str(ROOT), "manifest_verify_rc": vm.returncode,
        "check36_rc": ck.returncode, "cases": metas, "all_pass": all_ok,
        "note": "clean-extract smoke36 evidence (package A); source selection via explicit manifests with live SHA checks",
    }
    (OUT / "smoke36_record.json").write_text(json.dumps(rec, indent=2) + "\n", encoding="utf-8")
    (OUT / "README.md").write_text(
        "# Phase-3.6 clean-extract smoke (package A)\n\n"
        "Fresh extraction of candidate package A; old row/build outputs removed before each run.\n"
        "- V3 LUT official sample (Icarus)\n"
        "- V4-RH LUT official sample (Icarus)\n"
        "- V4-RH BASE2 stress (Icarus)\n"
        "- V4-RH LUT official sample (XSim, explicit macros in xsim logs)\n"
        "- V4-H directed FIFO/head reference-queue test (Icarus)\n\n"
        "Raw runner stdout/stderr, commands, environment/manifest/checker logs, compile/sim logs,\n"
        "staged hashes, build outputs and summaries are stored per case and in `smoke36_record.json`.\n",
        encoding="utf-8")
    print(f"[smoke36] ALL_PASS={all_ok}", flush=True)
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
