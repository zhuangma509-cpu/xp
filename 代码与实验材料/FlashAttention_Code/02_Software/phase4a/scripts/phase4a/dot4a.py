#!/usr/bin/env python3
"""Phase 4A standalone 32-term narrow dot-product unit verification runner."""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common4a as C
import xsim4a
sys.path.insert(0, str(C.MODEL_DIR))
import model4a as M

DDIR = C.RUNS / "dot"
RTL_FILE = C.RTL / "dot32_4a.v"
TB_FULL = C.VERIF / "tb_dot32_4a.sv"
TB_CTRL = C.VERIF / "tb_dot32_control.sv"

VERSIONS = [
    {"name": "REF", "W": 16, "SUM_F": 16, "SHIFT": 0, "frac": None,
     "model_config": "REF", "wrapper": "tb_dot32_xsim_ref"},
    {"name": "QKV4", "W": 12, "SUM_F": 8, "SHIFT": 8, "frac": 4,
     "model_config": "QKV4", "wrapper": "tb_dot32_xsim_qkv4"},
    {"name": "QKV2", "W": 10, "SUM_F": 4, "SHIFT": 12, "frac": 2,
     "model_config": "QKV2", "wrapper": "tb_dot32_xsim_qkv2"},
    {"name": "QKV0", "W": 8, "SUM_F": 0, "SHIFT": 16, "frac": 0,
     "model_config": "QKV0", "wrapper": "tb_dot32_xsim_qkv0"},
]
XSIM_CASES = ["sample", "max", "edge_k_lsb"]


def write_mem(path: Path, vals, bits: int):
    w = (bits + 3) // 4
    path.write_text("".join(f"{int(v):0{w}x}\n" for v in vals), encoding="ascii")


def prep_version(v, cs, a, cfgs_by_name, roms):
    vdir = DDIR / v["name"]
    build = vdir / "build"
    build.mkdir(parents=True, exist_ok=True)
    nc = len(cs)
    qn = np.zeros((nc, 16, 32), dtype=np.int64)
    kn = np.zeros((nc, 16, 32), dtype=np.int64)
    sraw = np.zeros((nc, 16, 16), dtype=np.int64)
    all_model_eq = True
    for j in range(nc):
        q, k, vv = a[j]
        q64, k64, v64 = q.astype(np.int64), k.astype(np.int64), vv.astype(np.int64)
        if v["frac"] is None:
            qn[j] = q64
            kn[j] = k64
        else:
            qn[j] = M.quantize_np(q64, 8, 8, v["frac"], "rne")[0]
            kn[j] = M.quantize_np(k64, 8, 8, v["frac"], "rne")[0]
        exp = (qn[j] @ kn[j].T) << v["SHIFT"]
        if int(exp.max()) >= (1 << 37):
            raise RuntimeError(f"S overflow 37 bits {v['name']} case {j}")
        sraw[j] = exp
        cfg = cfgs_by_name[v["model_config"]]
        det = M.attention4a(q64, k64, v64, cfg, "lut", roms, detail=True)
        if not np.array_equal(exp, det["S_before"]):
            all_model_eq = False
            raise RuntimeError(f"model S_before mismatch {v['name']} case {j}")
        if v["frac"] is not None:
            back = qn[j].astype(np.int64) << (8 - v["frac"])
            if not (np.array_equal(back, det["Q_used"]) and
                    np.array_equal(kn[j].astype(np.int64) << (8 - v["frac"]), det["K_used"])):
                raise RuntimeError(f"model input backfill mismatch {v['name']} case {j}")
    write_mem(build / "q_narrow.mem", qn.reshape(-1), v["W"])
    write_mem(build / "k_narrow.mem", kn.reshape(-1), v["W"])
    write_mem(build / "exp_s_raw.mem", sraw.reshape(-1), 37)
    # XSim subset
    xcase = vdir / "xsim_case"
    xbuild = xcase / "build"
    if xcase.exists():
        shutil.rmtree(xcase)
    xbuild.mkdir(parents=True)
    name_to_j = {c["case"]: j for j, c in enumerate(cs)}
    jsel = [name_to_j[n] for n in XSIM_CASES]
    write_mem(xbuild / "q_narrow.mem", qn[jsel].reshape(-1), v["W"])
    write_mem(xbuild / "k_narrow.mem", kn[jsel].reshape(-1), v["W"])
    write_mem(xbuild / "exp_s_raw.mem", sraw[jsel].reshape(-1), 37)
    meta = {
        "version": v, "cases": nc, "dots_full": nc * 256, "beats_full": nc * 256 * 32,
        "qkv_narrow_bits": v["W"], "acc_width": 2 * v["W"] + 5,
        "mult_pipeline_stages": 1, "accumulator_stage": 1,
        "II": 1, "first_latency_edges": 33, "first_latency_periods": 32,
        "last_beat_to_out_valid_cycles": 1,
        "expected_formula": "S_raw = (sum_{h=0..31} q_narrow[row,h] * k_narrow[key,h]) << SHIFT",
        "model_crosscheck_all_cases": all_model_eq,
        "model_config": v["model_config"],
        "xsim_cases": XSIM_CASES,
        "build_sha256": {fn: C.sha256_file(build / fn) for fn in
                         ("q_narrow.mem", "k_narrow.mem", "exp_s_raw.mem")},
        "xsim_build_sha256": {fn: C.sha256_file(xbuild / fn) for fn in
                              ("q_narrow.mem", "k_narrow.mem", "exp_s_raw.mem")},
        "input_sha256": C.sha256_file(C.QA / "qkv.npy"),
    }
    C.write_json(vdir / "meta.json", meta)
    return meta


