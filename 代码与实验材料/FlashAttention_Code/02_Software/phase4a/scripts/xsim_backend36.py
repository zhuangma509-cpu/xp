#!/usr/bin/env python3
"""Real XSim (Vivado 2018.1) backend for the course test harness.

No WSL, no distro, no sim.vvp. Each case runs in its own short ASCII writable
work directory with build/ as a direct child; logs, build outputs, VCD and the
elaborated snapshot are copied back into the project run directory.
"""
from __future__ import annotations

import glob
import os
import shutil
import subprocess
import time
from pathlib import Path

SNAPSHOT = "sim_tb"


def now_iso() -> str:
    import datetime
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def _run(argv, cwd=None, timeout=120):
    t0 = time.time()
    timed_out = False
    out = ""
    err = ""
    try:
        proc = subprocess.Popen(
            argv, cwd=str(cwd) if cwd else None,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        try:
            ob, eb = proc.communicate(timeout=timeout)
            rc = proc.returncode
        except subprocess.TimeoutExpired:
            timed_out = True
            rc = -999
            # cmd.exe /c leaves the real tool (xelab/xsim) as a child holding
            # the pipe handles; kill the whole tree so the timeout is enforced.
            try:
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               timeout=30)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
            try:
                ob, eb = proc.communicate(timeout=15)
            except Exception:
                ob, eb = b"", b""
        out = (ob or b"").decode("utf-8", "replace")
        err = (eb or b"").decode("utf-8", "replace")
    except OSError as exc:
        rc = -998
        out = ""
        err = f"OSError: {exc}"
    return {"argv": [str(a) for a in argv], "rc": rc, "stdout": out, "stderr": err,
            "duration_s": round(time.time() - t0, 3), "timed_out": timed_out}


def _write_logs(res, base: Path):
    base.parent.mkdir(parents=True, exist_ok=True)
    base.with_suffix(".stdout.log").write_text(res["stdout"], encoding="utf-8")
    base.with_suffix(".stderr.log").write_text(res["stderr"], encoding="utf-8")
    combined = (
        f"# argv: {' '.join(res['argv'])}\n"
        f"# rc={res['rc']} duration_s={res['duration_s']} timed_out={res['timed_out']}\n"
        f"--- stdout ---\n{res['stdout']}\n--- stderr ---\n{res['stderr']}\n"
    )
    base.with_suffix(".log").write_text(combined, encoding="utf-8")


def _short_root() -> Path:
    env = os.environ.get("FA35_SHORT_ROOT")
    candidates = [Path(env)] if env else []
    candidates.append(Path("C:" + "/fa36tmp"))
    import tempfile
    candidates.append(Path(tempfile.gettempdir()) / "fa36tmp")
    for c in candidates:
        try:
            c.mkdir(parents=True, exist_ok=True)
            probe = c / f".w_{os.getpid()}"
            probe.write_text("ok", encoding="ascii")
            probe.unlink()
            return c
        except OSError:
            continue
    raise RuntimeError("no writable short work root")


def _find_vivado_bins() -> list[Path]:
    bins: list[Path] = []
    env = os.environ.get("VIVADO_BIN")
    if env:
        bins.append(Path(env))
    for pat in ("D:/Xilinx/Vivado/*/bin", "C:/Xilinx/Vivado/*/bin", "E:/Xilinx/Vivado/*/bin",
                "C:/AMD/*/*/bin"):
        bins.extend(Path(p) for p in glob.glob(pat))
    out = []
    seen = set()
    for b in bins:
        key = str(b).replace("\\", "/").lower()
        if key in seen:
            continue
        seen.add(key)
        if (b / "xvlog.bat").exists() or (b / "xvlog").exists():
            out.append(b)
    return out


def _tool(bin_dir: Path, name: str) -> str:
    bat = bin_dir / f"{name}.bat"
    if bat.exists():
        return str(bat)
    return str(bin_dir / name)


