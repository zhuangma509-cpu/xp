#!/usr/bin/env python3
"""XSim 2018.1 helper for Phase 4B (short ASCII work dir, compile/elab/run)."""
from __future__ import annotations
import glob, os, shutil, subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VIVADO_BIN = Path(os.environ.get("FA4B_VIVADO_BIN", "D:/Xilinx/Vivado/2018.1/bin"))
WORK_ROOT = Path(os.environ.get("FA4B_WORK_ROOT", "C:/fa4b_work"))
SNAPSHOT = "sim_tb"


def _run(argv, cwd, timeout=1800):
    t0 = time.time()
    timed_out = False
    try:
        proc = subprocess.Popen(argv, cwd=str(cwd), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            ob, eb = proc.communicate(timeout=timeout)
            rc = proc.returncode
        except subprocess.TimeoutExpired:
            timed_out = True; rc = -999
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


def version() -> dict:
    r = _run(["cmd.exe", "/c", f"{tool('xsim')} --version"], ROOT, timeout=60)
    txt = (r["stdout"] + r["stderr"]).strip()
    line = next((x.strip() for x in txt.splitlines() if "Vivado" in x or "XSim" in x), txt[-200:])
    return {"rc": r["rc"], "text": line}


def run_case(tag: str, out_dir: Path, sources: list[Path], top: str,
             plusargs: list[str] | None = None, inputs: list[Path] | None = None,
             defines: list[str] | None = None, wave: bool = False,
             timeout: int = 1800, wave_scope: str = "/*") -> dict:
    """Compile/elaborate/run one XSim case; inputs are copied by basename into work dir.
    Return dict with compile/sim status; copy raw logs/outputs/waves to out_dir."""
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
    if inputs:
        for p in inputs:
            shutil.copy2(Path(p), work / Path(p).name)
    run_tcl = "run all\nquit\n"
    if wave:
        run_tcl = f"log_wave -r {wave_scope}\nrun all\nquit\n"
    (work / "run.tcl").write_text(run_tcl, encoding="ascii")

    def cmd(c):
        return ["cmd.exe", "/c", c]

    xvlog = _run(cmd(f"{tool('xvlog')} -sv " + " ".join(staged)), work, timeout=600)
    (out_dir / "xvlog.log").write_text(
        f"# argv: {' '.join(xvlog['argv'])}\n# rc={xvlog['rc']} elapsed_s={xvlog['elapsed_s']}\n"
        + xvlog["stdout"] + xvlog["stderr"], encoding="utf-8")
    if xvlog["rc"] != 0 or "ERROR:" in (xvlog["stdout"] + xvlog["stderr"]):
        return {"tag": tag, "compile": {"rc": xvlog["rc"], "xvlog": xvlog},
                "sim": {"rc": -1, "stdout": "", "stderr": "compile failed", "argv": [], "elapsed_s": 0, "timed_out": False},
                "ok": False, "work": str(work)}
    xelab_cmd = f"{tool('xelab')} work.{top} -s {SNAPSHOT}"
    if wave:
        xelab_cmd += " -debug typical"
    xelab = _run(cmd(xelab_cmd), work, timeout=900)
    (out_dir / "xelab.log").write_text(
        f"# argv: {' '.join(xelab['argv'])}\n# rc={xelab['rc']} elapsed_s={xelab['elapsed_s']}\n"
        + xelab["stdout"] + xelab["stderr"], encoding="utf-8")
    if xelab["rc"] != 0 or "ERROR:" in (xelab["stdout"] + xelab["stderr"]):
        return {"tag": tag, "compile": {"rc": xelab["rc"], "xvlog": xvlog, "xelab": xelab},
                "sim": {"rc": -1, "stdout": "", "stderr": "elab failed", "argv": [], "elapsed_s": 0, "timed_out": False},
                "ok": False, "work": str(work)}
    pargs = []
    for pa in (plusargs or []):
        pargs += ["--testplusarg", pa]
    sim_argv = cmd(f"{tool('xsim')} {SNAPSHOT} -tclbatch run.tcl " + " ".join(f'-testplusarg "{p}"' for p in (plusargs or [])))
    xsim = _run(sim_argv, work, timeout=timeout)
    (out_dir / "xsim.log").write_text(
        f"# argv: {' '.join(xsim['argv'])}\n# rc={xsim['rc']} elapsed_s={xsim['elapsed_s']}\n"
        + xsim["stdout"] + xsim["stderr"], encoding="utf-8")
    copied = []
    for f in work.iterdir():
        if f.is_file():
            if f.suffix.lower() in (".txt", ".log", ".wdb", ".jou", ".pb") or f.name.startswith("actual"):
                if f.name in ("run.tcl", "000_xsim_defines.vh"):
                    continue
                shutil.copy2(f, out_dir / f.name)
                copied.append(f.name)
    shutil.rmtree(work, ignore_errors=True)
    return {"tag": tag, "compile": {"rc": 0, "xvlog": xvlog, "xelab": xelab},
            "sim": xsim, "ok": xsim["rc"] == 0, "copied": copied}


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "--version":
        print(version())
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
