#!/usr/bin/env python3
"""Unified reproducible entry point for Phase 4A.

Every invocation records seed, V4-RH build_id, tool versions, arguments, exit
code and duration under runs/phase4a/cli_logs (or --log-dir). Commands never
invoke qa4a generators by default; only qa4a/check4a.py is executed as a
read-only verifier.
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
import os
import sys
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common4a as C
import xsim4a

ROOT = C.ROOT
SCRIPTS = C.SCRIPTS
SEED = 20261222
MODEL_REL = "model/phase4a/model4a.py"
DEFAULT_LOG_DIR = C.RUNS / "cli_logs"
_TOOL_CACHE = None


def build_id() -> str:
    m = json.loads((ROOT / "manifests" / "V4-RH.json").read_text(encoding="utf-8"))
    return m["build_id"]


def tool_versions() -> dict:
    global _TOOL_CACHE
    if _TOOL_CACHE is not None:
        return _TOOL_CACHE
    import numpy as np
    try:
        import matplotlib
        mpl = matplotlib.__version__
    except Exception as exc:  # pragma: no cover
        mpl = f"missing: {exc}"

    def _wsl_tools():
        r = C.run_wsl("iverilog -V | head -1; yosys -V", timeout=90)
        return r["rc"], (r["stdout"] + r["stderr"]).strip()

    def _xsim():
        try:
            return xsim4a.version()
        except Exception as exc:  # pragma: no cover
            return {"rc": -1, "text": f"error: {exc}"}

    def _vivado():
        try:
            r = C.run_cmd([C.VIVADO_BIN / "vivado.bat", "-version"], timeout=60)
            first = next((ln.strip() for ln in r["stdout"].splitlines() if ln.strip()), "")
            return {"rc": r["rc"], "text": first}
        except Exception as exc:  # pragma: no cover
            return {"rc": -1, "text": f"error: {exc}"}

    with ThreadPoolExecutor(max_workers=3) as ex:
        f_iv = ex.submit(_wsl_tools)
        f_xs = ex.submit(_xsim)
        f_vi = ex.submit(_vivado)
        iv_rc, iv_text = f_iv.result()
        xs = f_xs.result()
        vi = f_vi.result()
    _TOOL_CACHE = {
        "python": sys.version.splitlines()[0],
        "numpy": np.__version__,
        "matplotlib": mpl,
        "iverilog_yosys": {"rc": iv_rc, "text": iv_text},
        "xsim": {"rc": xs.get("rc"), "text": xs.get("text")},
        "vivado": vi,
    }
    return _TOOL_CACHE


def _rel_display(p: Path) -> str:
    try:
        return Path(p).resolve().relative_to(ROOT.resolve()).as_posix()
    except ValueError:
        return str(p)


def _sha_file(p: Path) -> str:
    h = hashlib.sha256()
    with Path(p).open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _resolve_log_dir(arg) -> Path:
    if arg is None:
        env = os.environ.get("FA4A_LOG_DIR")
        if env:
            return Path(env) if Path(env).is_absolute() else (ROOT / env)
        return DEFAULT_LOG_DIR
    p = Path(arg)
    return p if p.is_absolute() else (ROOT / p)


class Cmd:
    def __init__(self, name: str, ns, log_dir: Path):
        self.name = name
        self.ns = ns
        self.log_dir = log_dir
        self.t0 = time.time()
        self.started = C.now_iso()
        self.child_records = []
        self.lines = []
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.stamp = time.strftime("%Y%m%d_%H%M%S")
        self.tools = tool_versions()

    def note(self, text: str):
        self.lines.append(text)
        print(text, flush=True)

    def child(self, stem: str, script_rel: str, args: list[str], timeout: int = 1800,
              save_named: bool = False) -> dict:
        script = ROOT / script_rel
        display = "python " + script_rel + (" " + " ".join(args) if args else "")
        t0 = time.time()
        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        r = C.run_cmd([sys.executable, str(script)] + args, cwd=ROOT, timeout=timeout, env=env)
        rec = {
            "stem": stem, "display": display, "argv": [script_rel] + args,
            "script": script_rel, "script_sha256": _sha_file(script),
            "timeout_s": timeout, "rc": r["rc"], "duration_s": round(time.time() - t0, 3),
            "started": r["started"], "stdout": r["stdout"], "stderr": r["stderr"],
        }
        self.child_records.append({k: v for k, v in rec.items() if k not in ("stdout", "stderr")})
        self.lines.append(f"[child {stem}] {display} -> rc={rec['rc']} duration={rec['duration_s']}s")
        self.lines.append((rec["stdout"] or "").rstrip())
        if rec["stderr"]:
            self.lines.append("[stderr] " + (rec["stderr"] or "").rstrip())
        if save_named:
            self._write_named(stem, rec)
        return rec

    def call(self, stem: str, fn, *args, **kwargs) -> dict:
        t0 = time.time()
        buf, ebuf = io.StringIO(), io.StringIO()
        err = None
        try:
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(ebuf):
                rc = fn(*args, **kwargs)
            rc = 0 if rc is None else int(rc)
        except Exception:
            err = traceback.format_exc()
            rc = 1
        rec = {"stem": stem, "rc": rc, "duration_s": round(time.time() - t0, 3),
               "stdout": buf.getvalue(), "stderr": ebuf.getvalue() + (err or "")}
        self.child_records.append({k: rec[k] for k in ("stem", "rc", "duration_s")})
        if rec["stdout"].strip():
            self.lines.append(rec["stdout"].rstrip())
        if rec["stderr"].strip():
            self.lines.append("[stderr] " + rec["stderr"].rstrip())
        print(f"[{stem}] rc={rc} duration={rec['duration_s']}s", flush=True)
        return rec

    def _write_named(self, stem: str, rec: dict):
        header = (
            f"# Phase 4A command: {self.name} / {stem}\n"
            f"# seed: {SEED}\n"
            f"# build_id: {build_id()}\n"
            f"# model_sha256: {_sha_file(ROOT / MODEL_REL) if (ROOT / MODEL_REL).is_file() else ''}\n"
            f"# argv: {rec.get('display', rec.get('argv', ''))}\n"
            f"# cwd: .\n"
            f"# started: {rec.get('started', self.started)}\n"
            f"# rc={rec.get('rc')} duration_s={rec.get('duration_s')}\n"
            f"--- stdout ---\n{rec.get('stdout', '')}\n"
            f"--- stderr ---\n{rec.get('stderr', '')}\n"
        )
        (self.log_dir / f"{stem}.log").write_text(header, encoding="utf-8", newline="\n")
        meta = {k: v for k, v in rec.items() if k not in ("stdout", "stderr")}
        meta.update({"command": self.name, "seed": SEED, "build_id": build_id(),
                     "model_sha256": _sha_file(ROOT / MODEL_REL) if (ROOT / MODEL_REL).is_file() else "",
                     "tools": self.tools})
        C.write_json(self.log_dir / f"{stem}.json", meta)

    def finish(self, rc: int, result=None) -> int:
        rc = int(rc)
        ended = C.now_iso()
        duration = round(time.time() - self.t0, 3)
        args_dict = {k: v for k, v in vars(self.ns).items() if k not in ("func",)}
        meta = {
            "command": self.name,
            "argv": [Path(sys.argv[0]).as_posix()] + sys.argv[1:],
            "args_relative": ["scripts/phase4a/fa4a.py"] + sys.argv[1:],
            "params": args_dict,
            "seed": SEED,
            "build_id": build_id(),
            "model_sha256": _sha_file(ROOT / MODEL_REL) if (ROOT / MODEL_REL).is_file() else "",
            "tools": self.tools,
            "started": self.started,
            "ended": ended,
            "duration_s": duration,
            "rc": rc,
            "children": self.child_records,
            "result": result,
        }
        base = f"{self.stamp}_{self.name}"
        C.write_json(self.log_dir / f"{base}.json", meta)
        body = (
            f"# Phase 4A command: {self.name}\n"
            f"# seed: {SEED}\n"
            f"# build_id: {meta['build_id']}\n"
            f"# model_sha256: {meta['model_sha256']}\n"
            f"# args: {json.dumps(args_dict, ensure_ascii=False)}\n"
            f"# started: {self.started}\n# ended: {ended}\n"
            f"# rc={rc} duration_s={duration}\n"
            f"--- tools ---\n{json.dumps(self.tools, ensure_ascii=False, indent=2)}\n"
            f"--- output ---\n" + "\n".join(self.lines) + "\n"
        )
        (self.log_dir / f"{base}.log").write_text(body, encoding="utf-8", newline="\n")
        if result is not None:
            print(json.dumps({"command": self.name, "rc": rc, "duration_s": duration,
                              "result": result}, ensure_ascii=False, indent=2), flush=True)
        else:
            print(f"{self.name}: rc={rc} duration_s={duration}", flush=True)
        return rc


def _qa_hashes() -> dict:
    import baseline4a
    return baseline4a.HANDOFF_QA_SHA


def _v4rh_hashes() -> list[tuple[str, str, str]]:
    rows = []
    for ln in (ROOT / "qa4a" / "v4rh.sha256").read_text(encoding="utf-8").splitlines():
        if not ln.strip():
            continue
        h, relp = ln.split(None, 1)
        relp = relp.strip()
        fp = ROOT / relp
        rows.append((relp, h, _sha_file(fp) if fp.is_file() else ""))
    return rows


def cmd_env(ns, cmd: Cmd) -> int:
    qa = []
    for fn, want in _qa_hashes().items():
        fp = ROOT / "qa4a" / fn
        got = _sha_file(fp) if fp.is_file() else ""
        qa.append({"file": fn, "ok": got == want, "sha256": got})
    v4 = [{"file": p, "ok": g == h} for p, h, g in _v4rh_hashes()]
    result = {
        "seed": SEED, "build_id": build_id(),
        "model_sha256": _sha_file(ROOT / MODEL_REL),
        "tools": cmd.tools,
        "qa4a_files_ok": all(x["ok"] for x in qa),
        "v4rh_files_ok": all(x["ok"] for x in v4),
        "qa4a_files": qa, "v4rh_file_count": len(v4),
        "reports": sorted(p.name for p in C.REPORTS.glob("*") if p.is_file()),
        "figures": sorted(p.name for p in C.FIGURES.glob("fig*") if p.is_file()),
    }
    cmd.lines.append(json.dumps(result, ensure_ascii=False, indent=2))
    return cmd.finish(0 if result["qa4a_files_ok"] and result["v4rh_files_ok"] else 1, result)


def _save_check_log(rec: dict) -> None:
    body = (
        "# command: python qa4a/check4a.py .\n"
        f"# seed: {SEED}\n# build_id: {build_id()}\n"
        "# cwd: .\n"
        f"# rc={rec['rc']} duration_s={rec['duration_s']}\n"
        f"--- stdout ---\n{rec['stdout']}\n"
        f"--- stderr ---\n{rec['stderr']}\n"
    )
    (C.RUNS / "check4a.log").write_text(body, encoding="utf-8", newline="\n")


def _run_checker(cmd: Cmd, save_named: bool = False) -> dict:
    rec = cmd.child("check4a", "qa4a/check4a.py", ["."], timeout=600, save_named=save_named)
    _save_check_log(rec)
    return rec


def cmd_quick(ns, cmd: Cmd) -> int:
    qa_bad = []
    for fn, want in _qa_hashes().items():
        fp = ROOT / "qa4a" / fn
        got = _sha_file(fp) if fp.is_file() else ""
        if got != want:
            qa_bad.append(fn)
    v4_bad = [p for p, h, g in _v4rh_hashes() if g != h]
    chk = _run_checker(cmd, save_named=bool(getattr(ns, "named", False)))
    rows = {}
    for name, path in (("matrix4a.csv", C.REPORTS / "matrix4a.csv"),
                       ("rtl4a.csv", C.REPORTS / "rtl4a.csv"),
                       ("synth4a.csv", C.REPORTS / "synth4a.csv"),
                       ("exp4a.csv", C.REPORTS / "exp4a.csv")):
        rows[name] = (sum(1 for _ in path.open(encoding="utf-8-sig")) - 1) if path.is_file() else None
    ok = (not qa_bad and not v4_bad and chk["rc"] == 0
          and "OK 13984 rows" in chk["stdout"]
          and rows.get("matrix4a.csv") == 13984 and rows.get("rtl4a.csv") == 133
          and rows.get("synth4a.csv") == 8)
    result = {"mode": "quick", "qa4a_bad": qa_bad, "v4rh_bad": v4_bad,
              "check_rc": chk["rc"], "check_ok": "OK 13984 rows" in chk["stdout"],
              "report_rows": rows, "ok": bool(ok), "check_log": "runs/phase4a/check4a.log"}
    cmd.lines.append(json.dumps(result, ensure_ascii=False, indent=2))
    return cmd.finish(0 if ok else 1, result)


def cmd_baseline(ns, cmd: Cmd) -> int:
    args = []
    if ns.phase36_root:
        args += ["--phase36-root", ns.phase36_root]
    if ns.phase36_zip:
        args += ["--phase36-zip", ns.phase36_zip]
    rec = cmd.child("baseline", "scripts/phase4a/baseline4a.py", args, timeout=900,
                    save_named=bool(getattr(ns, "named", False)))
    res = None
    p = C.REPORTS / "baseline_checks.json"
    if p.is_file():
        res = {"overall_ok": json.loads(p.read_text(encoding="utf-8")).get("overall_ok")}
    return cmd.finish(rec["rc"], res)


def cmd_dev(ns, cmd: Cmd) -> int:
    rec = cmd.child("dev", "scripts/phase4a/software4a.py", ["dev"], timeout=1800,
                    save_named=bool(getattr(ns, "named", False)))
    res = {"dev_freeze": "reports/dev_freeze.json",
           "dev_freeze_sha256": _sha_file(C.REPORTS / "dev_freeze.json")
           if (C.REPORTS / "dev_freeze.json").is_file() else None}
    return cmd.finish(rec["rc"], res)


def cmd_full(ns, cmd: Cmd) -> int:
    rec = cmd.child("full", "scripts/phase4a/software4a.py", ["full"], timeout=1800,
                    save_named=bool(getattr(ns, "named", False)))
    ok = rec["rc"] == 0 and "OK 13984 rows" in rec["stdout"]
    if ok:
        chk = _run_checker(cmd, save_named=False)
        ok = chk["rc"] == 0 and "OK 13984 rows" in chk["stdout"]
    res = {"outputs_sha256": _sha_file(C.REPORTS / "outputs.npy")
           if (C.REPORTS / "outputs.npy").is_file() else None,
           "matrix4a_sha256": _sha_file(C.REPORTS / "matrix4a.csv")
           if (C.REPORTS / "matrix4a.csv").is_file() else None,
           "check_ok": ok}
    return cmd.finish(0 if ok else 1, res)


def cmd_scalar(ns, cmd: Cmd) -> int:
    import analysis_extra
    rec = cmd.call("scalar_report", analysis_extra.scalar_report)
    p = C.REPORTS / "scalar_check.json"
    res = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else None
    ok = rec["rc"] == 0 and res is not None and res.get("failed") == 0 and res.get("groups") == 1196
    return cmd.finish(0 if ok else 1, res)


def cmd_summary(ns, cmd: Cmd) -> int:
    import analysis4a
    import analysis_extra
    which = ns.which
    fns = {
        "summary": analysis4a.summary_report,
        "score": analysis4a.score_report,
        "range": analysis4a.range_report,
        "shift": analysis4a.shift_report,
        "worst": analysis_extra.worst_report,
        "reciprocal": analysis_extra.reciprocal_report,
        "negatives": analysis_extra.negatives_report,
        "scalar": analysis_extra.scalar_report,
    }
    todo = list(fns) if which == "all" else [which]
    rcs = {}
    for name in todo:
        rec = cmd.call(name, fns[name])
        rcs[name] = rec["rc"]
    res = {"which": which, "steps": rcs}
    return cmd.finish(0 if all(v == 0 for v in rcs.values()) else 1, res)


def cmd_exp(ns, cmd: Cmd) -> int:
    rec = cmd.child("exp", "scripts/phase4a/exp4a.py", [], timeout=2400,
                    save_named=bool(getattr(ns, "named", False)))
    checks_p = C.RUNS / "exp" / "exp_checks.json"
    chk = json.loads(checks_p.read_text(encoding="utf-8")) if checks_p.is_file() else {}
    res = {"exp4a_rows": sum(1 for _ in (C.REPORTS / "exp4a.csv").open(encoding="utf-8-sig")) - 1
           if (C.REPORTS / "exp4a.csv").is_file() else None,
           "overall_ok": chk.get("overall_ok"),
           "rtl_exp_lane_pass": (chk.get("rtl_exhaustive") or {}).get("pass")}
    ok = rec["rc"] == 0 and chk.get("overall_ok") is True
    return cmd.finish(0 if ok else 1, res)


def cmd_single(ns, cmd: Cmd) -> int:
    import numpy as np
    import model4a as M
    import software4a as S
    import analysis_extra as AE
    cs, a, rows_cfg, cfgs, roms, o64 = S.load_data()
    cfg_by = {c["config"]: c for c in cfgs}
    if ns.config not in cfg_by:
        raise SystemExit(f"unknown config {ns.config}; choices={list(cfg_by)}")
    case_by = {c["case"]: j for j, c in enumerate(cs)}
    if ns.case not in case_by:
        raise SystemExit(f"unknown case {ns.case}")
    if not (0 <= ns.row < 16 and 0 <= ns.col < 32):
        raise SystemExit("row must be 0..15 and col 0..31")
    e = int(ns.exp)
    if e not in (0, 1):
        raise SystemExit("--exp must be 0 (LUT) or 1 (BASE2)")
    mode = S.EXP_MODES[e]
    j = case_by[ns.case]
    q, k, v = a[j]
    q64, k64, v64 = q.astype(np.int64), k.astype(np.int64), v.astype(np.int64)
    cfg = cfg_by[ns.config]
    det = M.attention4a(q64, k64, v64, cfg, mode, roms, detail=True)
    refdet = M.attention4a(q64, k64, v64, cfgs[0], mode, roms, detail=True)
    r, col = int(ns.row), int(ns.col)
    out_code = int(det["output"][r, col])
    ref_code = int(refdet["output"][r, col])
    o64v = float(o64[j, r, col])
    err = out_code / 256.0 - o64v
    first = AE._first_div(det, refdet)
    result = {
        "exp": e, "mode": mode, "config": ns.config, "case": ns.case,
        "case_idx": j, "group": cs[j]["group"], "split": cs[j]["split"],
        "row": r, "col": col,
        "ref_O64": o64v, "ref_Oref_code": ref_code, "ref_Oref_value": ref_code / 256.0,
        "test_O_code": out_code, "test_O_value": out_code / 256.0,
        "abs_err": abs(err), "signed_err": err,
        "delta_vs_ref": (out_code - ref_code) / 256.0,
        "case_site_sat": int(det["site_sat"]), "case_output_sat": int(det["output_sat"]),
        "sat_breakdown": {k: int(v) for k, v in det["sat_breakdown"].items()},
        "first_divergence_stage": first,
        "cfg": cfg,
        "repro_command": (f"python scripts/phase4a/fa4a.py single --exp {e} --config {ns.config} "
                          f"--case {ns.case} --row {r} --col {col} --detail"),
    }
    if ns.detail:
        result["detail"] = {
            "before_REF": AE._elem_intermediates(refdet, q64, k64, v64, r, col),
            "after_config": AE._elem_intermediates(det, q64, k64, v64, r, col),
        }
    text = json.dumps(result, ensure_ascii=False, indent=2, default=lambda o: int(o))
    cmd.lines.append(text)
    if ns.out:
        outp = Path(ns.out)
        if not outp.is_absolute():
            outp = ROOT / outp
        C.write_json(outp, result)
    # Match the numeric values exposed in reports/worst_cases.csv when requested.
    return cmd.finish(0, result)


def cmd_rtl(ns, cmd: Cmd) -> int:
    kind = ns.kind
    flags = bool(getattr(ns, "named", False))
    if kind == "quantizer":
        args = []
        if ns.only:
            args += ["--only", ns.only]
        if ns.skip_xsim:
            args += ["--skip-xsim"]
        rec = cmd.child("quantizer", "scripts/phase4a/quant4a.py", args, timeout=1800,
                        save_named=flags)
        res = {"only": ns.only, "log_rc": rec["rc"]}
        if ns.only:
            dp = C.RUNS / "quantizer" / f"debug_{ns.only}.json"
            if dp.is_file():
                got = json.loads(dp.read_text(encoding="utf-8"))["results"][0]
                res.update({"icarus_pass": got["icarus"]["pass"], "xsim_pass": (got.get("xsim") or {}).get("pass")})
        else:
            sp = C.RUNS / "quantizer" / "quantizer_summary.json"
            if sp.is_file():
                sm = json.loads(sp.read_text(encoding="utf-8"))
                res.update({"all_pass": sm.get("all_pass"), "icarus_pass": sm.get("icarus_pass"),
                            "xsim_pass": sm.get("xsim_pass")})
        if ns.only:
            ok = (rec["rc"] == 0 and res.get("icarus_pass") is True
                  and (ns.skip_xsim or res.get("xsim_pass") is True))
        else:
            ok = rec["rc"] == 0 and res.get("all_pass") is True
        return cmd.finish(0 if ok else 1, res)
    if kind == "dot":
        args = []
        if ns.only:
            args += ["--only", ns.only]
        if ns.skip_xsim:
            args += ["--skip-xsim"]
        rec = cmd.child("dot", "scripts/phase4a/dot4a.py", args, timeout=1800, save_named=flags)
        res = {"only": ns.only, "log_rc": rec["rc"]}
        if ns.only:
            rp = C.RUNS / "dot" / ns.only / "result.json"
            if rp.is_file():
                row = json.loads(rp.read_text(encoding="utf-8"))
                res.update({"iverilog_full_pass": row["iverilog_full"]["pass"],
                            "iverilog_full_dots": row["iverilog_full"]["dots"],
                            "iverilog_control_pass": row["iverilog_control"]["pass"],
                            "xsim_pass": (row.get("xsim") or {}).get("pass")})
            ok = rec["rc"] == 0 and res.get("iverilog_full_pass") is True and res.get("iverilog_control_pass") is True
            if not ns.skip_xsim:
                ok = ok and res.get("xsim_pass") is True
        else:
            sp = C.RUNS / "dot" / "dot_summary.json"
            if sp.is_file():
                sm = json.loads(sp.read_text(encoding="utf-8"))
                res.update({"all_pass": sm.get("all_pass"),
                            "total_dots": sm.get("iberilog_full_total_dots")})
            ok = rec["rc"] == 0 and res.get("all_pass") is True
        return cmd.finish(0 if ok else 1, res)
    if kind == "joint":
        args = ["--only", ns.only] if ns.only else []
        if ns.profile:
            args += ["--profile", ns.profile]
        args += ["--workers", str(ns.workers)]
        rec = cmd.child("joint", "scripts/phase4a/rtl4a.py", args, timeout=3600, save_named=flags)
        res = {"only": ns.only, "profile": ns.profile, "log_rc": rec["rc"]}
        if ns.only:
            # parse PASS row ids from output line
            passes = [ln for ln in rec["stdout"].splitlines() if ns.only in ln and "PASS" in ln]
            res["row_pass"] = bool(passes)
            ok = rec["rc"] == 0 and bool(passes)
        else:
            sp = C.RUNS / "joint" / "joint_summary.json"
            if sp.is_file():
                sm = json.loads(sp.read_text(encoding="utf-8"))
                res.update({"status": sm.get("status"), "joint_rows_total": sm.get("joint_rows_total")})
            ok = rec["rc"] == 0 and res.get("status") == "PASS"
        return cmd.finish(0 if ok else 1, res)
    if kind == "all":
        rcs = {}
        rcs["quantizer"] = cmd.child("quantizer", "scripts/phase4a/quant4a.py", [], timeout=1800)["rc"]
        rcs["dot"] = cmd.child("dot", "scripts/phase4a/dot4a.py", [], timeout=1800)["rc"]
        rcs["joint"] = cmd.child("joint", "scripts/phase4a/rtl4a.py", ["--workers", str(ns.workers)], timeout=7200)["rc"]
        return cmd.finish(0 if all(v == 0 for v in rcs.values()) else 1, {"steps": rcs})
    raise ValueError(kind)


def cmd_synth(ns, cmd: Cmd) -> int:
    args = []
    if ns.only:
        args += ["--only", ns.only]
    if ns.force:
        args += ["--force"]
    if ns.report_only:
        args += ["--report-only"]
    args += ["--workers", str(ns.workers)]
    rec = cmd.child("synth", "scripts/phase4a/synth4a.py", args, timeout=7200,
                    save_named=bool(getattr(ns, "named", False)))
    sp = C.RUNS / "synth" / "synth_summary.json"
    res = {"log_rc": rec["rc"]}
    if sp.is_file():
        sm = json.loads(sp.read_text(encoding="utf-8"))
        res.update({"all_pass": sm.get("all_pass"), "rows": sm.get("rows"),
                    "elapsed_s": sm.get("elapsed_s")})
    return cmd.finish(0 if rec["rc"] == 0 and res.get("all_pass") is True else 1, res)


def cmd_figs(ns, cmd: Cmd) -> int:
    rec = cmd.child("figs", "figures/plot4a.py", [], timeout=900,
                    save_named=bool(getattr(ns, "named", False)))
    figs = sorted(p.name for p in C.FIGURES.glob("fig*"))
    return cmd.finish(rec["rc"], {"figures": figs})


def cmd_check(ns, cmd: Cmd) -> int:
    import csv
    chk = _run_checker(cmd, save_named=bool(getattr(ns, "named", False)))
    checks = {}
    checks["check4a_ok"] = chk["rc"] == 0 and "OK 13984 rows" in chk["stdout"]
    # scalar check summary
    sp = C.REPORTS / "scalar_check.json"
    if sp.is_file():
        sc = json.loads(sp.read_text(encoding="utf-8"))
        checks["scalar_groups"] = sc.get("groups")
        checks["scalar_failed"] = sc.get("failed")
    # sizes / counts
    counts = {}
    for name in ("matrix4a.csv", "summary4a.csv", "score_stats.csv", "range_stats.csv",
                 "shift_control.csv", "rtl4a.csv", "synth4a.csv", "exp4a.csv", "worst_cases.csv"):
        p = C.REPORTS / name
        counts[name] = (sum(1 for _ in p.open(encoding="utf-8-sig")) - 1) if p.is_file() else None
    checks["report_rows"] = counts
    checks["matrix_13984"] = counts.get("matrix4a.csv") == 13984
    checks["rtl_rows_133"] = counts.get("rtl4a.csv") == 133
    checks["synth_rows_8"] = counts.get("synth4a.csv") == 8
    # integration unique 102
    ints = list(csv.DictReader((C.QA / "integration.csv").open(encoding="utf-8-sig")))
    keys = [(r["sim"], r["case"], r["config"], r["exp"], r["profile"]) for r in ints]
    checks["integration_rows"] = len(ints)
    checks["integration_unique"] = len(set(keys)) == len(keys) == 102
    # rtl4a rows PASS summary and integration coverage
    rtl_rows = list(csv.DictReader((C.REPORTS / "rtl4a.csv").open(encoding="utf-8-sig")))
    jrows = [r for r in rtl_rows if r.get("section", "").startswith("joint")]
    checks["rtl_joint_rows"] = len(jrows)
    checks["rtl_joint_all_pass"] = len(jrows) == 102 and all(r.get("status") == "PASS" for r in jrows)
    synth_rows = list(csv.DictReader((C.REPORTS / "synth4a.csv").open(encoding="utf-8-sig")))
    checks["synth_all_pass"] = len(synth_rows) == 8 and all(r.get("status") == "PASS" for r in synth_rows)
    qa_bad = [fn for fn, want in _qa_hashes().items()
              if (_sha_file(ROOT / "qa4a" / fn) if (ROOT / "qa4a" / fn).is_file() else "") != want]
    v4_bad = [p for p, h, g in _v4rh_hashes() if g != h]
    checks["qa4a_unchanged"] = not qa_bad
    checks["v4rh_unchanged"] = not v4_bad
    # report paths must not embed personal absolute prefixes in text reports
    ok = all([checks["check4a_ok"], checks["matrix_13984"], checks["rtl_rows_133"],
              checks["synth_rows_8"], checks["integration_unique"], checks["rtl_joint_all_pass"],
              checks["synth_all_pass"], checks["qa4a_unchanged"], checks["v4rh_unchanged"],
              checks.get("scalar_failed") == 0, checks.get("scalar_groups") == 1196])
    checks["ok"] = bool(ok)
    cmd.lines.append(json.dumps(checks, ensure_ascii=False, indent=2))
    return cmd.finish(0 if ok else 1, checks)


def cmd_reverify(ns, cmd: Cmd) -> int:
    log_dir = cmd.log_dir
    steps = []
    ok_all = True

    def run_step(stem, script_rel, args, timeout=3600):
        nonlocal ok_all
        rec = cmd.child(stem, script_rel, args, timeout=timeout, save_named=True)
        steps.append({"stem": stem, "script": script_rel, "args": args, "rc": rec["rc"],
                      "duration_s": rec["duration_s"], "log": _rel_display(log_dir / f"{stem}.log")})
        if rec["rc"] != 0:
            ok_all = False
        return rec

    r_full = run_step("full", "scripts/phase4a/software4a.py", ["full"], timeout=1800)
    r_chk = run_step("check4a", "qa4a/check4a.py", ["."], timeout=600)
    _save_check_log(r_chk)
    full_ok = r_full["rc"] == 0 and "OK 13984 rows" in r_full["stdout"]
    chk_ok = r_chk["rc"] == 0 and "OK 13984 rows" in r_chk["stdout"]
    if not (full_ok and chk_ok):
        ok_all = False
    r_quant = run_step("quantizer_input_qkv8_4_rne", "scripts/phase4a/quant4a.py",
                       ["--only", "input_qkv8_4_rne"], timeout=900)
    quant_ok = (r_quant["rc"] == 0 and "icarus=PASS" in r_quant["stdout"]
                and "xsim=PASS" in r_quant["stdout"])
    r_dot = run_step("dot_qkv0", "scripts/phase4a/dot4a.py", ["--only", "QKV0"], timeout=1200)
    dot_ok = (r_dot["rc"] == 0 and all(t in r_dot["stdout"] for t in
                                       ("full=PASS", "ctrl=PASS", "xsim=PASS")))
    r_j1 = run_step("joint_xsim_normal_MIX660_sample_e0", "scripts/phase4a/rtl4a.py",
                    ["--only", "joint_xsim_normal_MIX660_sample_e0"], timeout=1800)
    j1_ok = r_j1["rc"] == 0 and "joint_xsim_normal_MIX660_sample_e0 PASS" in r_j1["stdout"]
    r_j2 = run_step("joint_icarus_normal_K6_edge_k_lsb_e1", "scripts/phase4a/rtl4a.py",
                    ["--only", "joint_icarus_normal_K6_edge_k_lsb_e1"], timeout=1800)
    j2_ok = r_j2["rc"] == 0 and "joint_icarus_normal_K6_edge_k_lsb_e1 PASS" in r_j2["stdout"]
    if not (quant_ok and dot_ok and j1_ok and j2_ok):
        ok_all = False
    result = {
        "ok": bool(ok_all),
        "full_ok": bool(full_ok), "check4a_ok": bool(chk_ok),
        "quantizer_ok": bool(quant_ok), "dot_ok": bool(dot_ok),
        "joint_mix660_sample_lut_ok": bool(j1_ok),
        "joint_k6_edge_k_lsb_base2_ok": bool(j2_ok),
        "checker_line": next((ln.strip() for ln in r_chk["stdout"].splitlines() if ln.startswith("OK ")), ""),
        "steps": steps,
        "boundary_note": ("Fresh short-path extract recheck: full 13984-row software matrix, one quantizer "
                          "unit format, one narrow dot version, one MIX660 LUT joint XSim row, one edge_k_lsb "
                          "K6 BASE2 joint Icarus normal row."),
    }
    cmd.lines.append(json.dumps(result, ensure_ascii=False, indent=2))
    C.write_json(log_dir / "reverify_summary.json", {
        "seed": SEED, "build_id": build_id(), "started": cmd.started, "ended": C.now_iso(),
        "duration_s": round(time.time() - cmd.t0, 3), "tools": cmd.tools,
        "params": {k: v for k, v in vars(cmd.ns).items() if k not in ("func",)},
        "result": result,
    })
    return cmd.finish(0 if ok_all else 1, result)


def cmd_pack(ns, cmd: Cmd) -> int:
    import package4a as P
    mp, n = P.write_manifest(ROOT)
    info = P.make_zip(Path(ns.out), ROOT)
    info["manifest_entries"] = n
    info["manifest_sha256"] = C.sha256_file(mp)
    cmd.lines.append(json.dumps(info, ensure_ascii=False, indent=2))
    return cmd.finish(0, info)


def cmd_review(ns, cmd: Cmd) -> int:
    import package4a as P
    res = P.review(ROOT, Path(ns.zip) if ns.zip else None)
    cmd.lines.append(json.dumps(res, ensure_ascii=False, indent=2))
    return cmd.finish(0 if res["ok"] else 1, res)


def build_parser():
    ap = argparse.ArgumentParser(description="Phase 4A unified entry point")
    ap.add_argument("--log-dir", default=None,
                    help="directory for command logs (default runs/phase4a/cli_logs)")
    ap.add_argument("--named", action="store_true",
                    help="also write fixed-name <step>.log/<step>.json logs in the log directory")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("env", help="show tools, frozen hashes, deliverables")
    p.set_defaults(func=cmd_env)
    p = sub.add_parser("quick", help="fast frozen-hash + official checker + report row counts")
    p.set_defaults(func=cmd_quick)
    p = sub.add_parser("baseline", help="baseline/environment/golden/Phase3.6 cross-check")
    p.add_argument("--phase36-root", default=None)
    p.add_argument("--phase36-zip", default=None)
    p.set_defaults(func=cmd_baseline)
    p = sub.add_parser("dev", help="re-run dev split freeze (explicit; overwrites dev_freeze.json)")
    p.set_defaults(func=cmd_dev)
    p = sub.add_parser("full", help="run full 46x2x152 software matrix + official checker")
    p.set_defaults(func=cmd_full)
    p = sub.add_parser("single", help="inspect one output element and intermediates")
    p.add_argument("--exp", type=int, required=True, choices=[0, 1])
    p.add_argument("--config", required=True)
    p.add_argument("--case", required=True)
    p.add_argument("--row", type=int, default=0)
    p.add_argument("--col", type=int, default=0)
    p.add_argument("--detail", action="store_true")
    p.add_argument("--out", default=None)
    p.set_defaults(func=cmd_single)
    p = sub.add_parser("scalar", help="independent scalar model check (1196 groups)")
    p.set_defaults(func=cmd_scalar)
    p = sub.add_parser("summary", help="rebuild analysis reports")
    p.add_argument("--which", default="all",
                   choices=["all", "summary", "score", "range", "shift", "worst", "scalar",
                            "reciprocal", "negatives"])
    p.set_defaults(func=cmd_summary)
    p = sub.add_parser("exp", help="Exp special-topic analysis and Exp lane rerun")
    p.set_defaults(func=cmd_exp)
    p = sub.add_parser("rtl", help="RTL unit / joint simulations")
    rsub = p.add_subparsers(dest="kind", required=True)
    q = rsub.add_parser("quantizer")
    q.add_argument("--only", default=None)
    q.add_argument("--skip-xsim", action="store_true")
    q.set_defaults(func=cmd_rtl)
    d = rsub.add_parser("dot")
    d.add_argument("--only", default=None)
    d.add_argument("--skip-xsim", action="store_true")
    d.set_defaults(func=cmd_rtl)
    j = rsub.add_parser("joint")
    j.add_argument("--only", default=None)
    j.add_argument("--profile", default=None)
    j.add_argument("--workers", type=int, default=6)
    j.set_defaults(func=cmd_rtl)
    a = rsub.add_parser("all")
    a.add_argument("--workers", type=int, default=6)
    a.set_defaults(func=cmd_rtl)
    p = sub.add_parser("synth", help="Vivado 2018.1 OOC synthesis / dot place-and-route")
    p.add_argument("--only", default=None)
    p.add_argument("--force", action="store_true")
    p.add_argument("--report-only", action="store_true")
    p.add_argument("--workers", type=int, default=4)
    p.set_defaults(func=cmd_synth)
    p = sub.add_parser("figs", help="rebuild five figure groups")
    p.set_defaults(func=cmd_figs)
    p = sub.add_parser("check", help="official checker + local report/coverage/hash checks")
    p.set_defaults(func=cmd_check)
    p = sub.add_parser("reverify", help="fresh-package recheck: full + quantizer + dot + two joint rows")
    p.set_defaults(func=cmd_reverify)
    p = sub.add_parser("pack", help="write manifest.sha256 and build delivery zip")
    p.add_argument("--out", required=True, help="output zip path outside the package root")
    p.set_defaults(func=cmd_pack)
    p = sub.add_parser("review", help="verify manifest, relative paths, hashes and archive entries")
    p.add_argument("--zip", default=None)
    p.set_defaults(func=cmd_review)
    return ap


def main(argv=None) -> int:
    ap = build_parser()
    ns = ap.parse_args(argv)
    log_dir = _resolve_log_dir(ns.log_dir)
    cmd = Cmd(ns.cmd, ns, log_dir)
    try:
        rc = ns.func(ns, cmd)
        return int(rc)
    except SystemExit:
        raise
    except Exception:
        cmd.lines.append(traceback.format_exc())
        return cmd.finish(1, {"error": traceback.format_exc().splitlines()[-1]})


if __name__ == "__main__":
    raise SystemExit(main())