def probe_xsim(do_min_sim: bool = True, do_synth_probe: bool = False) -> dict:
    info = {
        "available": False,
        "status": "NOT_FOUND",
        "bin_dir": None,
        "tools": {},
        "version": None,
        "steps": [],
        "detail": "",
        "follow_up_command": None,
        # kept for compatibility with the Phase-1 doctor schema
        "vivado_settings_candidates": [],
        "vivado_dir_entries": {},
        "probe_cmd": None,
        "probe_rc": None,
        "probe_stdout": "",
        "probe_stderr": "",
    }
    bins = _find_vivado_bins()
    info["vivado_settings_candidates"] = [Path(p).as_posix() for p in glob.glob("D:/Xilinx/Vivado/*/settings64.bat")]
    if not bins:
        info["detail"] = "no Vivado bin/xvlog.bat found (VIVADO_BIN or common D:/C:/E: paths)"
        return info
    bin_dir = bins[-1]
    info["bin_dir"] = str(bin_dir).replace("\\", "/")
    tools = {
        "xvlog": _tool(bin_dir, "xvlog"),
        "xelab": _tool(bin_dir, "xelab"),
        "xsim": _tool(bin_dir, "xsim"),
        "vivado": _tool(bin_dir, "vivado"),
    }
    info["tools"] = tools
    entries = sorted(p.name for p in bin_dir.iterdir())
    info["vivado_dir_entries"] = {
        "bin_dir": info["bin_dir"], "count": len(entries),
        "has_xvlog": "xvlog.bat" in entries, "has_xelab": "xelab.bat" in entries,
        "has_xsim": "xsim.bat" in entries,
    }
    missing = [k for k in ("xvlog", "xelab", "xsim") if not Path(tools[k]).exists()]
    info["steps"].append({"step": "path_exists", "ok": not missing, "missing": missing,
                          "bin_dir": info["bin_dir"]})
    if missing:
        info["status"] = "INCOMPLETE"
        info["detail"] = f"missing tools under {info['bin_dir']}: {missing}"
        return info

    ver = _run(["cmd.exe", "/c", f"{tools['xvlog']} -version"], cwd=_short_root(), timeout=40)
    info["steps"].append({"step": "executable_version", "cmd": ver["argv"], "rc": ver["rc"],
                          "stdout": ver["stdout"], "stderr": ver["stderr"], "ok": ver["rc"] == 0})
    info["probe_cmd"] = ver["argv"]
    info["probe_rc"] = ver["rc"]
    info["probe_stdout"] = ver["stdout"][-1500:]
    info["probe_stderr"] = ver["stderr"][-1500:]
    if ver["rc"] != 0 or "Simulator" not in (ver["stdout"] + ver["stderr"]):
        info["status"] = "BROKEN"
        info["detail"] = f"xvlog -version failed rc={ver['rc']}"
        return info
    info["version"] = next((ln.strip() for ln in ver["stdout"].splitlines() if ln.strip()), "")

    if do_min_sim:
        probe_dir = _short_root() / f"probe_{os.getpid()}"
        shutil.rmtree(probe_dir, ignore_errors=True)
        probe_dir.mkdir(parents=True)
        (probe_dir / "tb.sv").write_text(
            "module tb;\n"
            "  reg a,b; wire y = a & b;\n"
            "  initial begin\n"
            "    a=1; b=0; #1; if(y !== 0) $fatal(1,\"FAIL\");\n"
            "    b=1; #1; if(y !== 1) $fatal(1,\"FAIL\");\n"
            "    $display(\"AND_TEST_PASS\"); $finish;\n"
            "  end\nendmodule\n", encoding="ascii")
        (probe_dir / "run.tcl").write_text("run all\nquit\n", encoding="ascii")
        try:
            c = _run(["cmd.exe", "/c", f"{tools['xvlog']} -sv tb.sv"], cwd=probe_dir, timeout=90)
            e = _run(["cmd.exe", "/c", f"{tools['xelab']} work.tb -s {SNAPSHOT}"], cwd=probe_dir, timeout=120) if c["rc"] == 0 else {"rc": -1, "stdout": "", "stderr": "skipped", "argv": [], "duration_s": 0, "timed_out": False}
            r = _run(["cmd.exe", "/c", f"{tools['xsim']} {SNAPSHOT} -tclbatch run.tcl"], cwd=probe_dir, timeout=90) if e["rc"] == 0 else {"rc": -1, "stdout": "", "stderr": "skipped", "argv": [], "duration_s": 0, "timed_out": False}
            for nm, res in (("compile", c), ("elaborate", e), ("simulate", r)):
                info["steps"].append({"step": f"min_{nm}", "cmd": res["argv"], "rc": res["rc"],
                                      "stdout": res["stdout"][-2000:], "stderr": res["stderr"][-2000:],
                                      "duration_s": res["duration_s"], "ok": res["rc"] == 0})
            min_ok = c["rc"] == 0 and e["rc"] == 0 and r["rc"] == 0 and "AND_TEST_PASS" in (r["stdout"] + r["stderr"])
            info["steps"].append({"step": "min_sim_summary", "ok": min_ok})
            if not min_ok:
                info["status"] = "MIN_SIM_FAILED"
                info["detail"] = (f"minimal AND sim failed: xvlog_rc={c['rc']}, xelab_rc={e['rc']}, "
                                  f"xsim_rc={r['rc']}; see steps")
                return info
        finally:
            shutil.rmtree(probe_dir, ignore_errors=True)

    if do_synth_probe:
        syn = probe_vivado_synth(bin_dir)
        info["synth_probe"] = syn
        info["steps"].append({"step": "synth_license", "ok": syn.get("ok", False),
                              "rc": syn.get("rc"), "part": syn.get("part"),
                              "detail": syn.get("detail", "")})

    info["available"] = True
    info["status"] = "AVAILABLE"
    info["detail"] = f"XSim real probe passed: version + minimal compile/elaborate/run ({info['version']})"
    return info


