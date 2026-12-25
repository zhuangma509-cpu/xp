#!/usr/bin/env python3
"""Phase 4A quantizer unit vector generation and RTL simulation runner."""
from __future__ import annotations

import argparse
import json
import math
import re
import shutil
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common4a as C
import xsim4a

QDIR = C.RUNS / "quantizer"
RTL_FILE = C.RTL / "quantizer4a.v"
TB_FILE = C.VERIF / "tb_quantizer4a.sv"


def F(fid, name, cat, si, sf, di, df, rne=1, sweep="full"):
    return {"id": fid, "name": name, "category": cat, "src_i": si, "src_f": sf,
            "dst_i": di, "dst_f": df, "rne": rne, "sweep": sweep}


FORMATS = [
    F(1, "input_qkv8_6_rne", "input_uq8_8_full16", 8, 8, 8, 6, 1),
    F(2, "input_qkv8_4_rne", "input_uq8_8_full16", 8, 8, 8, 4, 1),
    F(3, "input_qkv8_2_rne", "input_uq8_8_full16", 8, 8, 8, 2, 1),
    F(4, "input_qkv8_0_rne", "input_uq8_8_full16", 8, 8, 8, 0, 1),
    F(5, "input_range2_uq2_6_rne", "input_uq8_8_full16", 8, 8, 2, 6, 1),
    F(6, "input_range4_uq4_4_rne", "input_uq8_8_full16", 8, 8, 4, 4, 1),
    F(7, "input_range6_uq6_2_rne", "input_uq8_8_full16", 8, 8, 6, 2, 1),
    F(8, "input_qkv8_4_floor", "input_uq8_8_full16", 8, 8, 8, 4, 0),
    F(9, "input_ref_pass_uq8_8_rne", "input_uq8_8_full16", 8, 8, 8, 8, 1),
    F(10, "pa_uq1_12_rne", "pa_uq1_15_full", 1, 15, 1, 12, 1),
    F(11, "pa_uq1_10_rne", "pa_uq1_15_full", 1, 15, 1, 10, 1),
    F(12, "pa_uq1_7_rne", "pa_uq1_15_full", 1, 15, 1, 7, 1),
    F(13, "pa_uq1_7_floor", "pa_uq1_15_full", 1, 15, 1, 7, 0),
    F(14, "s_uq21_12_rne", "sud_random_specials", 21, 16, 21, 12, 1),
    F(15, "s_uq21_8_rne", "sud_random_specials", 21, 16, 21, 8, 1),
    F(16, "s_uq21_4_rne", "sud_random_specials", 21, 16, 21, 4, 1),
    F(17, "s_uq21_8_floor", "sud_random_specials", 21, 16, 21, 8, 0),
    F(18, "u_uq12_19_rne", "sud_random_specials", 12, 23, 12, 19, 1),
    F(19, "u_uq12_15_rne", "sud_random_specials", 12, 23, 12, 15, 1),
    F(20, "u_uq12_11_rne", "sud_random_specials", 12, 23, 12, 11, 1),
    F(21, "guard_uq11_23_rne", "sud_random_specials", 12, 23, 11, 23, 1),
    F(22, "guard_uq10_23_rne", "sud_random_specials", 12, 23, 10, 23, 1),
    F(23, "d_uq5_12_rne", "sud_random_specials", 5, 16, 5, 12, 1),
    F(24, "d_uq5_8_rne", "sud_random_specials", 5, 16, 5, 8, 1),
    F(25, "d_uq5_4_rne", "sud_random_specials", 5, 16, 5, 4, 1),
    F(26, "guard_d4_16_rne", "sud_random_specials", 5, 16, 4, 16, 1),
    F(27, "guard_d3_16_rne", "sud_random_specials", 5, 16, 3, 16, 1),
]

XSIM_WRAPPERS = {
    "input_qkv8_4_rne": "tb_quant_qkv8_4_rne",
    "input_range2_uq2_6_rne": "tb_quant_qkv2_6_rne",
    "pa_uq1_7_rne": "tb_quant_p7_rne",
    "guard_d4_16_rne": "tb_quant_guard_d4",
}


