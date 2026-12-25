#!/usr/bin/env python3
"""Phase 4A additional reports: worst cases, scalar check, reciprocal, negatives."""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common4a as C
import software4a as S
import analysis4a as A
sys.path.insert(0, str(C.MODEL_DIR))
import model4a as M

WORST_FAMILIES = {
    "Q": ["Q6", "Q4", "Q2", "Q0"],
    "K": ["K6", "K4", "K2", "K0"],
    "V": ["V6", "V4", "V2", "V0"],
    "QKV": ["QKV6", "QKV4", "QKV2", "QKV0"],
    "RANGE": ["RANGE2", "RANGE4", "RANGE6"],
    "S": ["S12", "S8", "S4"],
    "P": ["P12", "P10", "P7"],
    "A": ["A12", "A10", "A7"],
    "U": ["U19", "U15", "U11"],
    "D": ["D12", "D8", "D4"],
    "TR": ["TR_QKV", "TR_S", "TR_P", "TR_A"],
    "MIX": ["MIX660", "MIX228", "MIX444"],
    "GUARD": ["GUARD_U11", "GUARD_U10", "GUARD_D4", "GUARD_D3"],
}


def _cfg_reason(cfg):
    site, ib, fb, rnd = cfg["site"], cfg["int_bits"], cfg["frac_bits"], cfg["rounding"]
    if cfg["config"] == "REF":
        return "REF baseline only: Exp approximation vs O64; no site quantization"
    if site == "MIX":
        m = cfg["mix"]
        return (f"input MIX quantization Q/K/V frac={m['Q']}/{m['K']}/{m['V']} "
                f"bits (int_bits={ib}, {rnd}); backfilled to UQ8.8 scale")
    if site == "QKV":
        return f"input Q/K/V jointly quantized to UQ{ib}.{fb} {rnd}; backfilled to UQ8.8 scale"
    if site in ("Q", "K", "V"):
        return f"input {site} quantized UQ{ib}.{fb} {rnd}; backfilled to UQ8.8 scale"
    if site == "S":
        return f"S quantized after complete 32-term dot and before row-max: UQ{ib}.{fb} {rnd}"
    if site == "P":
        return f"Exp weights P0/P1 quantized together UQ{ib}.{fb} {rnd}; A kept raw"
    if site == "A":
        return f"history coefficient A quantized UQ{ib}.{fb} {rnd}; P kept raw"
    if site == "U":
        if cfg["config"].startswith("GUARD_"):
            return f"merged U narrowed to UQ{ib}.{fb} {rnd} (integer guard bits removed, saturation)"
        return f"merged numerator U quantized UQ{ib}.{fb} {rnd}"
    if site == "D":
        if cfg["config"].startswith("GUARD_"):
            return f"merged denominator D narrowed to UQ{ib}.{fb} {rnd} (integer guard bits removed, saturation)"
        return f"merged denominator D quantized UQ{ib}.{fb} {rnd}"
    return f"site={site} UQ{ib}.{fb} {rnd}"


def _elem_intermediates(det, q_raw, k_raw, v_raw, row, col):
    return {
        "Q_raw_row": [int(x) for x in q_raw[row]],
        "Q_used_row": [int(x) for x in det["Q_used"][row]],
        "K_raw_matrix": [[int(x) for x in row_] for row_ in k_raw],
        "K_used_matrix": [[int(x) for x in row_] for row_ in det["K_used"]],
        "V_raw_col": [int(x) for x in v_raw[:, col]],
        "V_used_col": [int(x) for x in det["V_used"][:, col]],
        "S_before_row": [int(x) for x in det["S_before"][row]],
        "S_row": [int(x) for x in det["S"][row]],
        "m0": int(det["m0"][row]), "mf": int(det["mf"][row]),
        "P0_raw": [int(x) for x in det["P0_raw"][row]],
        "P1_raw": [int(x) for x in det["P1_raw"][row]],
        "P0": [int(x) for x in det["P0"][row]],
        "P1": [int(x) for x in det["P1"][row]],
        "A_raw": int(det["A_raw"][row]), "A": int(det["A"][row]),
        "D1": int(det["D1"][row]), "D2": int(det["D2"][row]),
        "U1_sel": int(det["U1"][row, col]), "U2_sel": int(det["U2"][row, col]),
        "U_pre_sel": int(det["U_pre"][row, col]), "U_sel": int(det["U"][row, col]),
        "D_pre": int(det["D_pre"][row]), "D": int(det["D"][row]),
        "Yraw_sel": int(det["Yraw"][row, col]),
        "site_sat": int(det["site_sat"]), "output_sat": int(det["output_sat"]),
        "sat_breakdown": det["sat_breakdown"],
    }