def run_full_iverilog(v, vdir):
    w, sf, sh = v["W"], v["SUM_F"], v["SHIFT"]
    work = C.short_work(f"dot_{v['name']}")
    vvp = C.wsl_abs(work / "dot_full.vvp")
    cmd = (f"iverilog -g2012 -s tb_dot32_core -P tb_dot32_core.W={w} "
           f"-P tb_dot32_core.SUM_F={sf} -P tb_dot32_core.SHIFT={sh} "
           f"-P tb_dot32_core.NCASES=152 -o \"{vvp}\" "
           f"\"{C.wsl_abs(RTL_FILE)}\" \"{C.wsl_abs(TB_FULL)}\"")
    comp = C.run_wsl(cmd, cwd=C.ROOT, timeout=180, log_path=vdir / "iverilog_full_compile.log")
    sim = None
    if comp["rc"] == 0:
        sim = C.run_wsl(f'vvp "{vvp}"', cwd=vdir, timeout=1200,
                        log_path=vdir / "iverilog_full_sim.log")
    text = (sim["stdout"] if sim else "") + (sim["stderr"] if sim else "")
    m = re.search(r"PASS: dot32_4a W=(\d+) SUM_F=(\d+) SHIFT=(\d+) dots=(\d+) beats=(\d+) "
                  r"assertions=(\d+) errors=0", text)
    fail = re.search(r"FAIL: dot32_4a .*errors=(\d+)", text)
    res = {"sim": "icarus", "scope": "full", "compile_rc": comp["rc"],
           "sim_rc": sim["rc"] if sim else None, "pass": bool(m),
           "dots": int(m.group(4)) if m else None,
           "beats": int(m.group(5)) if m else None,
           "assertions": int(m.group(6)) if m else None,
           "errors": 0 if m else (int(fail.group(1)) if fail else None),
           "compile_s": comp["duration_s"], "sim_s": sim["duration_s"] if sim else None,
           "log": C.rel(vdir / "iverilog_full_sim.log")}
    return res


def run_control_iverilog(v, vdir):
    w, sf, sh = v["W"], v["SUM_F"], v["SHIFT"]
    work = C.short_work(f"dotc_{v['name']}")
    vvp = C.wsl_abs(work / "dot_ctrl.vvp")
    cmd = (f"iverilog -g2012 -s tb_dot32_control -P tb_dot32_control.W={w} "
           f"-P tb_dot32_control.SUM_F={sf} -P tb_dot32_control.SHIFT={sh} "
           f"-o \"{vvp}\" \"{C.wsl_abs(RTL_FILE)}\" \"{C.wsl_abs(TB_CTRL)}\"")
    comp = C.run_wsl(cmd, cwd=C.ROOT, timeout=180,
                     log_path=vdir / "iverilog_control_compile.log")
    sim = None
    if comp["rc"] == 0:
        sim = C.run_wsl(f'vvp "{vvp}"', cwd=vdir, timeout=300,
                        log_path=vdir / "iverilog_control_sim.log")
    text = (sim["stdout"] if sim else "") + (sim["stderr"] if sim else "")
    m = re.search(r"PASS: dot32_control W=(\d+) SUM_F=(\d+) SHIFT=(\d+) txns=(\d+) "
                  r"bubbles=(\d+) assertions=(\d+) errors=0 first_latency_edges=(\d+) "
                  r"first_latency_periods=(\d+) last_beat_to_out_valid=(\d+)", text)
    fail = re.search(r"FAIL: dot32_control .*errors=(\d+)", text)
    res = {"sim": "icarus", "scope": "directed_control", "compile_rc": comp["rc"],
           "sim_rc": sim["rc"] if sim else None, "pass": bool(m),
           "transactions": int(m.group(4)) if m else None,
           "bubbles": int(m.group(5)) if m else None,
           "assertions": int(m.group(6)) if m else None,
           "first_latency_edges": int(m.group(7)) if m else None,
           "first_latency_periods": int(m.group(8)) if m else None,
           "last_beat_to_out_valid": int(m.group(9)) if m else None,
           "errors": 0 if m else (int(fail.group(1)) if fail else None),
           "compile_s": comp["duration_s"], "sim_s": sim["duration_s"] if sim else None,
           "log": C.rel(vdir / "iverilog_control_sim.log")}
    return res