def probe_vivado_synth(bin_dir: Path, part: str = "xc7a35tcpg236-1", timeout: int = 180) -> dict:
    tools = {"vivado": _tool(bin_dir, "vivado")}
    work = _short_root() / f"synthprobe_{os.getpid()}"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    (work / "tiny.v").write_text("module tiny(input a, input b, output y);\n  assign y = a & b;\nendmodule\n", encoding="ascii")
    (work / "tiny.tcl").write_text(
        "read_verilog tiny.v\n"
        f"synth_design -top tiny -part {part}\n"
        "report_utilization -file util.rpt\n"
        "puts \"SYNTH_PROBE_OK\"\n", encoding="ascii")
    res = _run(["cmd.exe", "/c", f"{tools['vivado']} -mode batch -source tiny.tcl -nojournal -nolog"],
               cwd=work, timeout=timeout)
    got_license = "Got license for feature 'Synthesis'" in (res["stdout"] + res["stderr"])
    ok = res["rc"] == 0 and "SYNTH_PROBE_OK" in (res["stdout"] + res["stderr"]) and not res["timed_out"]
    out = {
        "ok": ok, "rc": res["rc"], "part": part, "license_acquired": got_license,
        "duration_s": res["duration_s"], "timed_out": res["timed_out"],
        "stdout_tail": res["stdout"][-3000:], "stderr_tail": res["stderr"][-1500:],
        "detail": ("synthesis license acquired and tiny synth completed" if ok else
                   ("license not observed" if not got_license else "synth probe failed")),
    }
    shutil.rmtree(work, ignore_errors=True)
    return out