def _first_div(det, refdet):
    checks = [("Q_used", "input_Q"), ("K_used", "input_K"), ("V_used", "input_V"),
              ("S", "S"), ("P0", "P"), ("P1", "P"), ("A", "A"),
              ("U", "U"), ("D", "D")]
    for key, name in checks:
        if not np.array_equal(det[key], refdet[key]):
            return name
    return "none"


def worst_report(_args=None) -> int:
    t0 = time.time()
    cs, a, rows, cfgs, roms, o64, out, site_sat, output_sat, breakdown = A.load_outputs()
    names = [c["config"] for c in cfgs]
    idx_of = {n: i for i, n in enumerate(names)}
    best = {}
    delta_mae_cfg = {}
    for e in range(2):
        ref = out[e, 0].astype(np.int64)
        for i, n in enumerate(names):
            err = np.abs(out[e, i].astype(np.float64) / 256.0 - o64)
            flat = np.argmax(err.ravel())
            best[(e, n)] = tuple(int(x) for x in np.unravel_index(flat, err.shape))
            delta_mae_cfg[(e, n)] = float(np.abs((out[e, i].astype(np.int64) - ref) / 256.0).mean())
    specs = []
    for e in range(2):
        for fam, fl in WORST_FAMILIES.items():
            for n in fl:
                specs.append({"kind": "config", "exp": e, "family": fam, "config": n, "partner": ""})
        specs.append({"kind": "exp", "exp": e, "family": "EXP", "config": "REF", "partner": ""})
        for F in (6, 4, 2, 0):
            for a_name, b_name in (("Q", "K"), ("Q", "V"), ("K", "V")):
                ca, cb = f"{a_name}{F}", f"{b_name}{F}"
                da, db = delta_mae_cfg[(e, ca)], delta_mae_cfg[(e, cb)]
                sel, par = (ca, cb) if da >= db else (cb, ca)
                specs.append({"kind": "pair", "exp": e, "family": f"PAIR_F{F}",
                              "config": sel, "partner": par,
                              "delta_mae_sel": delta_mae_cfg[(e, sel)],
                              "delta_mae_partner": delta_mae_cfg[(e, par)]})
    header = ["exp", "mode", "family", "config", "partner_config", "case_idx", "case", "group", "split",
              "row", "col", "ref_O64", "ref_Oref_code", "ref_Oref_value",
              "test_O_code", "test_O_value", "abs_err", "signed_err", "delta_vs_ref",
              "case_site_sat", "case_output_sat", "first_divergence_stage", "trigger_reason",
              "detail_json", "repro_command"]
    ref_det_cache = {}
    out_rows = []
    for spec in specs:
        e = spec["exp"]
        mode = S.EXP_MODES[e]
        cn = spec["config"]
        i = idx_of[cn]
        cfg = cfgs[i]
        j, r, col = best[(e, cn)]
        c = cs[j]
        q, k, v = a[j]
        q64, k64, v64 = q.astype(np.int64), k.astype(np.int64), v.astype(np.int64)
        det = M.attention4a(q64, k64, v64, cfg, mode, roms, detail=True)
        if (e, j) not in ref_det_cache:
            ref_det_cache[(e, j)] = M.attention4a(q64, k64, v64, cfgs[0], mode, roms, detail=True)
        refdet = ref_det_cache[(e, j)]
        if spec["kind"] == "exp":
            first = "exp_approx"
            reason = _cfg_reason(cfg) + f"; selected max |Otest-O64| over all elements; {mode} Exp vs O64"
        elif spec["kind"] == "pair":
            first = _first_div(det, refdet)
            reason = (f"equal-F={cn[1:]} pairing {cn} vs {spec['partner']}: mean delta_mae "
                      f"{spec['delta_mae_sel']:.9g} vs {spec['delta_mae_partner']:.9g} "
                      f"(gap {spec['delta_mae_sel'] - spec['delta_mae_partner']:.9g}); "
                      + _cfg_reason(cfg))
        else:
            first = _first_div(det, refdet)
            reason = _cfg_reason(cfg) + "; selected max |Otest-O64| element (ties lowest case,row,col)"
        o64v = float(o64[j, r, col])
        oref_code = int(out[e, 0, j, r, col])
        test_code = int(out[e, i, j, r, col])
        detb = {"before_REF": _elem_intermediates(refdet, q64, k64, v64, r, col),
                "after_config": _elem_intermediates(det, q64, k64, v64, r, col)}
        if spec["kind"] == "pair":
            detb["pair"] = {"selected": cn, "partner": spec["partner"],
                            "delta_mae_selected": spec["delta_mae_sel"],
                            "delta_mae_partner": spec["delta_mae_partner"]}
        repro = (f"python scripts/phase4a/fa4a.py single --exp {e} --config {cn} "
                 f"--case {c['case']} --row {r} --col {col} --detail")
        out_rows.append([
            e, mode, spec["family"], cn, spec["partner"], j, c["case"], c["group"], c["split"],
            r, col, f"{o64v:.15g}", oref_code, f"{oref_code / 256.0:.15g}",
            test_code, f"{test_code / 256.0:.15g}",
            f"{abs(test_code / 256.0 - o64v):.15g}", f"{test_code / 256.0 - o64v:.15g}",
            f"{(test_code - oref_code) / 256.0:.15g}",
            int(site_sat[e, i, j]), int(output_sat[e, i, j]),
            first, reason,
            json.dumps(detb, separators=(",", ":"), ensure_ascii=True), repro,
        ])
    C.write_csv(C.REPORTS / "worst_cases.csv", header, out_rows)
    print(f"worst_cases.csv rows={len(out_rows)} elapsed={time.time() - t0:.1f}s")
    return 0


