#!/usr/bin/env python3
"""Phase-3.5 unit regression: Phase-2 units, Phase-3 units, and new modules.

Every case runs in its own runs/units/<case> directory with explicit sources,
fixed-seed fixtures, raw compile/sim logs, and is recorded in
reports/extra_tests.csv.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import common35 as C  # noqa: E402
from model.phase2 import array_cases, exp_vectors, unit_fixtures  # noqa: E402
from model.phase2.golden import load_roms, rne_int  # noqa: E402
from model.phase3 import unit_vectors  # noqa: E402
from reports35 import rel, upsert_extra, save_json  # noqa: E402

OFF_SRAM = "official/code/rtl/simple_sram_8port.v"
RTL2 = "rtl/phase2"
RTL3 = "rtl/phase3"
RTL35 = "rtl/phase35"
UNITS = "verification/phase35/units"


def write_logs(cdir, comp, sim, extra=""):
    (cdir / "compile.log").write_text(
        f"# cmd: {comp['cmd']}\n# rc={comp['rc']} duration_s={comp['duration_s']}\n"
        f"--- stdout ---\n{comp['stdout']}\n--- stderr ---\n{comp['stderr']}\n",
        encoding="utf-8", errors="replace")
    (cdir / "sim.log").write_text(
        f"# cmd: {sim['cmd']}\n# rc={sim['rc']} duration_s={sim['duration_s']} timed_out={sim['timed_out']}\n"
        f"--- stdout ---\n{sim['stdout']}\n--- stderr ---\n{sim['stderr']}\n",
        encoding="utf-8", errors="replace")
    (cdir / "run.log").write_text(
        f"# === source: compile.log ===\n{comp['cmd']}\n{comp['stdout']}{comp['stderr']}\n"
        f"# === source: sim.log ===\n{sim['cmd']}\n{sim['stdout']}{sim['stderr']}\n{extra}",
        encoding="utf-8", errors="replace")


def run_case(name, version, sources, top, defines, expected, seed, coverage,
             plusargs=None, prep=None, pass_re=None, fail_re="FAIL"):
    cdir = ROOT / "runs" / "units" / name
    if cdir.exists():
        shutil.rmtree(cdir)
    (cdir / "build").mkdir(parents=True)
    if prep:
        prep(cdir / "build")
    comp = C.compile_icarus(cdir / "build" / "sim.vvp", sources, top, defines)
    sim = {"rc": 1, "stdout": "", "stderr": "compile failed", "duration_s": 0, "timed_out": False, "cmd": ""}
    pa = plusargs or ""
    if isinstance(pa, (list, tuple)):
        pa = " ".join(pa)
    if comp["rc"] == 0:
        sim = C.run_icarus(cdir / "build" / "sim.vvp", cdir, pa, timeout=600)
    write_logs(cdir, comp, sim)
    text = sim["stdout"] + "\n" + sim["stderr"]
    pass_line = ""
    if pass_re:
        import re
        m = re.search(pass_re, text, re.M)
        if m:
            pass_line = m.group(0).strip()
    import re as _re
    fail_lines = [ln.strip() for ln in text.splitlines()
                  if (_re.search(fail_re, ln) or "ERROR" in ln) and "0 errors" not in ln]
    ok = bool(comp["rc"] == 0 and sim["rc"] == 0 and pass_line and not fail_lines)
    if not ok and not pass_line:
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        pass_line = lines[-1] if lines else "no output"
    obs = pass_line
    if fail_lines:
        obs += " | " + " | ".join(fail_lines[:3])
    row = {
        "version": version, "mode": f"unit_{name}", "seed/trigger": str(seed),
        "expected": expected, "observed": "PASS " + obs if ok else "FAIL " + obs,
        "coverage count": str(coverage), "log path": rel(cdir / "run.log"),
    }
    meta = {"name": name, "ok": ok, "row": row, "comp_rc": comp["rc"],
            "sim_rc": sim["rc"], "duration_s": sim.get("duration_s", 0),
            "sources": sources, "top": top, "defines": defines}
    save_json(cdir / "case.json", meta)
    print(f"[{'PASS' if ok else 'FAIL'}] {name}: {obs}", flush=True)
    return row, ok


def prep_one(files, mapping=None):
    def fn(build):
        for src in files:
            dst = build / (mapping(src) if mapping else Path(src).name)
            shutil.copy2(ROOT / src, dst)
    return fn


def prep_copy(files):
    def fn(build):
        for src in files:
            shutil.copy2(Path(src), build / Path(src).name)
    return fn


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default=None)
    args = ap.parse_args()
    rows = []
    oks = []

    def add(*a, **kw):
        name = a[0]
        if args.only and args.only not in name:
            return
        try:
            r, ok = run_case(*a, **kw)
            rows.append(r)
            oks.append(ok)
        except Exception as exc:
            print(f"[FAIL] {name}: {exc}", flush=True)
            rows.append({"version": a[1], "mode": f"unit_{name}", "seed/trigger": str(a[5]),
                         "expected": a[4], "observed": f"FAIL exception {exc}",
                         "coverage count": str(a[6]), "log path": ""})
            oks.append(False)

    # Shared fixtures/vectors generated in runs/_unit_vectors.
    vroot = ROOT / "runs" / "_unit_vectors"
    if vroot.exists() and not args.only:
        shutil.rmtree(vroot)
    vroot.mkdir(parents=True, exist_ok=True)
    exp_sum = exp_vectors.generate(vroot / "exp")
    arr_sum = array_cases.generate(vroot / "array")
    fx = vroot / "fixtures"
    loader_fx = unit_fixtures.write_loader_fixture(fx)
    pcache_fx = unit_fixtures.write_p_rows_fixture(fx)

    # Phase-2 units
    add("pe_unit", "V0-V3", [f"{RTL2}/pe.v", f"{UNITS}/tb_pe_unit.sv"], "tb_pe_unit", [],
        "PE_UNIT_PASS continuous/passthrough/pause/max32/reset", 20261220, "PE unit cases",
        pass_re=r"PE_UNIT_PASS[^\n]*", fail_re="PE_UNIT_FAIL")
    arr_files = ["array_tests.txt", "a_mem.hex", "b_mem.hex", "e_mem.hex"]
    add("systolic_array_unit", "V0-V3",
        [f"{RTL2}/pe.v", f"{RTL2}/delay_pipe.v", f"{RTL2}/systolic_array.v", f"{UNITS}/tb_systolic_array.sv"],
        "tb_systolic_array", [],
        "ARRAY_PASS file-driven 8x8 array vectors", 20261220, arr_sum["tests"], plusargs=[],
        prep=lambda build: [shutil.copy2(vroot / "array" / f, build / f) for f in arr_files],
        pass_re=r"ARRAY_PASS[^\n]*", fail_re=r"ARRAY_(?:FAIL|ERR)")
    exp_base_src = [f"{RTL2}/exp_rom_lut.v", f"{RTL2}/exp_rom_base2.v", f"{RTL2}/exp_lane_lut.v",
                    f"{RTL2}/exp_lane_base2.v", f"{RTL2}/exp8_row.v"]
    exp_files = ["single_d.hex", "single_e.hex", "single_count.hex", "e8_in.hex", "e8_out.hex", "e8_count.hex"]
    for em, mname in ((0, "lut"), (1, "base2")):
        add(f"exp_unit_{mname}", "V0-V3", exp_base_src + [f"{UNITS}/tb_exp_unit.sv"], "tb_exp_unit",
            [f"EXP_MODE={em}"], f"EXP_UNIT_PASS mode={em} (single+e8, II=1, backpressure)", 20261220,
            f"{exp_sum[mname]['single_vectors']} single + {exp_sum[mname]['e8_batches']} e8 batches",
            prep=prep_copy([vroot / "exp" / mname / f for f in exp_files]),
            pass_re=rf"EXP_UNIT_PASS mode={em}\b[^\n]*", fail_re="EXP_UNIT_FAIL")
        add(f"softmax_frontend_{mname}", "V0-V1",
            exp_base_src + [f"{RTL2}/softmax_frontend.v", f"{UNITS}/tb_softmax_frontend.sv"],
            "tb_softmax_frontend", [f"EXP_MODE={em}"],
            f"SM_PASS mode={em} (66 rows incl. reset/bypass/backpressure)", 20261220,
            exp_sum[mname]["sm_rows"],
            prep=prep_copy([vroot / "exp" / mname / f for f in ["sm_s.hex", "sm_p.hex", "sm_meta.hex", "sm_count.hex"]]),
            pass_re=rf"SM_PASS mode={em}\b[^\n]*", fail_re="SM_FAIL")
    for pf in (0, 1):
        add(f"loader_cache_prefetch{pf}", "V0-V2",
            [f"{RTL2}/phase2_loader.v", OFF_SRAM, f"{UNITS}/tb_loader_cache.sv"], "tb_loader_cache",
            [f"PREFETCH={pf}"], f"LOADER_PASS prefetch={pf} beats/overlap/K1 + negative protocol tests",
            20261220, "loader/cache unit cases",
            prep=prep_copy([fx / "priv_sram.hex"]),
            pass_re=rf"LOADER_PASS prefetch={pf}\b[^\n]*", fail_re="LOADER_FAIL")
        add(f"loader_ram_prefetch{pf}", "V3",
            [f"{RTL35}/phase2_loader_ram.v", OFF_SRAM, f"{UNITS}/tb_loader_cache.sv"], "tb_loader_cache",
            [f"PREFETCH={pf}"], f"LOADER_PASS prefetch={pf} new RAM loader + negative protocol tests",
            20261220, "V3 RAM-loader unit cases",
            prep=prep_copy([fx / "priv_sram.hex"]),
            pass_re=rf"LOADER_PASS prefetch={pf}\b[^\n]*", fail_re="LOADER_FAIL")
    add("p_cache_unit", "V0-V3", [f"{RTL2}/p_cache.v", f"{UNITS}/tb_p_cache.sv"], "tb_p_cache", [],
        "P_CACHE_PASS fill/row-write/use/column-read + negative tests", 20261221, "p_cache unit cases",
        prep=prep_copy([fx / "p_rows.hex"]), pass_re=r"P_CACHE_PASS[^\n]*", fail_re="P_CACHE_FAIL")

    # New Exp / block-softmax units
    add("opt_exp_lane_exhaustive", "V2-V3",
        [f"{RTL2}/exp_rom_lut.v", f"{RTL2}/exp_rom_base2.v", f"{RTL2}/exp_lane_lut.v",
         f"{RTL2}/exp_lane_base2.v", f"{RTL35}/opt_exp_lane.v", f"{UNITS}/tb_p35_exp_lane.sv"],
        "tb_p35_exp_lane", [], "old==new both modes d=0..1048576 + endpoints + high bits + CE stalls",
        37, "1049097 comparisons, 28396 stalls",
        pass_re=r"PASS: opt_exp_lane exhaustive[^\n]*", fail_re="FAIL:")
    sm_vectors = {
        "sm_scores.hex": None, "sm_ctrl.hex": None, "sm_nblocks.hex": None,
        "sm_exp_e0.hex": None, "sm_exp_e1.hex": None,
    }
    import gen_sm_vectors  # noqa: E402
    for em in (0, 1):
        cdir = ROOT / "runs" / "units" / f"opt_sm_e{em}"
        if cdir.exists():
            shutil.rmtree(cdir)
        (cdir / "build").mkdir(parents=True)
        subprocess_call = [sys.executable, str(ROOT / "scripts" / "gen_sm_vectors.py"), "--out", str(cdir / "build")]
        import subprocess
        subprocess.run(subprocess_call, cwd=str(ROOT), check=True, capture_output=True, text=True)
        shutil.copy2(cdir / "build" / f"sm_exp_e{em}.hex", cdir / "build" / "sm_exp.hex")
        # run_case clears cdir; regenerate inside prep instead
        def prep_sm(build, em=em):
            subprocess.run(subprocess_call, cwd=str(ROOT), check=True, capture_output=True, text=True)
            shutil.copy2(build / f"sm_exp_e{em}.hex", build / "sm_exp.hex")
        add(f"opt_sm_e{em}", "V2-V3",
            [f"{RTL2}/exp_rom_lut.v", f"{RTL2}/exp_rom_base2.v", f"{RTL35}/opt_exp_lane.v",
             f"{RTL35}/opt_sm.v", f"{UNITS}/tb_p35_opt_sm.sv"], "tb_p35_opt_sm",
            [f"P35_SM_E={em}"], "PASS 6 blocks/48 rows both groups/reset/alpha/P/backpressure/stalls",
            20261220 + em, "6 blocks x 8 rows, 18 stall cycles", prep=prep_sm,
            pass_re=rf"PASS: tb_p35_opt_sm E={em}[^\n]*", fail_re="SM_UNIT_FAIL")

    # Phase-3 units
    p3vec = vroot / "p3"
    mul_meta = unit_vectors.gen_mul_vectors(p3vec, count=100000, seed=20261230)
    inv_meta = unit_vectors.gen_inv_vectors(p3vec, count=10000, seed=20261231)
    vpu_meta = unit_vectors.gen_vpu_vectors(p3vec, seed=20261232, n_each=1200)
    p3files = [p.name for p in p3vec.iterdir() if p.is_file()]
    p3prep = prep_copy([p3vec / f for f in p3files])
    add("p3_mul35_unit", "V1-V3", [f"{RTL3}/p3_mul35.v", f"{UNITS}/tb_p3_mul.sv"], "tb_p3_mul", [],
        "100000 fixed-seed vectors exact unsigned product", 20261230, mul_meta["count"],
        plusargs=["+DIR=build"], prep=p3prep, pass_re=r"PASS:[^\n]*", fail_re="FAIL")
    add("p3_inv_unit", "V1-V3", [f"{RTL3}/p3_inv_unit.v", f"{UNITS}/tb_p3_inv.sv"], "tb_p3_inv", [],
        "10000 vectors incl D neighborhoods, stalls, reset; floor(2^36/D)", 20261231, inv_meta["count"],
        plusargs=["+DIR=build"], prep=p3prep, pass_re=r"PASS:[^\n]*", fail_re="FAIL")
    add("p3_inverse_dual", "V1-V3",
        [f"{RTL3}/p3_inv_unit.v", f"{RTL3}/p3_inverse_dual.v", f"{UNITS}/tb_p3_dual.sv"], "tb_p3_dual", [],
        "1250 8-row transactions: even/odd/back-to-back/stall/reset+recovery", 20261231, "10000 rows",
        plusargs=["+DIR=build"], prep=p3prep, pass_re=r"PASS:[^\n]*", fail_re="FAIL")
    add("p3_vpu_unit", "V1-V3",
        [f"{RTL3}/p3_mul35.v", f"{RTL3}/p3_vpu.v", f"{UNITS}/tb_p3_vpu.sv"], "tb_p3_vpu", [],
        "4 modes mixed A=0/1/32767/32768 boundaries, D/U RNE ties, saturation", 20261232,
        "4 modes x n_each=1200", plusargs=["+DIR=build"], prep=p3prep,
        pass_re=r"PASS:[^\n]*", fail_re="FAIL")

    # Backend protocol unit against the new sched backend (V1-V3).
    man = C.load_manifest("V1")
    p3_sources = man["rtl_sources"] + [f"{UNITS}/tb_p3_backend_proto.sv"]
    def check_backend_proto():
        cdir = ROOT / "runs" / "units" / "p3_backend_proto_new"
        build = cdir / "build"
        out_file = build / "backend_outputs.txt"
        return out_file
    def _proto_prep(build):
        pass
    if not args.only or "p3_backend_proto_new" in args.only:
        cdir = ROOT / "runs" / "units" / "p3_backend_proto_new"
        if cdir.exists():
            shutil.rmtree(cdir)
        (cdir / "build").mkdir(parents=True)
        comp = C.compile_icarus(cdir / "build" / "sim.vvp", p3_sources, "tb_p3_backend_proto", [])
        sim = {"rc": 1, "stdout": "", "stderr": "compile failed", "duration_s": 0, "timed_out": False, "cmd": ""}
        if comp["rc"] == 0:
            sim = C.run_icarus(cdir / "build" / "sim.vvp", cdir, [], timeout=600)
        write_logs(cdir, comp, sim)
        text = sim["stdout"] + "\n" + sim["stderr"]
        pass_line = next((ln.strip() for ln in text.splitlines() if ln.strip().startswith("PASS:")), "")
        fail_lines = [ln.strip() for ln in text.splitlines() if "FAIL" in ln or "ERROR" in ln]
        out_file = cdir / "build" / "backend_outputs.txt"
        # Independent arithmetic check of captured outputs (same formulas as phase3_backend_proto).
        records = []
        if out_file.exists():
            for ln in out_file.read_text(encoding="utf-8").splitlines():
                if not ln.startswith("OUT"):
                    continue
                parts = dict(x.split("=", 1) for x in ln.split()[1:])
                records.append({"sc": int(parts.get("sc", "0")), "qb": int(parts["qb"]),
                                "f": int(parts["f"]), "row": int(parts["row"]), "o": parts["o"]})
        def u1(row, f, j):
            return (1 << 27) + row * (1 << 20) + f * (1 << 18) + j * (1 << 14)
        def u2(row, f, j):
            return (1 << 20) + row * (1 << 12) + f * (1 << 10) + j * 7
        def exp_hex(alpha):
            d1 = 65536; d2 = 65536
            d = (d2 << 1) + rne_int(d1 * alpha, 1 << 14)
            rcp = (1 << 36) // d
            out = {}
            for f in range(4):
                for row in range(8):
                    lanes = []
                    for j in range(8):
                        u_hist = rne_int(u1(row, f, j) * alpha, 1 << 15)
                        u = u_hist + u2(row, f, j)
                        n = u << 1; q0 = (u * rcp) >> 35; r0 = n - q0 * d
                        corr = 1 if r0 >= d else 0
                        q = q0 + corr; r = r0 - (d if corr else 0)
                        y = q + (1 if 2 * r > d else 0) + (1 if 2 * r == d and (q & 1) else 0)
                        lanes.append(min(y, 65535))
                    v = 0
                    for j, x in enumerate(lanes):
                        v |= (x & 0xFFFF) << (16 * j)
                    out[(f, row)] = f"{v:032x}"
            return out
        exp = {1: (exp_hex(32768), 0), 2: (exp_hex(16384), 1)}
        out_err = 0
        for sc in (1, 2):
            ex, qb = exp[sc]
            recs = [r for r in records if r["sc"] == sc]
            seen = {}
            for r in recs:
                key = (r["f"], r["row"])
                if r["qb"] != qb or key not in ex or key in seen or r["o"] != ex[key]:
                    out_err += 1
                else:
                    seen[key] = r["o"]
            if len(recs) != 32 or len(seen) != 32:
                out_err += 1
        ok = bool(comp["rc"] == 0 and sim["rc"] == 0 and pass_line and not fail_lines and out_err == 0)
        obs = pass_line or "no PASS"
        if out_err:
            obs += f" | independent_output_errors={out_err}"
        row = {"version": "V1-V3", "mode": "unit_p3_backend_proto_new", "seed/trigger": "20261221",
               "expected": "new backend protocol: PV wait/tag, delayed inverse, FIFO full 16, backpressure, reset, independent arithmetic",
               "observed": ("PASS " if ok else "FAIL ") + obs,
               "coverage count": "64 FIFO outputs / 2 scenarios", "log path": rel(cdir / "run.log")}
        save_json(cdir / "case.json", {"ok": ok, "row": row, "out_errors": out_err,
                                        "records": len(records)})
        rows.append(row); oks.append(ok)
        print(f"[{'PASS' if ok else 'FAIL'}] p3_backend_proto_new: {obs}", flush=True)

    n = upsert_extra(rows)
    save_json(ROOT / "runs" / "units" / "units_summary.json", {
        "pass": sum(1 for x in oks if x), "total": len(oks), "results": rows})
    print(f"UNITS done pass={sum(1 for x in oks if x)}/{len(oks)} extra_rows={n}")
    return 0 if all(oks) else 1


if __name__ == "__main__":
    sys.exit(main())