def _copy_back_and_clean(work: Path, case_dir: Path, log_prefix: str, commands, step: str):
    case_dir.mkdir(parents=True, exist_ok=True)
    # tool-native logs
    for nm in ("xvlog.log", "xelab.log", "xsim.log"):
        src = work / nm
        if src.exists():
            shutil.copy2(src, case_dir / f"{Path(nm).stem}_tool.log")
    # build outputs (rtl_output.mem etc.)
    if (work / "build").exists():
        shutil.copytree(work / "build", case_dir / "build", dirs_exist_ok=True)
    for vcd in work.glob("*.vcd"):
        shutil.copy2(vcd, case_dir / vcd.name)
    if (work / "src" / "000_xsim_defines.vh").exists():
        shutil.copy2(work / "src" / "000_xsim_defines.vh", case_dir / "000_xsim_defines.vh")
    # real elaborated snapshot directory
    if (work / "xsim.dir").exists():
        dst = case_dir / "xsim.dir"
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(work / "xsim.dir", dst)
    (case_dir / "xsim_run_info.json").write_text(
        '{\n'
        f'  "backend": "xsim-2018.1",\n'
        f'  "snapshot": "{SNAPSHOT}",\n'
        f'  "step": "{step}",\n'
        f'  "short_work_dir": "{work.as_posix()}",\n'
        f'  "copied_artifacts": ["xsim.dir", "build", "*.vcd", "*_tool.log", "000_xsim_defines.vh (when macros used)"],\n'
        f'  "run_tcl": "run all\\nquit\\n"\n'
        '}\n', encoding="utf-8")