def golden_quant(x, si, sf, di, df, rne):
    """Independent Python-integer golden quantizer (no model4a calls)."""
    sw = si + sf
    nw = di + df
    drop = sf - df
    assert 0 <= x < (1 << sw), (x, sw)
    assert drop >= 0 and di <= si and nw <= sw
    limit = (1 << nw) - 1
    if drop == 0:
        sat = int(x > limit)
        narrow = limit if sat else x
        backfill = narrow
        return narrow, backfill, sat
    step = 1 << drop
    q, r = divmod(x, step)
    if rne and (2 * r > step or (2 * r == step and (q & 1) == 1)):
        q += 1
    sat = int(q > limit)
    narrow = limit if sat else q
    backfill = narrow << drop
    return narrow, backfill, sat


def make_specials(si, sf, di, df):
    sw = si + sf
    nw = di + df
    drop = sf - df
    max_src = (1 << sw) - 1
    max_nw = (1 << nw) - 1
    vals = {0, 1, 2, 3, max_src, max_src - 1, max_src - 2}
    for k in range(sw):
        vals.add(1 << k)
        if (1 << k) + 1 <= max_src:
            vals.add((1 << k) + 1)
    vals.add(max_nw)
    vals.add(max_nw + 1 if max_nw + 1 <= max_src else max_src)
    if max_nw > 0:
        vals.add(max_nw - 1)
    if drop == 0:
        # Integer guard-bit truncation boundary and saturations.
        for base in (max_nw, max_nw - 1, (1 << nw) - 1, 0):
            for delta in (-2, -1, 0, 1, 2):
                v = base + delta
                if 0 <= v <= max_src:
                    vals.add(v)
    else:
        step = 1 << drop
        half = 1 << (drop - 1)
        for q in (0, 1, 2, max_nw - 1, max_nw, max_nw + 1):
            for r in (0, 1, half - 1, half, half + 1, step - 2, step - 1):
                v = (q << drop) + r
                if 0 <= v <= max_src:
                    vals.add(v)
        vals.add(max_nw << drop)
        if max_nw > 0:
            vals.add((max_nw - 1) << drop)
    return sorted(vals)


def build_vectors(fmt):
    si, sf, di, df, rne = fmt["src_i"], fmt["src_f"], fmt["dst_i"], fmt["dst_f"], fmt["rne"]
    sw, nw = si + sf, di + df
    if fmt["category"] == "input_uq8_8_full16":
        xs = list(range(0, 65536))
        desc = "exhaustive 16-bit input 0..65535"
    elif fmt["category"] == "pa_uq1_15_full":
        xs = list(range(0, 32769))
        desc = "exhaustive legal P/A input 0..32768 inclusive (1.0 raw=32768)"
    else:
        sw_bits = sw
        rng = np.random.Generator(np.random.PCG64(np.random.SeedSequence([20261222, fmt["id"]])))
        rand = rng.integers(0, 1 << sw_bits, size=4096, dtype=np.uint64)
        sp = make_specials(si, sf, di, df)
        xs = sorted(set(int(v) for v in rand.tolist()) | set(sp))
        desc = (f"4096 deterministic PCG64 random raw codes (SeedSequence[20261222,{fmt['id']}]) "
                f"plus {len(sp)} sorted specials (0, max, full-scale, half +/-1, overflow carry, "
                f"guard truncation, powers of two)")
    narrows, backfills, sats = [], [], []
    for x in xs:
        n, b, s = golden_quant(x, si, sf, di, df, rne)
        narrows.append(n); backfills.append(b); sats.append(s)
    return xs, narrows, backfills, sats, desc