SCALAR_CASES = ["sample", "edge_k_lsb", "edge_tie_even", "edge_tie_odd", "edge_delta8", "edge_delta16",
                "edge_sat_edge", "new_small_00", "new_medium_00", "new_wide_00", "new_near_00",
                "new_block_00", "new_rare_00"]
DETAIL_ARRAYS = ("S_before", "S", "m0", "mf", "P0_raw", "P1_raw", "P0", "P1", "A_raw", "A",
                 "D1", "D2", "U1", "U2", "D_pre", "D", "U_pre", "U", "Yraw")


def _scalar_arrays(st):
    out = {}
    for k in DETAIL_ARRAYS:
        v = st[k]
        if k in ("S_before", "S"):
            out[k] = np.asarray(v, dtype=np.int64).reshape(16, 16)
        else:
            out[k] = np.asarray(v, dtype=np.int64)
    return out


def scalar_report(_args=None) -> int:
    t0 = time.time()
    cs, a, rows, cfgs, roms, o64 = S.load_data()
    romsl = M.roms_lists(roms)
    name_to_j = {c["case"]: j for j, c in enumerate(cs)}
    groups = []
    first_diff = None
    n_ok = 0
    assertions = 0
    lines = []
    for e, mode in enumerate(S.EXP_MODES):
        for i, cfg in enumerate(cfgs):
            for cn in SCALAR_CASES:
                j = name_to_j[cn]
                q, k, v = a[j]
                q64, k64, v64 = q.astype(np.int64), k.astype(np.int64), v.astype(np.int64)
                np_res = M.attention4a(q64, k64, v64, cfg, mode, roms, detail=True)
                sc_res = M.attention4a_scalar(q64.tolist(), k64.tolist(), v64.tolist(),
                                              cfg, mode, romsl, detail=True)
                checks = [("output", bool(np.array_equal(np_res["output"], sc_res["output"]))),
                          ("site_sat", int(np_res["site_sat"]) == int(sc_res["site_sat"])),
                          ("output_sat", int(np_res["output_sat"]) == int(sc_res["output_sat"])),
                          ("sat_breakdown", np_res["sat_breakdown"] == sc_res["sat_breakdown"])]
                sa = _scalar_arrays(sc_res["detail"])
                stage_diff = ""
                detail_eq = True
                for key in DETAIL_ARRAYS:
                    na = np.asarray(np_res[key], dtype=np.int64)
                    if na.ndim == 3 and na.shape[0] == 2 and na.shape[1] == 8:
                        na = na.reshape(16, 16)
                    eq = bool(np.array_equal(na, sa[key]))
                    checks.append((key, eq))
                    assertions += int(na.size) + 1
                    if not eq and detail_eq:
                        detail_eq = False
                        stage_diff = key
                        diff_idx = np.argwhere(na != sa[key])
                        di = [int(x) for x in (diff_idx[0].tolist() if len(diff_idx) else [])]
                        if first_diff is None:
                            first_diff = {"exp": e, "config": cfg["config"], "case": cn,
                                          "stage": key, "index": di,
                                          "numpy_value": int(na[tuple(di)]) if di else None,
                                          "scalar_value": int(sa[key][tuple(di)]) if di else None}
                assertions += 4
                ok = all(ok_ for _, ok_ in checks)
                n_ok += int(ok)
                c = cs[j]
                groups.append([e, mode, cfg["config"], cn, c["group"], c["split"],
                               "PASS" if ok else "FAIL", stage_diff,
                               json.dumps({k: bool(v) for k, v in checks}, separators=(",", ":")),
                               int(np_res["site_sat"]), int(sc_res["site_sat"]),
                               int(np_res["output_sat"]), int(sc_res["output_sat"])])
                if not ok:
                    lines.append(f"FAIL group e={e} cfg={cfg['config']} case={cn} stage={stage_diff}")
                if len(groups) % 100 == 0:
                    print(f"scalar progress {len(groups)}/1196 ok={n_ok} t={time.time()-t0:.1f}s", flush=True)
    header = ["exp", "mode", "config", "case", "group", "split", "status", "first_diff_stage",
              "checks_json", "site_sat_numpy", "site_sat_scalar", "output_sat_numpy", "output_sat_scalar"]
    (C.RUNS / "scalar").mkdir(parents=True, exist_ok=True)
    C.write_csv(C.RUNS / "scalar" / "scalar_groups.csv", header, groups)
    summary = {"groups": len(groups), "passed": n_ok, "failed": len(groups) - n_ok,
               "cases": SCALAR_CASES, "configs": len(cfgs), "exps": 2,
               "intermediate_keys": list(DETAIL_ARRAYS),
               "assertion_comparisons": assertions,
               "first_diff": first_diff, "elapsed_s": round(time.time() - t0, 3),
               "note": "NumPy int64 model vs pure-Python arbitrary-precision scalar mirror; "
                       "every output/site_sat/output_sat/breakdown and intermediate array compared exactly."}
    C.write_json(C.RUNS / "scalar" / "scalar_summary.json", summary)
    C.write_json(C.REPORTS / "scalar_check.json", summary)
    log = (f"# Phase 4A independent scalar check\n# groups={len(groups)} configs={len(cfgs)} exp=2 "
           f"cases={len(SCALAR_CASES)}\n# intermediates={','.join(DETAIL_ARRAYS)}\n"
           f"# assertions={assertions} errors={len(groups) - n_ok} elapsed_s={summary['elapsed_s']}\n"
           + "\n".join(lines) + "\n" +
           (f"PASS: scalar check groups={len(groups)} errors=0 assertions={assertions}\n"
            if n_ok == len(groups) else
            f"FAIL: scalar check groups={len(groups)} errors={len(groups) - n_ok} first_diff={first_diff}\n"))
    (C.RUNS / "scalar" / "scalar_check.log").write_text(log, encoding="utf-8", newline="\n")
    print(log)
    return 0 if n_ok == len(groups) else 1


