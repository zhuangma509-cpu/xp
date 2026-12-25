#!/usr/bin/env python3
"""XSim 2018.1 helper for Phase 4A: compile/elaborate/run in a short work directory."""
from __future__ import annotations

import glob
import os
import shutil
import subprocess
import time
from pathlib import Path

SNAPSHOT = "sim_tb"


def _run(argv, cwd=None, timeout=180):
    t0 = time.time()
    timed_out = False
    try:
        proc = subprocess.Popen(argv, cwd=str(cwd) if cwd else None,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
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
                try:
                    proc.kill()
                except Exception:
                    pass
            ob, eb = b"", b""
        out = (ob or b"").decode("utf-8", "replace")
        err = (eb or b"").decode("utf-8", "replace")
    except OSError as exc:
        rc, out, err = -998, "", f"OSError: {exc}"
    return {"argv": [str(a) for a in argv], "rc": rc, "stdout": out, "stderr": err,
            "duration_s": round(time.time() - t0, 3), "timed_out": timed_out}


def find_bins() -> Path:
    cands = []
    env = os.environ.get("VIVADO_BIN")
    if env:
        cands.append(Path(env))
    for pat in ("D:/Xilinx/Vivado/*/bin", "C:/Xilinx/Vivado/*/bin", "E:/Xilinx/Vivado/*/bin"):
        cands.extend(Path(p) for p in glob.glob(pat))
    for b in reversed(cands):
        if (b / "xvlog.bat").exists():
            return b
    raise RuntimeError("Vivado/xsim bin dir not found")


def tool(name: str) -> str:
    b = find_bins()
    p = b / f"{name}.bat"
    return str(p) if p.exists() else str(b / name)


def version() -> dict:
    wd = Path("C:/fa4a_work")
    wd.mkdir(parents=True, exist_ok=True)
    r = _run(["cmd.exe", "/c", f"{tool('xvlog')} -version"], cwd=wd, timeout=60)
    txt = (r["stdout"] + r["stderr"]).strip()
    return {"rc": r["rc"], "text": next((x.strip() for x in txt.splitlines() if x.strip()), txt[-300:]),
            "argv": r["argv"]}


def run_case(case_dir: Path, sources: list[Path], top: str, defines: list[str] | None = None,
             timeout: int = 600, short_root: Path | None = None) -> dict:
    """Run one XSim case. case_dir must contain build/ input files.
    Sources are staged into an ASCII short path. Returns compile/sim result dicts."""
    case_dir = Path(case_dir).resolve()
    root = Path(short_root or "C:/fa4a_work")
    root.mkdir(parents=True, exist_ok=True)
    work = root / f"xs_{os.getpid()}_{os.urandom(4).hex()}"
    if work.exists():
        shutil.rmtree(work)
    (work / "src").mkdir(parents=True)
    staged = []
    used = set()
    for s in sources:
        p = Path(s).resolve()
        name = p.name
        if name in used:
            name = f"{len(staged)}_{name}"
        used.add(name)
        shutil.copy2(p, work / "src" / name)
        staged.append(f"src/{name}")
    if case_dir.joinpath("build").is_dir():
        shutil.copytree(case_dir / "build", work / "build")
    (work / "run.tcl").write_text("run all\nquit\n", encoding="ascii")
    deflines = []
    for d in (defines or []):
        nm, val = (d.split("=", 1) + ["1"])[:2] if "=" in d else (d, "1")
        deflines.append(f"`define {nm} {val}\n")
    if deflines:
        (work / "src" / "000_xsim_defines.vh").write_text("".join(deflines), encoding="ascii")
        staged.insert(0, "src/000_xsim_defines.vh")
    logs = {}
    xvlog = _run(["cmd.exe", "/c", f"{tool('xvlog')} -sv " + " ".join(staged)], cwd=work, timeout=timeout)
    logs["xvlog"] = xvlog
    blob = xvlog["stdout"] + xvlog["stderr"]
    comp_ok = xvlog["rc"] == 0 and not xvlog["timed_out"] and "ERROR:" not in blob
    xelab = {"rc": -1, "stdout": "", "stderr": "skipped", "argv": [], "duration_s": 0.0, "timed_out": False}
    xsim = {"rc": -1, "stdout": "", "stderr": "skipped", "argv": [], "duration_s": 0.0, "timed_out": False}
    if comp_ok:
        xelab = _run(["cmd.exe", "/c", f"{tool('xelab')} work.{top} -s {SNAPSHOT}"],
                     cwd=work, timeout=timeout)
        logs["xelab"] = xelab
        eblob = xelab["stdout"] + xelab["stderr"]
        comp_ok = (xelab["rc"] == 0 and not xelab["timed_out"] and "ERROR:" not in eblob
                   and (work / "xsim.dir" / SNAPSHOT).is_dir())
        if comp_ok:
            xsim = _run(["cmd.exe", "/c", f"{tool('xsim')} {SNAPSHOT} -tclbatch run.tcl"],
                        cwd=work, timeout=timeout)
            logs["xsim"] = xsim
    out = case_dir / "xsim"
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    for key, r in logs.items():
        (out / f"{key}.stdout.log").write_text(r["stdout"], encoding="utf-8")
        (out / f"{key}.stderr.log").write_text(r["stderr"], encoding="utf-8")
        (out / f"{key}.log").write_text(
            f"# argv: {' '.join(r['argv'])}\n# rc={r['rc']} duration_s={r['duration_s']} "
            f"timed_out={r['timed_out']}\n--- stdout ---\n{r['stdout']}\n--- stderr ---\n{r['stderr']}\n",
            encoding="utf-8")
    if (work / "build").is_dir():
        shutil.copytree(work / "build", out / "build", dirs_exist_ok=True)
    for nm in ("xvlog.log", "xelab.log", "xsim.log", "xsim.jou", "xvlog.pb", "xelab.pb"):
        src = work / nm
        if src.exists():
            shutil.copy2(src, out / nm)
    shutil.rmtree(work, ignore_errors=True)
    return {"compile": {"rc": 0 if comp_ok else 1, "xvlog_rc": xvlog["rc"], "xelab_rc": xelab["rc"],
                        "duration_s": round(xvlog["duration_s"] + xelab["duration_s"], 3)},
            "sim": xsim, "sim_text": xsim["stdout"] + "\n" + xsim["stderr"],
            "ok": comp_ok and xsim["rc"] == 0}
