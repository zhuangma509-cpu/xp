#!/usr/bin/env python3
"""Environment and baseline sanity check for the Phase-3.6 review archive."""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def run(cmd, timeout=120):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=timeout)
        return r.returncode, (r.stdout + "\n" + r.stderr).strip()
    except Exception as exc:
        return -1, str(exc)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--vivado", default=os.environ.get("VIVADO_BAT", "D:/Xilinx/Vivado/2018.1/bin/vivado.bat"))
    ap.add_argument("--probe-vivado", action="store_true", help="invoke Vivado -version (slower)")
    ap.add_argument("--log", default="")
    args = ap.parse_args()
    lines = []
    ok_all = True
    lines.append(f"root={ROOT}")
    lines.append(f"python={sys.version.split()[0]} executable={sys.executable}")
    # Baseline hashes from qa/baseline.sha256
    base = ROOT / "qa36" / "baseline36.sha256"
    n = 0
    bad = []
    for ln in base.read_text(encoding="utf-8").splitlines():
        if not ln.strip():
            continue
        want, rel = ln.split(None, 1)
        rel = rel.strip()
        p = ROOT / rel
        if not p.exists() or sha256(p) != want:
            bad.append(rel)
        n += 1
    lines.append(f"baseline_hashes={n} mismatches={len(bad)}" + (f" bad={bad}" if bad else ""))
    ok_all &= not bad and n >= 21
    # Original official files / manifests / headers
    for rel in ["official/code/rtl/flash_attention_top.v", "official/code/tb/tb_flash_attention.v",
                "official/code/rtl/simple_sram_8port.v", "qa36/matrix36.csv", "qa36/physical_header.csv",
                "qa36/result_header.csv", "qa36/vectors.csv", "qa36/check36.py", "qa36/compare36.py",
                "manifests/V3.json", "manifests/V4-R.json", "manifests/V4-H.json",
                "manifests/V4-RH.json", "manifests/index.json",
                "constraints/phase36_ooc.template.xdc"]:
        exists = (ROOT / rel).exists()
        lines.append(f"present {rel}={exists}")
        ok_all &= exists
    # WSL Icarus / Yosys
    rc, out = run(["wsl", "-e", "bash", "-lc", "iverilog -V | head -2; vvp -V | head -1"], 60)
    lines.append(f"wsl_iverilog rc={rc} :: {out.splitlines()[0] if out else ''}")
    rc, out = run(["wsl", "-e", "bash", "-lc", "yosys -V"], 60)
    lines.append(f"wsl_yosys rc={rc} :: {out.splitlines()[0] if out else ''}")
    # XSim/Vivado presence
    vp = Path(args.vivado)
    lines.append(f"vivado_path={vp} exists={vp.exists()}")
    if args.probe_vivado and vp.exists():
        rc, out = run([str(vp), "-version"], 180)
        first = next((x for x in out.splitlines() if "Vivado" in x), out.splitlines()[0] if out else "")
        lines.append(f"vivado_version rc={rc} :: {first}")
    # XSim presence and Vivado part probe (optional quick batch call, no license keys recorded)
    xsim = Path("D:/Xilinx/Vivado/2018.1/bin/xsim.bat")
    lines.append(f"xsim_path={xsim} exists={xsim.exists()}")
    if args.probe_vivado and vp.exists():
        probe_tcl = ROOT / "runs" / "logs36" / "doctor36_part_probe.tcl"
        probe_tcl.parent.mkdir(parents=True, exist_ok=True)
        probe_tcl.write_text(
            'puts "DOCTOR_PART=[get_parts xc7a35tcpg236-1]"\n'
            'puts "DOCTOR_PART_COUNT=[llength [get_parts xc7a35tcpg236-1]]"\n'
            'puts "DOCTOR_LICENSE_CHECK=license-feature-query-not-needed"\n'
            'exit 0\n', encoding="utf-8")
        prc, pout = run([str(vp), "-mode", "batch", "-nojournal", "-log", "doctor36_vivado.log", "-source", str(probe_tcl)], 240)
        lines.append(f"vivado_part_probe rc={prc} :: " + " | ".join([x.strip() for x in pout.splitlines() if "DOCTOR_" in x][:4]))
        ok_all &= prc == 0 and "xc7a35tcpg236-1" in pout
    if shutil.which("git") is None:
        lines.append("git=absent (not required for simulation)")
    lines.append(f"RESULT={'PASS' if ok_all else 'FAIL'}")
    text = "\n".join(lines)
    print(text)
    if args.log:
        Path(args.log).parent.mkdir(parents=True, exist_ok=True)
        Path(args.log).write_text(text + "\n", encoding="utf-8")
    return 0 if ok_all else 1


if __name__ == "__main__":
    raise SystemExit(main())