def reciprocal_report(_args=None) -> int:
    t0 = time.time()
    cs, a, rows, cfgs, roms, o64 = S.load_data()
    quant_names = [r["config"] for r in rows
                   if r["site"] in ("REF", "Q", "K", "V", "QKV", "RANGE", "MIX") or r["config"] == "TR_QKV"]
    if len(quant_names) != 24:
        raise RuntimeError(f"expected 24 reciprocal configs, got {len(quant_names)}")
    idx_of = {c["config"]: i for i, c in enumerate(cfgs)}
    out_dir = C.RUNS / "reciprocal"
    out_dir.mkdir(parents=True, exist_ok=True)
    rec_rows = []
    n_ok = n_bad = 0
    anomalies = []
    for e, mode in enumerate(S.EXP_MODES):
        for cn in quant_names:
            cfg = cfgs[idx_of[cn]]
            for j, c in enumerate(cs):
                q, k, v = a[j]
                ok, mism, bad_r0 = M.reciprocal_check(q.astype(np.int64), k.astype(np.int64),
                                                      v.astype(np.int64), cfg, mode, roms)
                rec_rows.append([e, mode, cn, c["case"], c["group"], c["split"],
                                 "PASS" if ok else "FAIL", int(mism), int(bad_r0)])
                if ok:
                    n_ok += 1
                else:
                    n_bad += 1
                    anomalies.append({"exp": e, "config": cn, "case": c["case"],
                                      "mismatch": int(mism), "bad_r0": int(bad_r0)})
    header = ["exp", "mode", "config", "case", "group", "split", "status",
              "mismatch_count", "bad_r0_count"]
    C.write_csv(out_dir / "recip_checks.csv", header, rec_rows)
    summary = {"configs": quant_names, "n_configs": len(quant_names), "rows": len(rec_rows),
               "passed": n_ok, "failed": n_bad, "anomalies": anomalies[:50],
               "elapsed_s": round(time.time() - t0, 3),
               "scope": "REF and input-quantization configs only (Q/K/V/QKV/RANGE/MIX/TR_QKV); "
                        "hardware reciprocal R=2^36//D, q0=(U*R)>>35, remainder correction and RNE "
                        "compared with direct RNE(2U/D). U/D quantization guard configs are separate "
                        "merged-storage sensitivity experiments and are not claimed to satisfy this "
                        "single-correction bound."}
    C.write_json(out_dir / "reciprocal_summary.json", summary)
    log = (f"# Phase 4A reciprocal cross-check\n# configs={len(quant_names)} rows={len(rec_rows)}\n"
           f"# elapsed_s={summary['elapsed_s']}\n"
           + ("PASS: reciprocal check rows=%d errors=0 anomalies=0\n" % len(rec_rows)
              if n_bad == 0 else f"FAIL: reciprocal check anomalies={n_bad}\n"))
    (out_dir / "reciprocal_check.log").write_text(log, encoding="utf-8", newline="\n")
    print(log.strip())
    return 0 if n_bad == 0 else 1


