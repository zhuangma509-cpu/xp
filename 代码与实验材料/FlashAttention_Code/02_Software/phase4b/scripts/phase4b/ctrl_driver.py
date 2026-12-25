#!/usr/bin/env python3
"""Run Icarus directed control tests for dot8 modes and tile N=4/8; save raw logs."""
from __future__ import annotations
import json, subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

def _wsl(p):
    s = str(Path(p).resolve())
    return "/mnt/" + s[0].lower() + s[2:].replace("\\", "/")

sys.path.insert(0, str(ROOT / "model"))
import fp8_model as FP8


def wsl(cmd: str):
    t0 = time.time()
    p = subprocess.run(["wsl.exe", "-e", "bash", "-lc", cmd],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    return {"cmd": cmd, "rc": p.returncode, "stdout": p.stdout, "stderr": p.stderr,
            "elapsed_s": round(time.time() - t0, 3)}


def run_one(tag: str, d: Path, defs: str, tb: Path, sources, pass_marker: str):
    d.mkdir(parents=True, exist_ok=True)
    wsl_dir = _wsl(d)
    srcs = " ".join(_wsl(s) for s in sources)
    tbw = _wsl(tb)
    c = wsl(f"cd {wsl_dir} && iverilog -g2012 {defs} -o sim_ctrl {tbw} {srcs}")
    (d / "compile.log").write_text(c["stdout"] + c["stderr"], encoding="utf-8")
    if c["rc"] != 0:
        raise RuntimeError(f"compile failed {tag}: {c}")
    s = wsl(f"cd {wsl_dir} && vvp sim_ctrl")
    (d / "sim.log").write_text(s["stdout"] + s["stderr"], encoding="utf-8")
    info = {
        "tag": tag, "compile": c, "sim": s,
        "tb_sha256": FP8.sha_file(tb),
        "sources_sha256": {s.relative_to(ROOT).as_posix(): FP8.sha_file(s) for s in sources},
        "pass_in_log": pass_marker in s["stdout"],
    }
    (d / "run.json").write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
    if s["rc"] != 0 or not info["pass_in_log"]:
        raise RuntimeError(f"ctrl failed {tag}: {info}")
    print(f"PASS {tag}: {s['stdout'].splitlines()[0]}")
    return info


def main():
    out = {}
    tb_dot = ROOT / "tb/tb_dot_ctrl.v"
    for mode in (0, 1, 2):
        tag = f"dot{mode}_ctrl"
        out[tag] = run_one(tag, ROOT / f"runs/icarus/dot{mode}/ctrl", f"-DDOTMODE={mode}",
                           tb_dot, [ROOT / "rtl/fp8.v"], f"PASS dot_ctrl mode={mode}")
    for n in (4, 8):
        tag = f"tile{n}_ctrl"
        out[tag] = run_one(tag, ROOT / f"runs/icarus/tile{n}/ctrl", f"-DTILEN={n}",
                           ROOT / "tb/tb_tile_ctrl.v",
                           [ROOT / "rtl/fp8.v", ROOT / "rtl/tile.v"], f"PASS tile_ctrl N={n}")
    (ROOT / "reports/ctrl_runs.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