def compile_run(case_dir: Path, sources, tops, defines, run_sim=True, run_timeout=180,
                compile_timeout=120, commands=None, step="", log_prefix=None):
    case_dir = Path(case_dir)
    bin_dir = Path(probe_xsim(do_min_sim=False)["bin_dir"])
    tools = {"xvlog": _tool(bin_dir, "xvlog"), "xelab": _tool(bin_dir, "xelab"),
             "xsim": _tool(bin_dir, "xsim")}
    short = _short_root() / (f"p{os.getpid()}_" + "".join(ch if ch.isalnum() or ch == "_" else "_" for ch in step))[:80]
    shutil.rmtree(short, ignore_errors=True)
    work = short / "work"
    (work / "src").mkdir(parents=True)
    staged = []
    used = set()
    for s in sources:
        p = Path(s)
        name = p.name
        if name in used:
            name = f"{len(staged)}_{name}"
        used.add(name)
        shutil.copy2(p, work / "src" / name)
        staged.append(f"src/{name}")
    import hashlib
    def _sha(x: Path) -> str:
        return hashlib.sha256(x.read_bytes()).hexdigest()
    staged_hash_lines = ["# staged source SHA-256 (path_in_work, original_path, sha256)"]
    for st, orig in zip(staged, sources):
        staged_hash_lines.append(st + chr(9) + str(Path(orig).resolve()) + chr(9) + _sha(work / st))
    case_dir.mkdir(parents=True, exist_ok=True)
    (case_dir / "staged_hashes.txt").write_text(chr(10).join(staged_hash_lines) + chr(10), encoding="utf-8")
    if (case_dir / "build").exists():
        shutil.copytree(case_dir / "build", work / "build")
    (work / "run.tcl").write_text("run all\nquit\n", encoding="ascii")

    prefix = log_prefix or "compile"
    dummy = {"stdout": "", "stderr": "", "rc": 0, "timed_out": False, "duration_s": 0, "argv": []}
    tag = step or "xsim"

    def save(res, base_name):
        _write_logs(res, case_dir / base_name)
        if commands is not None:
            commands.append({"step": f"{tag}_{base_name}", "argv": res["argv"], "rc": res["rc"],
                             "duration_s": res["duration_s"], "timed_out": res["timed_out"]})

    # 2018.1 xvlog.bat/loader splits "-d NAME=VAL" at '=' (treats VAL as a file).
    # Generate a first-file macro header instead; this is a test-side compat layer.
    define_lines = []
    for d in (defines or []):
        if "=" in d:
            nm, val = d.split("=", 1)
        else:
            nm, val = d, "1"
        define_lines.append(f"`define {nm} {val}\n")
    if define_lines:
        (work / "src" / "000_xsim_defines.vh").write_text("".join(define_lines), encoding="ascii")
        staged.insert(0, "src/000_xsim_defines.vh")
    xvlog = _run(["cmd.exe", "/c", f"{tools['xvlog']} -sv " + " ".join(staged)], cwd=work, timeout=compile_timeout)
    save(xvlog, f"{prefix}_xvlog")
    xvlog_blob = xvlog["stdout"] + "\n" + xvlog["stderr"]
    xvlog_ok = xvlog["rc"] == 0 and not xvlog["timed_out"] and "ERROR:" not in xvlog_blob
    if not xvlog_ok:
        xvlog["rc"] = xvlog["rc"] or 1
        if xvlog["rc"] == 0:
            xvlog["rc"] = 1
        _copy_back_and_clean(work, case_dir, prefix, commands, step)
        return xvlog, dummy, None

    top_args = " ".join(f"work.{t}" for t in tops)
    xelab = _run(["cmd.exe", "/c", f"{tools['xelab']} {top_args} -s {SNAPSHOT}"], cwd=work, timeout=compile_timeout)
    save(xelab, f"{prefix}_xelab")
    xelab_blob = xelab["stdout"] + "\n" + xelab["stderr"]
    xelab_ok = xelab["rc"] == 0 and not xelab["timed_out"] and "ERROR:" not in xelab_blob and (work / "xsim.dir" / SNAPSHOT).is_dir()
    comp = {
        "rc": 0 if (xvlog_ok and xelab_ok) else 1,
        "stdout": xvlog["stdout"] + "\n" + xelab["stdout"] + "\n",
        "stderr": xvlog["stderr"] + "\n" + xelab["stderr"] + "\n",
        "timed_out": xvlog["timed_out"] or xelab["timed_out"],
        "duration_s": round(xvlog["duration_s"] + xelab["duration_s"], 3),
        "argv": ["xvlog+", "xelab+"],
    }
    if comp["rc"] != 0 or not run_sim:
        combined = (
            f"# xsim compile+elaborate rc={comp['rc']} timed_out={comp['timed_out']}\n"
            f"--- xvlog ---\n{xvlog['stdout']}\n{xvlog['stderr']}\n"
            f"--- xelab ---\n{xelab['stdout']}\n{xelab['stderr']}\n")
        if prefix == "compile":
            (case_dir / "compile.log").write_text(combined, encoding="utf-8")
        else:
            (case_dir / f"{prefix}.compile.log").write_text(combined, encoding="utf-8")
        _copy_back_and_clean(work, case_dir, prefix, commands, step)
        return comp, dummy, None

    xsim = _run(["cmd.exe", "/c", f"{tools['xsim']} {SNAPSHOT} -tclbatch run.tcl"],
                cwd=work, timeout=run_timeout)
    save(xsim, f"{prefix}_xsim")
    combined_compile = (
        f"# xsim compile+elaborate rc={comp['rc']} timed_out={comp['timed_out']}\n"
        f"--- xvlog ---\n{xvlog['stdout']}\n{xvlog['stderr']}\n"
        f"--- xelab ---\n{xelab['stdout']}\n{xelab['stderr']}\n")
    combined_sim = (
        f"# xsim run rc={xsim['rc']} duration_s={xsim['duration_s']} timed_out={xsim['timed_out']} "
        f"snapshot={SNAPSHOT}\n"
        f"--- stdout ---\n{xsim['stdout']}\n--- stderr ---\n{xsim['stderr']}\n")
    if prefix == "compile":
        (case_dir / "compile.log").write_text(combined_compile, encoding="utf-8")
        (case_dir / "sim.log").write_text(combined_sim, encoding="utf-8")
    else:
        (case_dir / f"{prefix}.compile.log").write_text(combined_compile, encoding="utf-8")
        (case_dir / f"{prefix}.sim.log").write_text(combined_sim, encoding="utf-8")
    _copy_back_and_clean(work, case_dir, prefix, commands, step)
    shutil.rmtree(short, ignore_errors=True)
    return comp, xsim, None


def snapshot_ok(case_dir: Path) -> bool:
    snap = Path(case_dir) / "xsim.dir" / SNAPSHOT
    return snap.is_dir() and ((snap / "xsim.rtti").exists() or (snap / "xsim_script.tcl").exists())