def negatives_report(_args=None) -> int:
    out_dir = C.RUNS / "negatives"
    out_dir.mkdir(parents=True, exist_ok=True)
    x = 65535
    narrow, backfill, sat = M.quantize_int(x, 8, 8, 4, "rne")
    drop = 4
    s = 1 << drop
    q, r = divmod(x, s)
    if 2 * r > s or (2 * r == s and (q & 1)):
        q += 1
    nw = 8 + 4
    wrap_narrow = q & ((1 << nw) - 1)
    wrap_backfill = wrap_narrow << drop
    correct = {
        "example": "UQ8.8->UQ8.4 RNE x=65535", "source_code": x,
        "source_format": "UQ8.8", "target_format": "UQ8.4",
        "rounded_narrow_before_sat": q, "max_narrow": (1 << nw) - 1,
        "correct_narrow": narrow, "correct_backfill": backfill, "correct_sat": bool(sat),
        "hypothetical_12bit_wrap_narrow": wrap_narrow,
        "hypothetical_12bit_wrap_backfill": wrap_backfill,
        "backfill_error_if_wrap": backfill - wrap_backfill,
        "note": "Carry must be kept and saturation checked before truncation; wrapping 4096 to 12 bits yields 0 and catastrophic inversion."
    }
    C.write_json(out_dir / "uq8_4_65535.json", correct)
    q = np.full((16, 32), 256, dtype=np.int64)
    k = np.full((16, 32), 256, dtype=np.int64)
    v = ((np.arange(512, dtype=np.int64).reshape(16, 32) * 12345 + 7) % 65536)
    np.save(out_dir / "guard_d4_input.npy", np.stack([q, k, v]).astype(np.uint16), allow_pickle=False)
    cfg = next(c for c in M.load_configs()[1] if c["config"] == "GUARD_D4")
    roms = M.load_roms()
    det = M.attention4a(q, k, v, cfg, "lut", roms, detail=True)
    d_pre = det["D_pre"]
    if not np.all(d_pre == 1048576):
        raise RuntimeError(f"unexpected GUARD_D4 D_pre {d_pre}")
    nw = 4 + 16
    m20 = (1 << nw) - 1
    correct_d = det["D"]
    wrap_d = d_pre & m20
    guard = {
        "example": "GUARD_D4 all-equal scores",
        "input": "runs/phase4a/negatives/guard_d4_input.npy",
        "shape": [3, 16, 32], "q_fill_code": 256, "k_fill_code": 256,
        "v_pattern": "((arange(512).reshape(16,32)*12345+7) mod 65536)",
        "exp_mode": "lut", "config": "GUARD_D4 (site D, UQ5.16 -> UQ4.16 RNE, wrap=saturation target)",
        "D_pre_raw_unique": sorted(set(int(x) for x in d_pre.tolist())),
        "D_pre_uq5_16_value": float(d_pre[0]) / 65536.0,
        "target_max_raw_M": m20,
        "correct_narrow": int(correct_d[0]), "correct_backfill_D": int(correct_d[0]),
        "correct_D_saturated_rows": int(det["sat_breakdown"]["D"]),
        "correct_site_sat": int(det["site_sat"]),
        "hypothetical_wrap_narrow": int(wrap_d[0]), "hypothetical_wrap_D": int(wrap_d[0]),
        "correct_output_sha256": M.sha_matrix(det["output"]),
        "correct_output_code_sample": [int(x) for x in det["output"][0, :8]],
        "note": "D_pre=2^20 exceeds 20-bit max 2^20-1 by 1: correct RNE+saturation clamps to 1048575. "
                "A 20-bit wrap gives D=0; the wrap path below must error-exit (rc=2) and must not replace D with 1.",
    }
    C.write_json(out_dir / "guard_d4_saturate.json", guard)
    r = C.run_cmd([sys.executable, str(C.SCRIPTS / "neg_child.py")], cwd=C.ROOT, timeout=120)
    log_wrap = (f"# hypothetical GUARD_D4 20-bit wrap negative test\n"
                f"# command: {sys.executable} scripts/phase4a/neg_child.py\n"
                f"# rc={r['rc']}\n--- stdout ---\n{r['stdout']}\n--- stderr ---\n{r['stderr']}\n")
    (out_dir / "guard_d4_wrap_zero.log").write_text(log_wrap, encoding="utf-8", newline="\n")
    summary = {"examples": ["uq8_4_65535.json", "guard_d4_saturate.json", "guard_d4_wrap_zero.log"],
               "in_13984_rows": False,
               "uq8_4_correct_backfill": int(backfill), "uq8_4_wrap_backfill": int(wrap_backfill),
               "guard_d4_correct_D": int(correct_d[0]), "guard_d4_wrap_D": int(wrap_d[0]),
               "wrap_child_rc": int(r["rc"]),
               "error_exit_verified": r["rc"] == 2 and "refusing to substitute D=1" in r["stdout"]}
    C.write_json(out_dir / "negatives_summary.json", summary)
    print(json.dumps(summary, indent=2))
    return 0 if summary["error_exit_verified"] and wrap_backfill == 0 and int(wrap_d[0]) == 0 else 1