def write_vectors(fmt):
    case_dir = QDIR / fmt["name"]
    build = case_dir / "build"
    build.mkdir(parents=True, exist_ok=True)
    xs, ns, bs, ss, desc = build_vectors(fmt)
    sw, nw = fmt["src_i"] + fmt["src_f"], fmt["dst_i"] + fmt["dst_f"]
    (build / "nvec.txt").write_text(f"{len(xs)}\n", encoding="ascii")
    (build / "x.mem").write_text("".join(f"{v:0{(sw + 3) // 4}x}\n" for v in xs), encoding="ascii")
    (build / "exp_narrow.mem").write_text("".join(f"{v:0{(nw + 3) // 4}x}\n" for v in ns), encoding="ascii")
    (build / "exp_backfill.mem").write_text("".join(f"{v:0{(sw + 3) // 4}x}\n" for v in bs), encoding="ascii")
    (build / "exp_sat.mem").write_text("".join(f"{s:d}\n" for s in ss), encoding="ascii")
    # independent cross-check with vectorized model arithmetic
    xarr = np.asarray(xs, dtype=np.int64)
    drop = fmt["src_f"] - fmt["dst_f"]
    if drop == 0:
        lim = (1 << nw) - 1
        m_sat = (xarr > lim).astype(np.int64)
        m_n = np.minimum(xarr, lim)
        m_b = m_n
    else:
        step = 1 << drop
        q = xarr >> drop
        r = xarr & (step - 1)
        if fmt["rne"]:
            inc = (2 * r > step) | ((2 * r == step) & ((q & 1) == 1))
            q = q + inc.astype(np.int64)
        lim = (1 << nw) - 1
        m_sat = (q > lim).astype(np.int64)
        m_n = np.minimum(q, lim)
        m_b = m_n << drop
    model_eq = bool(np.array_equal(m_n, np.asarray(ns)) and np.array_equal(m_b, np.asarray(bs))
                    and np.array_equal(m_sat, np.asarray(ss)))
    meta = {
        "format": fmt, "nvec": len(xs), "vector_desc": desc,
        "sha256": {fn: C.sha256_file(build / fn) for fn in
                   ("nvec.txt", "x.mem", "exp_narrow.mem", "exp_backfill.mem", "exp_sat.mem")},
        "independent_vectorized_crosscheck": model_eq,
        "one_exact_check": None,
    }
    if fmt["category"] == "pa_uq1_15_full":
        idx = xs.index(32768)
        meta["one_exact_check"] = {
            "x": 32768, "narrow": ns[idx], "backfill": bs[idx], "sat": ss[idx],
            "expected_narrow": 1 << fmt["dst_f"], "ok": ns[idx] == (1 << fmt["dst_f"])
            and bs[idx] == 32768 and ss[idx] == 0,
        }
        if not meta["one_exact_check"]["ok"]:
            raise RuntimeError(f"1.0 exact check failed for {fmt['name']}")
    if fmt["name"] == "input_qkv8_4_rne":
        idx = xs.index(65535)
        meta["max_input_check"] = {"x": 65535, "narrow": ns[idx], "backfill": bs[idx],
                                   "sat": ss[idx]}
    C.write_json(case_dir / "meta.json", meta)
    if not model_eq:
        raise RuntimeError(f"vector crosscheck failed {fmt['name']}")
    return meta