def run_xsim(v, vdir):
    xcase = vdir / "xsim_case"
    res = xsim4a.run_case(xcase, [RTL_FILE, TB_FULL], v["wrapper"], timeout=600,
                          short_root=C.SHORT_ROOT)
    text = res["sim_text"]
    m = re.search(r"PASS: dot32_4a W=(\d+) SUM_F=(\d+) SHIFT=(\d+) dots=(\d+) beats=(\d+) "
                  r"assertions=(\d+) errors=0", text)
    fail = re.search(r"FAIL: dot32_4a .*errors=(\d+)", text)
    out = {"sim": "xsim", "scope": "subset_sample_max_edge_k_lsb", "top": v["wrapper"],
           "compile": res["compile"], "sim_rc": res["sim"]["rc"], "pass": bool(m),
           "dots": int(m.group(4)) if m else None, "beats": int(m.group(5)) if m else None,
           "assertions": int(m.group(6)) if m else None,
           "errors": 0 if m else (int(fail.group(1)) if fail else None),
           "log": C.rel(xcase / "xsim" / "xsim.log")}
    dup = xcase / "xsim" / "build"
    if dup.is_dir():
        shutil.rmtree(dup, ignore_errors=True)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default=None)
    ap.add_argument("--skip-xsim", action="store_true")
    args = ap.parse_args()
    t0 = time.time()
    DDIR.mkdir(parents=True, exist_ok=True)
    cs, a = M.load_cases()
    rows_cfg, cfgs = M.load_configs()
    cfgs_by_name = {c["config"]: c for c in cfgs}
    roms = M.load_roms()
    versions = [v for v in VERSIONS if not args.only or v["name"] == args.only]
    results = []
    for v in versions:
        t1 = time.time()
        vdir = DDIR / v["name"]
        meta = prep_version(v, cs, a, cfgs_by_name, roms)
        full = run_full_iverilog(v, vdir)
        ctrl = run_control_iverilog(v, vdir)
        xs = None
        if not args.skip_xsim:
            xs = run_xsim(v, vdir)
        row = {"name": v["name"], "params": v, "meta": meta, "iverilog_full": full,
               "iverilog_control": ctrl, "xsim": xs,
               "elapsed_s": round(time.time() - t1, 3)}
        results.append(row)
        C.write_json(vdir / "result.json", row)
        print(f"{v['name']}: full={'PASS' if full['pass'] else 'FAIL'} dots={full['dots']} "
              f"assert={full['assertions']} ctrl={'PASS' if ctrl['pass'] else 'FAIL'} "
              f"xsim={(('PASS' if xs['pass'] else 'FAIL') if xs else '-')} t={row['elapsed_s']}s",
              flush=True)
        if not (full["pass"] and ctrl["pass"] and (xs is None or xs["pass"])):
            break
    if args.only:
        only_ok = (len(results) == 1 and
                   results[0]["iverilog_full"]["pass"] and results[0]["iverilog_control"]["pass"] and
                   (results[0]["xsim"] is None or results[0]["xsim"]["pass"]))
        debug = {
            "only": args.only, "pass": bool(only_ok),
            "total_dots": sum(r["iverilog_full"]["dots"] or 0 for r in results),
            "elapsed_s": round(time.time() - t0, 3),
            "per_version": [{k: r[k] for k in ("name", "params")} |
                            {"iverilog_full": r["iverilog_full"], "iverilog_control": r["iverilog_control"],
                             "xsim": r["xsim"]} for r in results],
        }
        C.write_json(DDIR / f"debug_{args.only}.json", debug)
        print(json.dumps({"only": args.only, "pass": debug["pass"],
                          "total_dots": debug["total_dots"], "elapsed_s": debug["elapsed_s"]}, indent=2))
        return 0 if only_ok else 1
    all_ok = (len(results) == len(VERSIONS) and
              all(r["iverilog_full"]["pass"] and r["iverilog_control"]["pass"] and
                  (r["xsim"] is None or r["xsim"]["pass"]) for r in results))
    total_dots = sum(r["iverilog_full"]["dots"] or 0 for r in results)
    summary = {
        "versions": len(results), "versions_expected": 4,
        "all_pass": bool(all_ok and total_dots == 155648),
        "iberilog_full_total_dots": sum(r["iverilog_full"]["dots"] or 0 for r in results),
        "total_dots_required": 155648,
        "per_version": [{k: r[k] for k in ("name", "params")} |
                        {"iverilog_full": r["iverilog_full"], "iverilog_control": r["iverilog_control"],
                         "xsim": r["xsim"]} for r in results],
        "rtl_sha256": C.sha256_file(RTL_FILE),
        "tb_full_sha256": C.sha256_file(TB_FULL),
        "tb_control_sha256": C.sha256_file(TB_CTRL),
        "elapsed_s": round(time.time() - t0, 3),
        "note": "Standalone micro-unit only; not co-instantiated with full V4-RH core. "
                "Four versions use identical control/register boundaries; Icarus full 152-case "
                "matrix per version; XSim subset sample/max/edge_k_lsb; directed control covers "
                "back-to-back II=1, bubbles, reset before last term, last-term inclusion and latency.",
    }
    C.write_json(DDIR / "dot_summary.json", summary)
    print(json.dumps({"all_pass": summary["all_pass"],
                      "total_dots": summary["iberilog_full_total_dots"],
                      "elapsed_s": summary["elapsed_s"]}, indent=2))
    return 0 if summary["all_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
