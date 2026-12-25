#!/usr/bin/env python3
"""Phase 4A RTL evidence orchestration.

Sections in reports/rtl4a.csv:
  quantizer_unit  - 27 unit formats (Icarus full, 4 XSim, mutation negative)
  dot_unit        - 4 narrow dot versions (Icarus full 152 cases each, XSim 3 cases)
  joint_normal    - 100 rows from qa4a/integration.csv (84 Icarus + 16 XSim)
  joint_stress    - 2 Icarus stress rows using the original Phase-3 monitor
Joint rows run two genuine simulations:
  stage1: three real quantizer4a_reg instances consume the raw Q/K/V words and
          emit RTL backfilled memory images plus saturation counts;
  core:   the unmodified V4-RH core (official TB or stress monitor) consumes
          only the stage1 RTL backfill memory images.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
import sys
import time
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common4a as C
import xsim4a
sys.path.insert(0, str(C.MODEL_DIR))
import model4a as M

MANIFEST = C.ROOT / "manifests" / "V4-RH.json"
JOINT = C.RUNS / "joint"
COMPILE = JOINT / "_compile"
THIN_TOP = "verification/phase35/thin_tops/flash_attention_top_e1p1c1.sv"
STAGE1_RTL = "rtl/phase4a/quantizer4a.v"
STAGE1_TB = "verification/phase4a/tb_stage1_quantizer.sv"
STRESS_TB = "verification/phase35/tb_p35_full.sv"
STRESS_WRAP = "verification/phase35/p35_cfg_wrappers.sv"

TRACE_HEADER = [
    "section", "sim", "case", "config", "exp", "profile", "status", "words",
    "assertions", "errors", "cycles", "expected_summary", "actual_summary",
    "expected_digest", "actual_digest", "read_q", "read_k", "read_v", "writes",
    "unique_words", "mismatches", "protocol_errors", "errors_dut",
    "preprocess_s", "core_compile_s", "core_sim_s", "log_path", "notes",
]

# Quantum parameters: per lane (int_bits, frac_bits) or None for pass-through.
STAGE1_CFG = {
    "REF":    {"Q": None,      "K": None,      "V": None,      "tag": "tb_stage1_ref",   "id": 0},
    "QKV4":   {"Q": (8, 4),    "K": (8, 4),    "V": (8, 4),    "tag": "tb_stage1_qkv4",  "id": 1},
    "QKV0":   {"Q": (8, 0),    "K": (8, 0),    "V": (8, 0),    "tag": "tb_stage1_qkv0",  "id": 2},
    "K6":     {"Q": None,      "K": (8, 6),    "V": None,      "tag": "tb_stage1_k6",    "id": 3},
    "RANGE2": {"Q": (2, 6),    "K": (2, 6),    "V": (2, 6),    "tag": "tb_stage1_range2","id": 4},
    "MIX660": {"Q": (8, 6),    "K": (8, 6),    "V": (8, 0),    "tag": "tb_stage1_mix660","id": 5},
    "MIX228": {"Q": (8, 2),    "K": (8, 2),    "V": None,      "tag": "tb_stage1_mix228","id": 6},
}
EXP_MODES = ("lut", "base2")


def load_rows() -> list[dict]:
    return C.read_csv(C.QA / "integration.csv")


def verify_frozen_sources() -> dict:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    checked = {}
    bad = []
    for relp, want in manifest["source_sha256"].items():
        fp = C.ROOT / relp
        got = C.sha256_file(fp) if fp.is_file() else ""
        checked[relp] = got
        if got != want:
            bad.append(relp)
    # qa4a/v4rh.sha256 also pins the official TB, SRAM, golden, ROMs and manifest
    for ln in (C.QA / "v4rh.sha256").read_text(encoding="utf-8").splitlines():
        if not ln.strip():
            continue
        h, relp = ln.split(None, 1)
        relp = relp.strip()
        fp = C.ROOT / relp
        got = C.sha256_file(fp) if fp.is_file() else ""
        checked[relp] = got
        if got != h:
            bad.append(relp)
    if bad:
        raise RuntimeError("frozen V4-RH source hash mismatch: " + ", ".join(sorted(set(bad))))
    return manifest


def save_sim_log(path: Path, header: str, result: dict) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    body = (
        "# " + header + "\n"
        + "# cmd: " + str(result.get("cmd", "")) + "\n"
        + f"# rc={result.get('rc')} duration_s={result.get('duration_s')} "
          f"timed_out={result.get('timed_out')}\n"
        + "--- stdout ---\n" + str(result.get("stdout", "")) + "\n"
        + "--- stderr ---\n" + str(result.get("stderr", "")) + "\n"
    )
    path.write_text(body, encoding="utf-8", newline="\n")


def compile_icarus(name: str, top: str, sources: list[str], defines: list[str] | None = None) -> dict:
    COMPILE.mkdir(parents=True, exist_ok=True)
    vvp = COMPILE / f"{name}.vvp"
    meta_p = COMPILE / f"{name}.compile.json"
    log_p = COMPILE / f"{name}.compile.log"
    src_hashes = {s: C.sha256_file(C.ROOT / s) for s in sources}
    if vvp.is_file() and meta_p.is_file():
        meta = json.loads(meta_p.read_text(encoding="utf-8"))
        if (meta.get("rc") == 0 and meta.get("top") == top and meta.get("defines") == (defines or [])
                and meta.get("source_hashes") == src_hashes and C.sha256_file(vvp) == meta.get("vvp_sha256")):
            return meta
    if vvp.exists():
        vvp.unlink()
    defs = " ".join(f"-D{d}" for d in (defines or []))
    srcs = " ".join(f'"{s}"' for s in sources)
    cmd = f'iverilog -g2012 {defs} -s {top} -o "{C.wsl_abs(vvp)}" {srcs}'
    r = C.run_wsl(cmd, cwd=C.ROOT, timeout=300)
    meta = {
        "name": name, "top": top, "sources": sources, "defines": defines or [],
        "source_hashes": src_hashes, "cmd": cmd, "rc": r["rc"],
        "duration_s": r["duration_s"], "timed_out": r["timed_out"],
        "vvp": C.rel(vvp), "vvp_sha256": C.sha256_file(vvp) if vvp.is_file() else "",
        "stdout": r["stdout"], "stderr": r["stderr"], "started": r["started"],
    }
    C.write_json(meta_p, meta)
    log_p.write_text(
        f"# compile {name} top={top} defines={defines or []}\n# cmd: {cmd}\n# rc={r['rc']} "
        f"duration_s={r['duration_s']} timed_out={r['timed_out']}\n--- stdout ---\n{r['stdout']}\n"
        f"--- stderr ---\n{r['stderr']}\n", encoding="utf-8")
    if r["rc"] != 0 or not vvp.is_file():
        raise RuntimeError(f"iverilog compile failed {name}: {r['stderr'][-1000:]}")
    return meta


def stage1_expected(raw: np.ndarray, target) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    if target is None:
        z = np.zeros(raw.shape, dtype=np.int64)
        return raw.astype(np.int64).copy(), raw.astype(np.int64).copy(), z
    ib, fb = target
    narrow, bf, sat = M.quantize_np(raw, 8, ib, fb, "rne")
    return narrow.astype(np.int64), bf.astype(np.int64), sat.astype(np.int64)


def mem16(words) -> str:
    return "".join(f"{int(w) & 0xffff:04x}\n" for w in words)


def run_stage1(row_dir: Path, cfg_name: str, case: str, a, cs_map) -> dict:
    s1 = row_dir / "stage1"
    build = s1 / "build"
    if s1.exists():
        shutil.rmtree(s1)
    build.mkdir(parents=True)
    j = cs_map[case]
    raw = {"Q": a[j, 0].ravel(), "K": a[j, 1].ravel(), "V": a[j, 2].ravel()}
    cfg = STAGE1_CFG[cfg_name]
    for lane in ("Q", "K", "V"):
        l = lane.lower()
        (build / f"{l}_raw.mem").write_text(mem16(raw[lane]), encoding="ascii")
        narrow, bf, sat = stage1_expected(raw[lane], cfg[lane])
        (build / f"exp_{l}_narrow.mem").write_text(mem16(narrow), encoding="ascii")
        (build / f"exp_{l}_bf.mem").write_text(mem16(bf), encoding="ascii")
        (build / f"exp_{l}_sat.mem").write_text(mem16(sat), encoding="ascii")

    comp = compile_icarus(f"stage1_{cfg_name}", cfg["tag"], [STAGE1_RTL, STAGE1_TB], [])
    (s1 / "compile.log").write_text((COMPILE / f"stage1_{cfg_name}.compile.log").read_text(encoding="utf-8"),
                                    encoding="utf-8")
    t0 = time.time()
    sim = C.run_wsl(f'vvp "{C.wsl_abs(C.ROOT / comp["vvp"])}"', cwd=s1, timeout=600)
    wall = round(time.time() - t0, 3)
    save_sim_log(s1 / "sim.log",
                 f"stage1 real quantizer simulation cfg={cfg_name} case={case} build={C.rel(build)}", sim)
    m = re.search(r"^PASS: stage1 id=(\d+) words=(\d+) assertions=(\d+) errors=0 q_sat=(\d+) k_sat=(\d+) v_sat=(\d+)\s*$",
                  sim["stdout"], re.M)
    if sim["rc"] != 0 or m is None:
        raise RuntimeError(f"stage1 FAIL cfg={cfg_name} case={case} rc={sim['rc']} out={sim['stdout'][-800:]}")
    sid, words, asserts, q_sat, k_sat, v_sat = (int(x) for x in m.groups())
    if sid != cfg["id"] or words != 512:
        raise RuntimeError(f"stage1 header mismatch id={sid} words={words}")
    out = {"cfg": cfg_name, "case": case, "words": 512, "assertions": asserts,
           "sim_s": wall, "compile_s": comp["duration_s"], "compile_cmd": comp["cmd"],
           "sat_counts": {"q": q_sat, "k": k_sat, "v": v_sat},
           "raw_mem": {}, "rtl_bf_mem": {}, "expected_bf_mem": {},
           "hashes": {}, "raw": {}, "rtl_bf": {}}
    for lane in ("Q", "K", "V"):
        l = lane.lower()
        for tag, fn in (("raw_mem", f"{l}_raw.mem"), ("rtl_bf_mem", f"{l}_quant.mem"),
                        ("expected_bf_mem", f"exp_{l}_bf.mem")):
            fp = build / fn
            if not fp.is_file():
                raise RuntimeError(f"stage1 missing {fp}")
            out[tag][lane] = C.rel(fp)
            out["hashes"][f"{tag}_{lane}"] = C.sha256_file(fp)
        got_words = C.words_from_mem(build / f"{l}_quant.mem")
        exp_words = C.words_from_mem(build / f"exp_{l}_bf.mem")
        raw_words = C.words_from_mem(build / f"{l}_raw.mem")
        if got_words != raw_words:
            out["hashes"][f"{l}_raw_words_digest"] = C.words_digest(build / f"{l}_raw.mem")
        if got_words != exp_words:
            raise RuntimeError(f"stage1 RTL backfill != software expected cfg={cfg_name} {lane}")
        exp_sat = sum(C.words_from_mem(build / f"exp_{l}_sat.mem"))
        if out["sat_counts"][l] != exp_sat:
            raise RuntimeError(f"stage1 RTL sat count != expected cfg={cfg_name} {lane}")
        out["raw"][lane] = [int(x) for x in raw_words]
        out["rtl_bf"][lane] = [int(x) for x in got_words]
        out["hashes"][f"rtl_bf_words_digest_{lane}"] = C.words_digest(got_words)
        out["hashes"][f"expected_bf_words_digest_{lane}"] = C.words_digest(exp_words)
    C.write_json(s1 / "stage1_result.json", out)
    return out


def core_sources(manifest: dict, sim: str, exp: int, profile: str) -> tuple[list[str], str, list[str]]:
    rtl = list(manifest["rtl_sources"])
    if profile == "normal":
        if exp == 1:
            rtl = [s for s in rtl if s != manifest["formal_top"]]
            rtl.append(THIN_TOP)
        src = rtl + [manifest["official_sram"], manifest["official_tb"]]
        return src, "tb_flash_attention", []
    if profile == "stress":
        src = rtl + [manifest["official_sram"], STRESS_TB, STRESS_WRAP]
        return src, f"tb_p3_stress_e{exp}p1c1", list(manifest.get("tb_defines", []))
    raise ValueError(profile)


def run_core(row_dir: Path, manifest: dict, sim: str, exp: int, profile: str,
             stage1: dict, expected_path: Path) -> dict:
    core = row_dir / "core"
    build = core / "build"
    if core.exists():
        shutil.rmtree(core)
    build.mkdir(parents=True)
    # Core inputs are copied only from stage1 RTL backfill memory images.
    for lane in ("Q", "K", "V"):
        src = C.ROOT / stage1["rtl_bf_mem"][lane]
        dst = build / f"{lane.lower()}.mem"
        shutil.copy2(src, dst)
        if C.sha256_file(dst) != stage1["hashes"][f"rtl_bf_mem_{lane}"]:
            raise RuntimeError(f"core input copy hash mismatch {lane}")
    shutil.copy2(expected_path, build / "expected.mem")
    src_list, top, defines = core_sources(manifest, sim, exp, profile)
    for s in src_list:
        if not (C.ROOT / s).is_file():
            raise FileNotFoundError(s)
    cycle_expected = 1059 if (sim == "icarus" and profile == "normal") else None
    out = {"sim": sim, "exp": exp, "profile": profile, "top": top, "sources": src_list,
           "defines": defines, "input_hashes": {}, "log": ""}
    t0 = time.time()
    if sim == "icarus":
        if profile == "normal":
            cname = f"official_icarus_e{exp}"
            comp = compile_icarus(cname, top, src_list, [])
            (core / "compile.log").write_text(
                (COMPILE / f"{cname}.compile.log").read_text(encoding="utf-8"), encoding="utf-8")
            sim_r = C.run_wsl(f'vvp "{C.wsl_abs(C.ROOT / comp["vvp"])}"', cwd=core, timeout=900)
            save_sim_log(core / "sim.log", f"official unmodified TB Icarus e{exp} {C.rel(core)}", sim_r)
            ocyc = C.parse_official_pass(sim_r["stdout"])
            if sim_r["rc"] != 0 or ocyc is None:
                raise RuntimeError(f"official Icarus FAIL e{exp} rc={sim_r['rc']} out={sim_r['stdout'][-800:]}")
            out["cycles"] = ocyc
            out["compile_s"] = comp["duration_s"]
            out["sim_s"] = sim_r["duration_s"]
            out["output_mem"] = C.rel(build / "rtl_output.mem")
            out["log"] = C.rel(core / "sim.log")
            out["stdout"] = sim_r["stdout"]
            out["assertions"] = ""
            out["errors_dut"] = ""
            out["protocol_errors"] = ""
            out["mismatches"] = 0
            out["stress_summary"] = {}
        else:
            cname = f"stress_icarus_e{exp}"
            comp = compile_icarus(cname, top, src_list, defines)
            (core / "compile.log").write_text(
                (COMPILE / f"{cname}.compile.log").read_text(encoding="utf-8"), encoding="utf-8")
            sim_r = C.run_wsl(f'vvp "{C.wsl_abs(C.ROOT / comp["vvp"])}" +STRESS=1', cwd=core, timeout=900)
            save_sim_log(core / "sim.log", f"stress monitor Icarus e{exp} p1c1 {C.rel(core)}", sim_r)
            mon = C.parse_monitor_pass(sim_r["stdout"])
            summary = C.parse_summary(build / "summary.txt")
            if sim_r["rc"] != 0 or mon is None:
                raise RuntimeError(f"stress monitor FAIL e{exp} rc={sim_r['rc']} out={sim_r['stdout'][-800:]}")
            if summary.get("status") != "PASS":
                raise RuntimeError(f"stress summary status {summary.get('status')}")
            expct, p, c, stress, mcyc = mon
            if (expct, p, c, stress) != (exp, 1, 1, 1):
                raise RuntimeError(f"stress monitor params mismatch {mon}")
            cyc = int(summary["cycles"])
            if cyc != mcyc:
                raise RuntimeError(f"stress cycles mismatch summary={cyc} monitor={mcyc}")
            for k in ("read_q", "read_k", "read_v", "writes", "unique_words"):
                want = {"read_q": 64, "read_k": 128, "read_v": 128, "writes": 64, "unique_words": 512}[k]
                if int(summary.get(k, -999)) != want:
                    raise RuntimeError(f"stress counter {k}={summary.get(k)} want={want}")
            for k in ("mismatches", "protocol_errors", "errors_dut", "errors_total",
                      "dup", "bad_addr", "bad_region", "post_done_wr"):
                if int(summary.get(k, -999)) != 0:
                    raise RuntimeError(f"stress error counter {k}={summary.get(k)}")
            if not (0 < cyc < 100000):
                raise RuntimeError(f"stress cycles out of range {cyc}")
            out["cycles"] = cyc
            out["compile_s"] = comp["duration_s"]
            out["sim_s"] = sim_r["duration_s"]
            out["output_mem"] = C.rel(build / "rtl_output.mem")
            out["log"] = C.rel(core / "sim.log")
            out["summary_log"] = C.rel(build / "summary.txt")
            out["stdout"] = sim_r["stdout"]
            out["assertions"] = ""
            out["errors_dut"] = int(summary["errors_dut"])
            out["protocol_errors"] = int(summary["protocol_errors"])
            out["mismatches"] = int(summary["mismatches"])
            out["stress_summary"] = summary
            out["monitor_pass"] = list(mon)
    else:
        # XSim: helper starts a fresh short work directory and copies build/ inputs.
        sources = [C.ROOT / s for s in src_list]
        res = xsim4a.run_case(core, sources, top, defines, timeout=1800)
        (core / "xsim_result.json").write_text(json.dumps({
            "compile": res["compile"], "sim_rc": res["sim"]["rc"],
            "sim_duration_s": res["sim"]["duration_s"], "ok": res["ok"],
        }, indent=2) + "\n", encoding="utf-8")
        if not res["ok"]:
            (core / "run.log").write_text(
                f"# XSim FAIL top={top}\n# sim rc={res['sim']['rc']} rc={res['sim'].get('rc')}\n"
                f"--- stdout ---\n{res['sim']['stdout']}\n--- stderr ---\n{res['sim']['stderr']}\n",
                encoding="utf-8")
            raise RuntimeError(f"XSim FAIL e{exp}: compile={res['compile']} sim_rc={res['sim']['rc']}")
        ocyc = C.parse_official_pass(res["sim_text"])
        if ocyc is None:
            raise RuntimeError(f"XSim PASS missing e{exp}: {res['sim_text'][-800:]}")
        out["cycles"] = ocyc
        out["compile_s"] = res["compile"]["duration_s"]
        out["sim_s"] = res["sim"]["duration_s"]
        out["output_mem"] = C.rel(core / "xsim" / "build" / "rtl_output.mem")
        out["log"] = C.rel(core / "xsim" / "xsim.log")
        out["run_log"] = C.rel(core / "run.log")
        out["stdout"] = res["sim_text"]
        out["assertions"] = ""
        out["errors_dut"] = ""
        out["protocol_errors"] = ""
        out["mismatches"] = 0
        out["stress_summary"] = {}
        (core / "run.log").write_text(
            f"# XSim official unmodified tb_flash_attention top={top} defines={defines}\n"
            f"# compile_s={res['compile']['duration_s']} sim_s={res['sim']['duration_s']} "
            f"sim_rc={res['sim']['rc']}\n--- stdout ---\n{res['sim_text']}\n--- stderr ---\n"
            f"{res['sim']['stderr']}\n", encoding="utf-8")
    out["wall_s"] = round(time.time() - t0, 3)
    return out


def row_id(r: dict) -> str:
    return f"joint_{r['sim']}_{r['profile']}_{r['config']}_{r['case']}_e{r['exp']}"


def run_one_row(row: dict, manifest: dict, cs_map: dict, a: np.ndarray, roms: dict) -> dict:
    sim, case, cfg_name = row["sim"], row["case"], row["config"]
    exp, profile = int(row["exp"]), row["profile"]
    row_dir = JOINT / sim / profile / f"e{exp}" / cfg_name / case
    if row_dir.exists():
        shutil.rmtree(row_dir)
    row_dir.mkdir(parents=True)
    mode = EXP_MODES[exp]
    entry = {"row": row, "row_dir": C.rel(row_dir), "status": "FAIL"}
    try:
        st1 = run_stage1(row_dir, cfg_name, case, a, cs_map)
        cfg = M.parse_config({
            "config": cfg_name,
            "site": {"REF": "REF", "QKV4": "QKV", "QKV0": "QKV", "K6": "K",
                     "RANGE2": "QKV", "MIX660": "MIX", "MIX228": "MIX"}[cfg_name],
            "int_bits": {"REF": 8, "QKV4": 8, "QKV0": 8, "K6": 8,
                         "RANGE2": 2, "MIX660": 8, "MIX228": 8}[cfg_name],
            "frac_bits": {"REF": 8, "QKV4": 4, "QKV0": 0, "K6": 6,
                          "RANGE2": 6, "MIX660": "660", "MIX228": "228"}[cfg_name],
            "rounding": "rne",
        })
        q = np.asarray(st1["rtl_bf"]["Q"], dtype=np.int64).reshape(16, 32)
        k = np.asarray(st1["rtl_bf"]["K"], dtype=np.int64).reshape(16, 32)
        v = np.asarray(st1["rtl_bf"]["V"], dtype=np.int64).reshape(16, 32)
        exp_res = M.attention4a(q, k, v, cfg, mode, roms)
        exp_out = exp_res["output"].astype(np.uint16)
        # Cross-check software expectation from raw model semantics.
        rq = np.asarray(st1["raw"]["Q"], dtype=np.int64).reshape(16, 32)
        rk = np.asarray(st1["raw"]["K"], dtype=np.int64).reshape(16, 32)
        rv = np.asarray(st1["raw"]["V"], dtype=np.int64).reshape(16, 32)
        raw_res = M.attention4a(rq, rk, rv, cfg, mode, roms)
        if not np.array_equal(exp_out, raw_res["output"].astype(np.uint16)):
            raise RuntimeError("software expected mismatch raw vs RTL-backfill model")
        exp_tmp = row_dir / "expected.mem"
        exp_tmp.write_text(mem16(exp_out.ravel()), encoding="ascii")
        exp_digest = C.sha256_file(exp_tmp)
        exp_words_digest = C.words_digest(exp_out.ravel())
        core = run_core(row_dir, manifest, sim, exp, profile, st1, exp_tmp)
        out_path = C.ROOT / core["output_mem"]
        if not out_path.is_file():
            raise RuntimeError(f"DUT output missing {out_path}")
        act_words = C.words_from_mem(out_path)
        want_words = C.words_from_mem(exp_tmp)
        if act_words != want_words:
            raise RuntimeError("DUT output != software expected")
        act_words_digest = C.words_digest(out_path)
        if act_words_digest != exp_words_digest:
            raise RuntimeError("DUT output digest mismatch")
        if core["cycles"] == 0 or (case == "sample" and cfg_name == "REF" and profile == "normal"
                                   and core["cycles"] != 1059):
            raise RuntimeError(f"unexpected cycles {core['cycles']} for {row}")
        # expected mem must not be the RTL quantizer output; check separate artifact hashes
        entry.update({
            "status": "PASS", "stage1": st1, "core": core,
            "expected_output_sha": exp_digest, "actual_output_sha": act_words_digest,
            "expected_words_digest": exp_words_digest, "actual_words_digest": act_words_digest,
            "expected_mem": C.rel(exp_tmp),
            "model_site_sat": int(raw_res["site_sat"]),
            "model_out_from_backfill_site_sat": int(exp_res["site_sat"]),
            "model_output_sat": int(raw_res["output_sat"]),
            "changed_vs_ref_placeholder": None,
            "preprocess_s": st1["sim_s"],
            "core_compile_s": core["compile_s"],
            "core_sim_s": core["sim_s"],
        })
    except Exception as exc:
        entry["error"] = str(exc)
        errlog = row_dir / "error.log"
        tb = traceback.format_exc()
        errlog.write_text(f"row={row_id(row)}\nerror={exc}\n{tb}\n", encoding="utf-8")
        entry["error_log"] = C.rel(errlog)
        entry["traceback"] = tb
    C.write_json(row_dir / "row_result.json", entry)
    return entry


def joint_csv_row(entry: dict) -> list:
    row = entry["row"]
    sim, case, cfg_name = row["sim"], row["case"], row["config"]
    exp, profile = int(row["exp"]), row["profile"]
    if entry["status"] != "PASS":
        return ["joint_" + profile, sim, case, cfg_name, exp, profile, "FAIL", "", "", 1, "",
                "", "", "", "", "", "", "", "", "", "", "", "", "", "", "",
                entry.get("error_log", ""), entry.get("error", "")[:200]]
    st1, core = entry["stage1"], entry["core"]
    exp_summary = (f"stage1_model_backfill={st1['sat_counts']} model_out_site_sat={entry['model_site_sat']} "
                   f"model_output_sat={entry['model_output_sat']} expected_words_sha={entry['expected_words_digest'][:16]}")
    act_summary = (f"stage1 PASS words=512 assertions={st1['assertions']} "
                   f"core={core['top']} PASS cycles={core['cycles']} actual_words_sha={entry['actual_words_digest'][:16]}")
    notes = ("only input quantizer + unmodified V4-RH core; P/A/U/D narrowing not integrated; "
             "16-bit SRAM physical bandwidth unchanged; preprocessing stage1 timed separately")
    if profile == "stress":
        notes += "; original Phase-3 stress monitor status=PASS readq/k/v/writes/uniqueness checked; errors=0"
    else:
        notes += "; original official TB checks all 512 words and clean completion/timeout"
    return [
        "joint_" + profile, sim, case, cfg_name, exp, profile, "PASS", 512,
        st1["assertions"], 0, core["cycles"], exp_summary, act_summary,
        entry["expected_output_sha"], entry["actual_output_sha"],
        core["stress_summary"].get("read_q", ""), core["stress_summary"].get("read_k", ""),
        core["stress_summary"].get("read_v", ""), core["stress_summary"].get("writes", ""),
        core["stress_summary"].get("unique_words", ""), core["mismatches"],
        core["protocol_errors"], core["errors_dut"],
        entry["preprocess_s"], core["compile_s"], core["sim_s"],
        core["log"], notes,
    ]


def rows_from_units() -> list[list]:
    out = []
    qsum_p = C.RUNS / "quantizer" / "quantizer_summary.json"
    if qsum_p.is_file():
        qsum = json.loads(qsum_p.read_text(encoding="utf-8"))
        qdir = C.RUNS / "quantizer"
        for sub in sorted(p for p in qdir.iterdir() if p.is_dir()):
            rp = sub / "result.json"
            if not rp.is_file():
                continue
            r = json.loads(rp.read_text(encoding="utf-8"))
            fm = r.get("format", {})
            ic = r.get("icarus", {})
            xs = r.get("xsim")
            fmt_name = r.get("name", sub.name)
            cat = fm.get("category", "")
            logp = ic.get("log", "")
            status = "PASS" if (ic.get("pass") and (xs is None or xs.get("pass"))) else "FAIL"
            exp_sum = (f"software golden n={fmt_name} category={cat} "
                       f"src={fm.get('SRC_I', '')}.{fm.get('SRC_F', '')}->dst={fm.get('DST_I', '')}.{fm.get('DST_F', '')}")
            act_sum = (f"Icarus PASS={ic.get('pass')} assertions={ic.get('assertions', '')} errors={ic.get('errors', 0)}"
                       + (f"; XSim PASS={xs.get('pass')} assertions={xs.get('assertions', '')} errors={xs.get('errors', 0)}" if xs else ""))
            out.append(["quantizer_unit", "", "", fmt_name, "", cat, status, fmt_name,
                        ic.get("assertions", ""), ic.get("errors", ""), "",
                        exp_sum, act_sum, fmt_name, "", "", "", "", "", "", "", "", "",
                        "", ic.get("compile_s", ""), ic.get("sim_s", ""), logp,
                        f"unit-only; vector count={ic.get('vectors', '')}; RTL raw sweep {cat}; "
                        f"mutation_detected={qsum.get('neg_detected') if sub.name == 'input_qkv8_4_rne' else ''}"])
    dsum_p = C.RUNS / "dot" / "dot_summary.json"
    if dsum_p.is_file():
        for v in json.loads(dsum_p.read_text(encoding="utf-8")).get("per_version", []):
            name = v["name"]
            p = v["params"]
            full = v["iverilog_full"]
            ctrl = v["iverilog_control"]
            xs = v["xsim"]
            status = "PASS" if (full.get("pass") and ctrl.get("pass") and xs.get("pass")) else "FAIL"
            exp_sum = (f"software S dot reference version={name} W={p['W']} SUM_F={p['SUM_F']} "
                       f"SHIFT={p['SHIFT']} dots_required=38912")
            act_sum = (f"Icarus full PASS={full.get('pass')} dots={full.get('dots')} beats={full.get('beats')} "
                       f"assertions={full.get('assertions')} errors={full.get('errors')}; control PASS={ctrl.get('pass')} "
                       f"transactions={ctrl.get('transactions')} bubbles={ctrl.get('bubbles')}; XSim PASS={xs.get('pass')} dots={xs.get('dots')}")
            out.append(["dot_unit", "", "152_cases_each", name, "", "micro_unit", status, full.get("dots", ""),
                        full.get("assertions", ""), full.get("errors", ""), "",
                        exp_sum, act_sum, "", "", "", "", "", "", "", "", "", "",
                        "", full.get("compile_s", ""), full.get("sim_s", ""),
                        full.get("log", ""),
                        f"standalone 32-term serial dot unit; not co-instantiated with full core; "
                        f"II=1; first_latency_periods={ctrl.get('first_latency_periods')}; "
                        f"xsim_log={xs.get('log', '')}; control_log={ctrl.get('log', '')}"])
    return out


def write_report(joint_rows_entries: list[dict]) -> dict:
    rows = rows_from_units()
    for e in joint_rows_entries:
        rows.append(joint_csv_row(e))
    # ensure 102 integration rows exactly one per key
    keys = [(e["row"]["sim"], e["row"]["case"], e["row"]["config"], e["row"]["exp"], e["row"]["profile"])
            for e in joint_rows_entries]
    if len(keys) != len(set(keys)):
        raise RuntimeError("duplicate integration keys")
    C.write_csv(C.REPORTS / "rtl4a.csv", TRACE_HEADER, rows)
    return {"rows": len(rows),
            "counts": {s: sum(1 for r in rows if r[0] == s) for s in
                       ("quantizer_unit", "dot_unit", "joint_normal", "joint_stress")}}


def check_consistency(entries: list[dict]) -> dict:
    by_key = {}
    for e in entries:
        if e["status"] != "PASS":
            continue
        r = e["row"]
        if r["profile"] == "normal":
            by_key.setdefault((r["case"], r["config"], int(r["exp"])), {})[r["sim"]] = e
    pairs = []
    bad = []
    for k, d in sorted(by_key.items()):
        if "icarus" in d and "xsim" in d:
            ok = (d["icarus"]["actual_output_sha"] == d["xsim"]["actual_output_sha"]
                  and d["icarus"]["core"]["cycles"] == d["xsim"]["core"]["cycles"])
            pairs.append({"case": k[0], "config": k[1], "exp": k[2],
                          "icarus_cycles": d["icarus"]["core"]["cycles"],
                          "xsim_cycles": d["xsim"]["core"]["cycles"],
                          "icarus_sha": d["icarus"]["actual_output_sha"],
                          "xsim_sha": d["xsim"]["actual_output_sha"], "agree": ok})
            if not ok:
                bad.append(k)
    if bad:
        raise RuntimeError(f"Icarus/XSim mismatch on shared rows: {bad}")
    return {"shared_normal_rows": len(pairs), "all_agree": True, "pairs": pairs}


def precompile_for_rows(manifest: dict, rows: list[dict]) -> None:
    for cfg_name in sorted({r["config"] for r in rows}):
        compile_icarus(f"stage1_{cfg_name}", STAGE1_CFG[cfg_name]["tag"], [STAGE1_RTL, STAGE1_TB], [])
    for exp in sorted({int(r["exp"]) for r in rows if r["sim"] == "icarus" and r["profile"] == "normal"}):
        src, top, defs = core_sources(manifest, "icarus", exp, "normal")
        compile_icarus(f"official_icarus_e{exp}", top, src, defs)
    for exp in sorted({int(r["exp"]) for r in rows if r["sim"] == "icarus" and r["profile"] == "stress"}):
        src, top, defs = core_sources(manifest, "icarus", exp, "stress")
        compile_icarus(f"stress_icarus_e{exp}", top, src, defs)


def run_joint(filter_kind: str | None = None, only: str | None = None, workers: int = 6) -> int:
    t_all = time.time()
    manifest = verify_frozen_sources()
    cs, a = M.load_cases()
    cs_map = {c["case"]: j for j, c in enumerate(cs)}
    roms = M.load_roms()
    rows = load_rows()
    # verify 102 rows and expected category counts
    if len(rows) != 102:
        raise RuntimeError(f"integration.csv rows={len(rows)} expected 102")
    if filter_kind:
        rows = [r for r in rows if r["profile"] == filter_kind or r["sim"] == filter_kind]
    if only:
        rows = [r for r in rows if row_id(r) == only]
    print(f"[joint] manifest={manifest['build_id']} rows_to_run={len(rows)} workers={workers}", flush=True)
    precompile_for_rows(manifest, rows)
    entries = []
    order = {row_id(r): i for i, r in enumerate(rows)}
    def record(e, idx):
        t_done = time.time()
        print(f"[{idx}/{len(rows)}] {row_id(e['row'])} {e['status']}"
              + (f" cycles={e['core']['cycles']} s1={e['preprocess_s']}s core={e['core_sim_s']}s"
                 if e["status"] == "PASS" else f" error={e.get('error')}")
              + f" wall_done=+{t_done - t_all:.1f}s", flush=True)
        C.write_json(JOINT / "joint_rows.json", [
            {"row": x["row"], "row_dir": x["row_dir"], "status": x["status"],
             "error": x.get("error"), "core_cycles": x.get("core", {}).get("cycles"),
             "expected_output_sha": x.get("expected_output_sha"),
             "actual_output_sha": x.get("actual_output_sha"),
             "preprocess_s": x.get("preprocess_s"), "core_sim_s": x.get("core_sim_s"),
             "log": x.get("core", {}).get("log")}
            for x in sorted(entries, key=lambda z: order[row_id(z["row"])])])
    if workers > 1 and len(rows) > 1:
        with ThreadPoolExecutor(max_workers=workers) as ex:
            futs = {ex.submit(run_one_row, r, manifest, cs_map, a, roms): r for r in rows}
            for fut in as_completed(futs):
                e = fut.result()
                entries.append(e)
                record(e, order[row_id(e["row"])] + 1)
    else:
        for idx, r in enumerate(rows, 1):
            e = run_one_row(r, manifest, cs_map, a, roms)
            entries.append(e)
            record(e, idx)
    # merge with any pre-existing rows if run was partial? Require full set for final report.
    all_entries = []
    for r in load_rows():
        rd = JOINT / r["sim"] / r["profile"] / f"e{int(r['exp'])}" / r["config"] / r["case"]
        rp = rd / "row_result.json"
        if rp.is_file():
            all_entries.append(json.loads(rp.read_text(encoding="utf-8")))
    if len(all_entries) != 102:
        print(f"[joint] complete rows on disk: {len(all_entries)}/102; not writing final rtl4a.csv yet", flush=True)
        return 1
    all_order = {row_id(r): i for i, r in enumerate(load_rows())}
    all_entries.sort(key=lambda x: all_order[row_id(x["row"])])
    C.write_json(JOINT / "joint_rows.json", [
        {"row": x["row"], "row_dir": x["row_dir"], "status": x["status"],
         "error": x.get("error"), "core_cycles": x.get("core", {}).get("cycles"),
         "expected_output_sha": x.get("expected_output_sha"),
         "actual_output_sha": x.get("actual_output_sha"),
         "preprocess_s": x.get("preprocess_s"), "core_sim_s": x.get("core_sim_s"),
         "log": x.get("core", {}).get("log")} for x in all_entries])
    if any(e["status"] != "PASS" for e in all_entries):
        rep = write_report(all_entries)
        print(f"[joint] FAIL entries: {[e['row'] for e in all_entries if e['status']!='PASS']}", flush=True)
        return 1
    consist = check_consistency(all_entries)
    rep = write_report(all_entries)
    # cycle observations vs phase3.6 sample REF
    cycles_summary = {}
    for e in all_entries:
        r = e["row"]
        k = f"{r['sim']}_{r['profile']}_{r['config']}_e{r['exp']}"
        cycles_summary.setdefault(k, {})[r["case"]] = e["core"]["cycles"]
    summary = {
        "schema": "phase4a_rtl_joint_v1",
        "elapsed_s": round(time.time() - t_all, 3),
        "manifest": {"version": manifest["version"], "build_id": manifest["build_id"],
                     "formal_top_sha256": C.sha256_file(C.ROOT / manifest["formal_top"])},
        "sources": {
            "stage1_rtl": {"path": STAGE1_RTL, "sha256": C.sha256_file(C.ROOT / STAGE1_RTL)},
            "stage1_tb": {"path": STAGE1_TB, "sha256": C.sha256_file(C.ROOT / STAGE1_TB)},
            "thin_top": {"path": THIN_TOP, "sha256": C.sha256_file(C.ROOT / THIN_TOP)},
            "official_tb": {"path": manifest["official_tb"], "sha256": C.sha256_file(C.ROOT / manifest["official_tb"])},
            "stress_tb": {"path": STRESS_TB, "sha256": C.sha256_file(C.ROOT / STRESS_TB)},
        },
        "joint_rows_total": len(all_entries),
        "report_counts": rep["counts"],
        "cycles_summary": cycles_summary,
        "sample_ref_cycles": {
            "icarus_e0": next(e for e in all_entries if e["row"] == {"sim": "icarus", "case": "sample", "config": "REF", "exp": "0", "profile": "normal"})["core"]["cycles"],
            "icarus_e1": next(e for e in all_entries if e["row"] == {"sim": "icarus", "case": "sample", "config": "REF", "exp": "1", "profile": "normal"})["core"]["cycles"],
            "xsim_e0": next(e for e in all_entries if e["row"] == {"sim": "xsim", "case": "sample", "config": "REF", "exp": "0", "profile": "normal"})["core"]["cycles"],
            "xsim_e1": next(e for e in all_entries if e["row"] == {"sim": "xsim", "case": "sample", "config": "REF", "exp": "1", "profile": "normal"})["core"]["cycles"],
        },
        "cross_simulator": consist,
        "preprocess_timing_note": ("stage1 real-quantizer RTL simulation time is reported separately per row "
                                   "as preprocess_s; core cycles exclude all offline quantization/preprocessing; "
                                   "Icarus compiles are content-hash cached per config/exp, XSim compiles fresh per row"),
        "boundary_note": ("Joint simulation proves only the serial concatenation of the input quantizer RTL with "
                          "the unmodified V4-RH core. P/A/U/D narrowing is not integrated into the full machine, "
                          "and the 16-bit SRAM physical bandwidth is unchanged. Unit tests are not full-machine runs."),
        "status": "PASS",
    }
    C.write_json(JOINT / "joint_summary.json", summary)
    print(json.dumps({"status": "PASS", "rows": len(all_entries), "counts": rep["counts"],
                      "sample_ref": summary["sample_ref_cycles"],
                      "shared_normal_agree": len(consist["pairs"]),
                      "elapsed_s": summary["elapsed_s"]}, indent=2), flush=True)
    return 0


def main(args=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default=None, help="single row_id joint_<sim>_<profile>_<config>_<case>_e<exp>")
    ap.add_argument("--profile", default=None, help="filter integration rows by profile or sim")
    ap.add_argument("--workers", type=int, default=6, help="parallel row workers (independent directories)")
    a = ap.parse_args(args)
    return run_joint(filter_kind=a.profile, only=a.only, workers=a.workers)


if __name__ == "__main__":
    raise SystemExit(main())