def run_iverilog(fmt, case_dir):
    si, sf, di, df, rne = fmt["src_i"], fmt["src_f"], fmt["dst_i"], fmt["dst_f"], fmt["rne"]
    work = C.short_work(f"q_{fmt['id']}")
    vvp = C.wsl_abs(work / "quant.vvp")
    cmd = (f"iverilog -g2012 -s tb_quant_core -P tb_quant_core.SRC_I={si} "
           f"-P tb_quant_core.SRC_F={sf} -P tb_quant_core.DST_I={di} "
           f"-P tb_quant_core.DST_F={df} -P tb_quant_core.RNE={rne} "
           f"-P tb_quant_core.TAG_ID={fmt['id']} -o \"{vvp}\" "
           f"\"{C.wsl_abs(RTL_FILE)}\" \"{C.wsl_abs(TB_FILE)}\"")
    comp = C.run_wsl(cmd, cwd=C.ROOT, timeout=180, log_path=case_dir / "iverilog_compile.log")
    sim = None
    if comp["rc"] == 0:
        sim = C.run_wsl(f'vvp "{vvp}"', cwd=case_dir, timeout=600,
                        log_path=case_dir / "iverilog_sim.log")
    text = (sim["stdout"] if sim else "") + (sim["stderr"] if sim else "")
    m = re.search(r"PASS: quantizer id=(\d+) vectors=(\d+) assertions=(\d+) errors=0", text)
    fail = re.search(r"FAIL: quantizer id=(\d+) vectors=(\d+) assertions=(\d+) errors=(\d+) "
                     r"first_idx=(-?\d+) first_kind=(\d+)", text)
    res = {
        "sim": "icarus", "compile_rc": comp["rc"],
        "sim_rc": sim["rc"] if sim else None,
        "pass": bool(m),
        "vectors": int(m.group(2)) if m else (int(fail.group(2)) if fail else None),
        "assertions": int(m.group(3)) if m else (int(fail.group(3)) if fail else None),
        "errors": 0 if m else (int(fail.group(4)) if fail else None),
        "first_idx": int(fail.group(5)) if fail else None,
        "first_kind": int(fail.group(6)) if fail else None,
        "log": C.rel(case_dir / "iverilog_sim.log"),
        "compile_s": comp["duration_s"], "sim_s": sim["duration_s"] if sim else None,
    }
    if fail:
        res["fail_line"] = fail.group(0)
    return res


def run_xsim(fmt, case_dir, top):
    res = xsim4a.run_case(case_dir, [RTL_FILE, TB_FILE], top, timeout=600, short_root=C.SHORT_ROOT)
    text = res["sim_text"]
    m = re.search(r"PASS: quantizer id=(\d+) vectors=(\d+) assertions=(\d+) errors=0", text)
    fail = re.search(r"FAIL: quantizer id=(\d+) vectors=(\d+) assertions=(\d+) errors=(\d+) "
                     r"first_idx=(-?\d+) first_kind=(\d+)", text)
    out = {
        "sim": "xsim", "top": top, "compile": res["compile"],
        "sim_rc": res["sim"]["rc"], "pass": bool(m),
        "vectors": int(m.group(2)) if m else (int(fail.group(2)) if fail else None),
        "assertions": int(m.group(3)) if m else (int(fail.group(3)) if fail else None),
        "errors": 0 if m else (int(fail.group(4)) if fail else None),
        "first_idx": int(fail.group(5)) if fail else None,
        "first_kind": int(fail.group(6)) if fail else None,
        "log": C.rel(case_dir / "xsim" / "xsim.log"),
    }
    if fail:
        out["fail_line"] = fail.group(0)
    # keep logs, drop duplicated staged build copy inside xsim
    dup = case_dir / "xsim" / "build"
    if dup.is_dir():
        shutil.rmtree(dup, ignore_errors=True)
    return out


def negative_mutation(base_fmt, base_dir):
    neg_dir = QDIR / "_negative_mutation"
    build = neg_dir / "build"
    if neg_dir.exists():
        shutil.rmtree(neg_dir)
    build.mkdir(parents=True)
    for fn in ("nvec.txt", "x.mem", "exp_backfill.mem", "exp_sat.mem"):
        shutil.copy2(base_dir / "build" / fn, build / fn)
    lines = (base_dir / "build" / "exp_narrow.mem").read_text(encoding="ascii").splitlines()
    target_idx = next(i for i, ln in enumerate(lines) if int(ln, 16) != 0)
    orig = lines[target_idx]
    mutated = int(orig, 16) ^ 1
    width = max(len(orig), len(f"{mutated:x}"))
    lines[target_idx] = f"{mutated:0{width}x}"
    (build / "exp_narrow.mem").write_text("\n".join(lines) + "\n", encoding="ascii")
    # deliberately keep formal RTL/TB untouched; rerun formal TB on mutated expectation
    r = run_iverilog(base_fmt, neg_dir)
    summary = {"base_format": base_fmt["name"], "mutated_index": target_idx,
               "original_expected_hex": orig, "mutated_expected_hex": lines[target_idx],
               "note": "Only a temporary copy of expected narrow vector is changed; formal source/TB untouched.",
               "result": r, "detected": bool(r["sim"] == "icarus" and r["pass"] is False
                                              and r["errors"] and r["errors"] > 0)}
    C.write_json(neg_dir / "negative_mutation.json", summary)
    return summary


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default=None, help="run one format name for debugging")
    ap.add_argument("--skip-xsim", action="store_true")
    args = ap.parse_args()
    t0 = time.time()
    QDIR.mkdir(parents=True, exist_ok=True)
    fmts = [f for f in FORMATS if not args.only or f["name"] == args.only]
    results = []
    for fmt in fmts:
        t1 = time.time()
        meta = write_vectors(fmt)
        case_dir = QDIR / fmt["name"]
        iv = run_iverilog(fmt, case_dir)
        xs = {}
        if not args.skip_xsim and (not args.only or fmt["name"] in XSIM_WRAPPERS):
            for nm, top in XSIM_WRAPPERS.items():
                if nm == fmt["name"]:
                    xs["xsim"] = run_xsim(fmt, case_dir, top)
        row = {"id": fmt["id"], "name": fmt["name"], "params": fmt, "nvec": meta["nvec"],
               "icarus": iv, "xsim": xs.get("xsim"), "elapsed_s": round(time.time() - t1, 3)}
        results.append(row)
        C.write_json(case_dir / "result.json", row)
        print(f"[{fmt['id']:02d}/27] {fmt['name']} n={meta['nvec']} "
              f"icarus={'PASS' if iv['pass'] else 'FAIL'} assert={iv['assertions']} "
              f"xsim={(('PASS' if xs['xsim']['pass'] else 'FAIL') if 'xsim' in xs else '-')} "
              f"t={row['elapsed_s']}s", flush=True)
        if not iv["pass"]:
            break
        if "xsim" in xs and not xs["xsim"]["pass"]:
            break
    if args.only and not args.skip_xsim and len(results) == 1:
        out_path = QDIR / f"debug_{args.only}.json"
        C.write_json(out_path, {"results": results})
        return 0 if all(r["icarus"]["pass"] and (r["xsim"] is None or r["xsim"]["pass"]) for r in results) else 1
    all_ok = len(results) == len(FORMATS) and all(
        r["icarus"]["pass"] and (r["xsim"] is None or r["xsim"]["pass"]) for r in results)
    if len(results) == len(FORMATS):
        neg = negative_mutation(FORMATS[1], QDIR / FORMATS[1]["name"])
    else:
        neg = None
    summary = {
        "formats": len(results), "formats_expected": len(FORMATS),
        "icarus_pass": sum(1 for r in results if r["icarus"]["pass"]),
        "xsim_configs": [r["name"] for r in results if r["xsim"]],
        "xsim_pass": sum(1 for r in results if r["xsim"] and r["xsim"]["pass"]),
        "all_pass": bool(all_ok and neg and neg["detected"]),
        "negative_mutation": neg,
        "rtl_sha256": C.sha256_file(RTL_FILE), "tb_sha256": C.sha256_file(TB_FILE),
        "elapsed_s": round(time.time() - t0, 3),
        "note": "Independent Python-integer golden vectors; Icarus full sweeps per requirement; "
                "XSim covers UQ8.4 RNE, UQ2.6 RNE, P7 RNE, GUARD_D4 RNE. Both combinational core "
                "and registered valid/latency-1 boundary checked; assertions count all comparisons.",
    }
    C.write_json(QDIR / "quantizer_summary.json", summary)
    print(json.dumps({"all_pass": summary["all_pass"], "icarus_pass": summary["icarus_pass"],
                      "xsim_pass": summary["xsim_pass"], "neg_detected": neg and neg["detected"],
                      "elapsed_s": summary["elapsed_s"]}, indent=2))
    return 0 if summary["all_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
