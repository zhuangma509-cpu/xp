#!/usr/bin/env python3
"""Phase 4A statistical reports derived from outputs.npy / model intermediates."""
from __future__ import annotations

import csv
import json
import math
import shutil
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common4a as C
import software4a as S
sys.path.insert(0, str(C.MODEL_DIR))
import model4a as M

SUMMARY_SCOPES = (["sample", "legacy", "dev", "holdout"] +
                  [x for g in S.NEW_DISTS for x in (g, f"{g}/dev", f"{g}/holdout")] +
                  ["edge", "full"])

RANGE_TENSORS = ("Q", "K", "V", "S", "P", "A", "U", "D")
RANGE_FMT = {
    "Q": (8, 8), "K": (8, 8), "V": (8, 8), "S": (21, 16),
    "P": (1, 15), "A": (1, 15), "U": (12, 23), "D": (5, 16),
}
RANGE_INT_COLS = (1, 2, 3, 4, 5, 6, 8, 10, 11, 12, 16, 21)


def load_outputs():
    cs, a, rows, cfgs, roms, o64 = S.load_data()
    out = np.load(C.REPORTS / "outputs.npy", allow_pickle=False)
    z = np.load(C.RUNS / "full" / "sats.npz", allow_pickle=False)
    site_sat = z["site_sat"]
    output_sat = z["output_sat"]
    breakdown = z["breakdown"]
    if out.shape != (2, 46, 152, 16, 32) or out.dtype != np.uint16:
        raise RuntimeError("outputs.npy shape/dtype")
    return cs, a, rows, cfgs, roms, o64, out, site_sat, output_sat, breakdown


def _scope_xyz(cs):
    return S.scope_indices(cs)


def summary_report(_args=None) -> int:
    t0 = time.time()
    cs, a, rows, cfgs, roms, o64, out, site_sat, output_sat, breakdown = load_outputs()
    scopes = S.scope_indices(cs)
    header = ["scope", "exp", "mode", "config", "family", "n_cases", "n_elements",
              "mae", "rmse", "max_abs", "p99_abs", "bias", "delta_mae",
              "changed", "changed_rate", "site_sat", "site_elems", "site_sat_rate",
              "output_sat", "output_elems", "output_sat_rate"] + [f"sat_{k}" for k in S.SAT_KEYS]
    out_rows = []
    for e, mode in enumerate(S.EXP_MODES):
        ref = out[e, 0]
        for sc in SUMMARY_SCOPES:
            j_idx = np.asarray(scopes[sc], dtype=int)
            n = len(j_idx)
            for i, cfg in enumerate(cfgs):
                o = out[e, i, j_idx].astype(np.float64) / 256.0
                err = o - o64[j_idx]
                ab = np.abs(err)
                delta = (out[e, i, j_idx].astype(np.int64) - ref[j_idx].astype(np.int64)) / 256.0
                spc, opc = S.site_per_case(cfg)
                s_elems = n * spc
                o_elems = n * opc
                s_sum = int(site_sat[e, i, j_idx].sum())
                o_sum = int(output_sat[e, i, j_idx].sum())
                changed = int(np.count_nonzero(out[e, i, j_idx] != ref[j_idx]))
                bd = breakdown[e, i, j_idx].sum(axis=0)
                if int(bd.sum()) != s_sum:
                    raise RuntimeError(f"breakdown sum mismatch e{e} {cfg['config']} {sc}")
                vals = [sc, e, mode, cfg["config"], S.config_family(cfg["config"]), n, n * 512,
                        S.fmt_f(float(ab.mean())), S.fmt_f(float(np.sqrt((err ** 2).mean()))),
                        S.fmt_f(float(ab.max())),
                        S.fmt_f(float(np.percentile(ab.ravel(), 99, method="linear"))),
                        S.fmt_f(float(err.mean())), S.fmt_f(float(np.abs(delta).mean())),
                        changed, S.fmt_f(changed / float(n * 512)),
                        s_sum, s_elems, S.fmt_f(s_sum / s_elems if s_elems else 0.0),
                        o_sum, o_elems, S.fmt_f(o_sum / o_elems if o_elems else 0.0)]
                vals += [int(x) for x in bd]
                out_rows.append(vals)
    C.write_csv(C.REPORTS / "summary4a.csv", header, out_rows)
    print(f"summary4a.csv rows={len(out_rows)} elapsed={time.time()-t0:.1f}s")
    return 0


def _ref_score_matrix(a_j):
    q = a_j[0].astype(np.int64)
    k = a_j[1].astype(np.int64)
    return q @ k.T


def score_report(_args=None) -> int:
    t0 = time.time()
    cs, a, rows, cfgs, roms, o64, out, site_sat, output_sat, breakdown = load_outputs()
    nc, ncf = len(cs), len(cfgs)
    scopes_idx = S.scope_indices(cs)
    ref_S = np.stack([_ref_score_matrix(a[j]) for j in range(nc)])  # [152,16,16]
    # per-(exp,cfg,case) statistic arrays
    keys_int = ["rows_orig_tie", "rows_new_tie", "orig_unique_rows", "orig_max_displaced",
                "unique_to_tie", "max_set_changed", "pair_order_flips",
                "orig_maxset_sum", "new_maxset_sum", "orig_maxset_max", "new_maxset_max",
                "gap_unique_count", "s_changed", "p_raw_nonzero", "p_quant_to_zero",
                "p_exp_oor", "p_exp_rounded", "p_exp_input_zero",
                "a_raw_nonzero", "a_quant_to_zero", "a_quant_to_one", "a_used_zero",
                "a_used_one", "a_raw_one", "a_changed", "a_exp_oor", "a_exp_rounded",
                "a_exp_input_zero", "a_raw_zero"]
    keys_float = ["gap_min", "gap_sum", "gap_max", "s_max_abs_diff"]
    stats_i = {k: np.zeros((2, ncf, nc), dtype=np.int64) for k in keys_int}
    stats_f = {k: np.zeros((2, ncf, nc), dtype=np.float64) for k in keys_float}
    gap_vals = [[[[] for _ in range(nc)] for _ in range(ncf)] for _ in range(2)]  # per (exp,cfg,case)
    for e, mode in enumerate(S.EXP_MODES):
        for i, cfg in enumerate(cfgs):
            for j in range(nc):
                q, k, v = a[j]
                det = M.attention4a(q.astype(np.int64), k.astype(np.int64), v.astype(np.int64),
                                    cfg, mode, roms, detail=True)
                oS = ref_S[j]
                nS = det["S"]
                o_max = oS.max(axis=1)
                n_max = nS.max(axis=1)
                o_mask = oS == o_max[:, None]
                n_mask = nS == n_max[:, None]
                o_size = o_mask.sum(axis=1)
                n_size = n_mask.sum(axis=1)
                o_unique = o_size == 1
                o_idx = oS.argmax(axis=1)
                displaced = o_unique & (~n_mask[np.arange(16), o_idx])
                u2t = o_unique & (n_size > 1)
                changed_set = np.any(o_mask != n_mask, axis=1)
                second = np.partition(oS, -2, axis=1)[:, -2]
                gap_raw = o_max - second
                gaps = gap_raw[o_unique]
                if gaps.size:
                    stats_i["gap_unique_count"][e, i, j] = int(gaps.size)
                    stats_f["gap_min"][e, i, j] = float(gaps.min())
                    stats_f["gap_sum"][e, i, j] = float(gaps.sum())
                    stats_f["gap_max"][e, i, j] = float(gaps.max())
                    gap_vals[e][i][j] = gaps.astype(np.float64)
                s_diff = nS.astype(np.int64) - oS.astype(np.int64)
                stats_i["s_changed"][e, i, j] = int(np.count_nonzero(s_diff))
                stats_f["s_max_abs_diff"][e, i, j] = float(np.abs(s_diff).max())
                flips = 0
                if stats_i["s_changed"][e, i, j]:
                    for x1 in range(16):
                        for x2 in range(x1 + 1, 16):
                            so = np.sign(oS[:, x1] - oS[:, x2])
                            sn = np.sign(nS[:, x1] - nS[:, x2])
                            flips += int(np.count_nonzero((so != 0) & (sn != so)))
                stats_i["rows_orig_tie"][e, i, j] = int((o_size > 1).sum())
                stats_i["rows_new_tie"][e, i, j] = int((n_size > 1).sum())
                stats_i["orig_unique_rows"][e, i, j] = int(o_unique.sum())
                stats_i["orig_max_displaced"][e, i, j] = int(displaced.sum())
                stats_i["unique_to_tie"][e, i, j] = int(u2t.sum())
                stats_i["max_set_changed"][e, i, j] = int(changed_set.sum())
                stats_i["pair_order_flips"][e, i, j] = int(flips)
                stats_i["orig_maxset_sum"][e, i, j] = int(o_size.sum())
                stats_i["new_maxset_sum"][e, i, j] = int(n_size.sum())
                stats_i["orig_maxset_max"][e, i, j] = int(o_size.max())
                stats_i["new_maxset_max"][e, i, j] = int(n_size.max())
                # P quantization transitions: both blocks, 512 values per case
                p_raw = np.concatenate([det["P0_raw"], det["P1_raw"]], axis=1)
                p_used = np.concatenate([det["P0"], det["P1"]], axis=1)
                pnz = p_raw != 0
                stats_i["p_raw_nonzero"][e, i, j] = int(pnz.sum())
                stats_i["p_quant_to_zero"][e, i, j] = int((pnz & (p_used == 0)).sum())
                stats_i["p_exp_oor"][e, i, j] = int(det["P0_exp"]["out_of_range_zero"] + det["P1_exp"]["out_of_range_zero"])
                stats_i["p_exp_rounded"][e, i, j] = int(det["P0_exp"]["rounded_zero"] + det["P1_exp"]["rounded_zero"])
                stats_i["p_exp_input_zero"][e, i, j] = int(det["P0_exp"]["input_zero"] + det["P1_exp"]["input_zero"])
                a_raw = det["A_raw"]
                a_used = det["A"]
                anz = a_raw != 0
                stats_i["a_raw_nonzero"][e, i, j] = int(anz.sum())
                stats_i["a_quant_to_zero"][e, i, j] = int((anz & (a_used == 0)).sum())
                stats_i["a_quant_to_one"][e, i, j] = int(((a_raw != 32768) & (a_used == 32768)).sum())
                stats_i["a_used_zero"][e, i, j] = int((a_used == 0).sum())
                stats_i["a_used_one"][e, i, j] = int((a_used == 32768).sum())
                stats_i["a_raw_one"][e, i, j] = int((a_raw == 32768).sum())
                stats_i["a_raw_zero"][e, i, j] = int((a_raw == 0).sum())
                stats_i["a_changed"][e, i, j] = int(np.count_nonzero(a_raw != a_used))
                stats_i["a_exp_oor"][e, i, j] = int(det["A_exp"]["out_of_range_zero"])
                stats_i["a_exp_rounded"][e, i, j] = int(det["A_exp"]["rounded_zero"])
                stats_i["a_exp_input_zero"][e, i, j] = int(det["A_exp"]["input_zero"])
    gap_p50 = [[0.0] * ncf for _ in range(2)]
    for e in range(2):
        for i in range(ncf):
            parts_all = [gap_vals[e][i][j] for j in range(nc) if len(gap_vals[e][i][j]) > 0]
            if parts_all:
                gap_p50[e][i] = float(np.percentile(np.concatenate(parts_all), 50, method="linear"))
    header = ["exp", "mode", "config", "family", "scope", "n_cases", "n_rows",
              "rows_orig_tie", "rows_new_tie", "orig_unique_rows",
              "orig_max_displaced_count", "orig_max_displaced_rate",
              "unique_to_tie_count", "unique_to_tie_rate",
              "max_set_changed_rows", "max_set_changed_rate", "pair_order_flips",
              "orig_maxset_size_mean", "orig_maxset_size_max",
              "new_maxset_size_mean", "new_maxset_size_max",
              "orig_unique_gap_raw_min", "orig_unique_gap_raw_mean", "orig_unique_gap_raw_p50",
              "orig_unique_gap_raw_max", "orig_unique_gap_real_p50",
              "orig_unique_gap_real_mean", "orig_unique_gap_real_max",
              "s_changed_elems", "s_elems", "s_changed_rate", "s_max_abs_diff_raw", "s_max_abs_diff_real",
              "p_raw_nonzero", "p_quant_to_zero", "p_quant_to_zero_rate",
              "p_exp_out_of_range_zero", "p_exp_rounded_zero", "p_exp_input_zero",
              "a_raw_zero", "a_raw_nonzero", "a_used_zero", "a_used_one", "a_raw_one",
              "a_quant_to_zero", "a_quant_to_zero_rate", "a_quant_to_one", "a_changed",
              "a_exp_out_of_range_zero", "a_exp_rounded_zero", "a_exp_input_zero"]
    out_rows = []
    for e, mode in enumerate(S.EXP_MODES):
        for i, cfg in enumerate(cfgs):
            for sc in SUMMARY_SCOPES:
                ji = np.asarray(scopes_idx[sc], dtype=int)
                n = len(ji)
                n_rows = n * 16
                def si(k):
                    return int(stats_i[k][e, i, ji].sum())
                def sf(k):
                    return float(stats_f[k][e, i, ji].sum())
                orig_unique = si("orig_unique_rows")
                gap_sum = sf("gap_sum")
                gap_cnt = si("gap_unique_count")
                gap_min = float(stats_f["gap_min"][e, i, ji][stats_i["gap_unique_count"][e, i, ji] > 0].min()) if gap_cnt else 0.0
                gap_max = float(stats_f["gap_max"][e, i, ji].max())
                if n == nc:
                    g50 = gap_p50[e][i]
                else:
                    parts = [gap_vals[e][i][j] for j in ji if len(gap_vals[e][i][j]) > 0]
                    g50 = float(np.percentile(np.concatenate(parts), 50, method="linear")) if parts else 0.0
                pnz = si("p_raw_nonzero")
                anz = si("a_raw_nonzero")
                s_elems = n * 256
                out_rows.append([
                    e, mode, cfg["config"], S.config_family(cfg["config"]), sc, n, n_rows,
                    si("rows_orig_tie"), si("rows_new_tie"), orig_unique,
                    si("orig_max_displaced"),
                    S.fmt_f(si("orig_max_displaced") / orig_unique if orig_unique else 0.0),
                    si("unique_to_tie"),
                    S.fmt_f(si("unique_to_tie") / orig_unique if orig_unique else 0.0),
                    si("max_set_changed"),
                    S.fmt_f(si("max_set_changed") / n_rows if n_rows else 0.0),
                    si("pair_order_flips"),
                    S.fmt_f(si("orig_maxset_sum") / n_rows if n_rows else 0.0), si("orig_maxset_max"),
                    S.fmt_f(si("new_maxset_sum") / n_rows if n_rows else 0.0), si("new_maxset_max"),
                    S.fmt_f(gap_min), S.fmt_f(gap_sum / gap_cnt if gap_cnt else 0.0), S.fmt_f(g50),
                    S.fmt_f(gap_max), S.fmt_f(g50 / 65536.0),
                    S.fmt_f((gap_sum / gap_cnt if gap_cnt else 0.0) / 65536.0),
                    S.fmt_f(gap_max / 65536.0),
                    si("s_changed"), s_elems, S.fmt_f(si("s_changed") / s_elems if s_elems else 0.0),
                    S.fmt_f(float(stats_f["s_max_abs_diff"][e, i, ji].max())),
                    S.fmt_f(float(stats_f["s_max_abs_diff"][e, i, ji].max()) / 65536.0),
                    pnz, si("p_quant_to_zero"),
                    S.fmt_f(si("p_quant_to_zero") / pnz if pnz else 0.0),
                    si("p_exp_oor"), si("p_exp_rounded"), si("p_exp_input_zero"),
                    si("a_raw_zero"), anz, si("a_used_zero"), si("a_used_one"), si("a_raw_one"),
                    si("a_quant_to_zero"),
                    S.fmt_f(si("a_quant_to_zero") / anz if anz else 0.0),
                    si("a_quant_to_one"), si("a_changed"),
                    si("a_exp_oor"), si("a_exp_rounded"), si("a_exp_input_zero"),
                ])
    C.write_csv(C.REPORTS / "score_stats.csv", header, out_rows)
    # save supporting per-case arrays
    (C.RUNS / "analysis").mkdir(parents=True, exist_ok=True)
    np.savez_compressed(C.RUNS / "analysis" / "score_case_stats.npz",
                        **{f"i_{k}": v for k, v in stats_i.items()},
                        **{f"f_{k}": v for k, v in stats_f.items()})
    # independent assertions requested by taskbook
    names = [c["config"] for c in cfgs]
    v_cfgs = [n for n in names if S.config_family(n) == "V"]
    pa_cfgs = [n for n in names if S.config_family(n) in ("P", "A") or n in ("TR_P", "TR_A")]
    bad = []
    for e in range(2):
        for n in v_cfgs + pa_cfgs:
            i = names.index(n)
            if int(stats_i["s_changed"][e, i].sum()) != 0 or float(stats_f["s_max_abs_diff"][e, i].max()) != 0.0:
                bad.append((e, n))
    checks = {"V_only_S_unchanged": not any(n in v_cfgs for _, n in bad),
              "P_A_S_unchanged": not any(n in pa_cfgs for _, n in bad),
              "bad": bad,
              "row_count": len(out_rows), "elapsed_s": round(time.time() - t0, 3)}
    C.write_json(C.RUNS / "analysis" / "score_checks.json", checks)
    print(f"score_stats.csv rows={len(out_rows)} checks={checks}")
    return 0 if not bad else 1


def _tensor_values(a, j, mode, cfg, roms, ref_S_j):
    q, k, v = a[j]
    det = M.attention4a(q.astype(np.int64), k.astype(np.int64), v.astype(np.int64),
                        cfg, mode, roms, detail=True)
    return {
        "Q": q.astype(np.int64).ravel(),
        "K": k.astype(np.int64).ravel(),
        "V": v.astype(np.int64).ravel(),
        "S": det["S"].astype(np.int64).ravel(),
        "P": np.concatenate([det["P0"], det["P1"]], axis=1).astype(np.int64).ravel(),
        "A": det["A"].astype(np.int64).ravel(),
        "U": det["U"].astype(np.int64).ravel(),
        "D": det["D"].astype(np.int64).ravel(),
    }


def range_report(_args=None) -> int:
    t0 = time.time()
    cs, a, rows, cfgs, roms, o64 = S.load_data()
    ref_cfg = cfgs[0]
    assert ref_cfg["config"] == "REF"
    nc = len(cs)
    vals = {e: {t: [None] * nc for t in RANGE_TENSORS} for e in range(2)}
    for e, mode in enumerate(S.EXP_MODES):
        for j in range(nc):
            ref_S_j = _ref_score_matrix(a[j])
            tv = _tensor_values(a, j, mode, ref_cfg, roms, ref_S_j)
            for t in RANGE_TENSORS:
                vals[e][t][j] = tv[t]
    scopes_idx = S.scope_indices(cs)
    header = ["exp", "mode", "tensor", "scope", "n_values", "format", "int_bits", "frac_bits",
              "code_bits", "real_scale", "zero_count", "zero_ratio",
              "nonzero_min_code", "nonzero_min_real",
              "p10_code", "p50_code", "p90_code", "p99_code", "max_code", "mean_code",
              "p10_real", "p50_real", "p90_real", "p99_real", "max_real", "mean_real",
              "max_representable_code", "range_overflow_count", "range_overflow_ratio",
              "min_int_bits_for_max", "min_int_bits_for_p99", "min_int_bits_for_p999"]
    header += [f"overflow_count_gt_uint_I{I}_sameF" for I in RANGE_INT_COLS]
    out_rows = []
    for e, mode in enumerate(S.EXP_MODES):
        for t in RANGE_TENSORS:
            I, F = RANGE_FMT[t]
            scale = 2.0 ** (-F)
            max_code = (1 << (I + F)) - 1
            fmt = f"UQ{I}.{F}"
            for sc in SUMMARY_SCOPES:
                ji = scopes_idx[sc]
                arr = np.concatenate([vals[e][t][j] for j in ji]).astype(np.int64)
                n = int(arr.size)
                zc = int((arr == 0).sum())
                nz = arr[arr != 0]
                nmin = int(nz.min()) if nz.size else ""
                nminr = f"{nmin * scale:.15g}" if nz.size else ""
                def pct(q):
                    return float(np.percentile(arr, q, method="linear"))
                p10, p50, p90, p99 = pct(10), pct(50), pct(90), pct(99)
                mx = int(arr.max())
                mean = float(arr.mean())
                ov = int(((arr < 0) | (arr > max_code)).sum())
                def need_bits(real):
                    if real <= 0:
                        return 0
                    if real < 1:
                        return 1
                    return int(math.ceil(math.log2(real + 1e-300))) if real < 1 else int(math.floor(math.log2(real))) + 1
                # integer bits needed so that value <= 2^I - 2^-F: I = floor(log2(v))+1 works for v>=1; for v<1 ->1
                ov_cols = []
                for I2 in RANGE_INT_COLS:
                    lim = (1 << (I2 + F)) - 1
                    ov_cols.append(int((arr > lim).sum()))
                out_rows.append([
                    e, mode, t, sc, n, fmt, I, F, I + F, f"{scale:.15g}",
                    zc, S.fmt_f(zc / n if n else 0.0), nmin, nminr,
                    int(p10), int(p50), int(p90), int(p99), mx, S.fmt_f(mean),
                    f"{p10 * scale:.15g}", f"{p50 * scale:.15g}", f"{p90 * scale:.15g}",
                    f"{p99 * scale:.15g}", f"{mx * scale:.15g}", f"{mean * scale:.15g}",
                    max_code, ov, S.fmt_f(ov / n if n else 0.0),
                    need_bits(mx * scale), need_bits(p99 * scale), need_bits(pct(99.9) * scale),
                ] + ov_cols)
    C.write_csv(C.REPORTS / "range_stats.csv", header, out_rows)
    print(f"range_stats.csv rows={len(out_rows)} elapsed={time.time()-t0:.1f}s")
    return 0


def shift_report(_args=None) -> int:
    t0 = time.time()
    cs, a, rows, cfgs, roms, o64, out, site_sat, output_sat, breakdown = load_outputs()
    ref_cfg = cfgs[0]
    nc = len(cs)
    csv_rows = []
    summary = {"cases": nc, "modes": 2, "rows_total": 0, "uniform_rows": 0,
               "output_rows_equal": 0, "output_all_equal_cases": 0,
               "max_output_abs_diff_code": 0, "max_score_span_raw": 0,
               "min_shift_min": None, "min_shift_max": None}
    for e, mode in enumerate(S.EXP_MODES):
        for j, c in enumerate(cs):
            q, k, v = a[j]
            q64, k64, v64 = q.astype(np.int64), k.astype(np.int64), v.astype(np.int64)
            # exact per-column minimum over all 16 keys, shared across both key blocks
            kmin = k64.min(axis=0)  # [32]
            k_shift = k64 - kmin[None, :]
            Q_used = q64.copy()
            K_used_o = k64.copy()
            K_used_s = k_shift.copy()
            ro = M.attention4a(q64, k64, v64, ref_cfg, mode, roms, detail=True)
            rs = M.attention4a(q64, k_shift, v64, ref_cfg, mode, roms, detail=True)
            if not np.array_equal(ro["S_before"], _ref_score_matrix(a[j])):
                raise RuntimeError("REF S_before mismatch")
            diff = rs["S_before"].astype(np.int64) - ro["S_before"].astype(np.int64)
            expected = -(q64 @ kmin)  # [16], same shift for all 16 key columns
            out_diff = rs["output"].astype(np.int64) - out[e, 0, j].astype(np.int64)
            if not np.array_equal(rs["output"], out[e, 0, j]):
                summary["output_all_equal_cases"] += 0
            else:
                summary["output_all_equal_cases"] += 1
            summary["max_output_abs_diff_code"] = max(summary["max_output_abs_diff_code"],
                                                      int(np.abs(out_diff).max()))
            summary["min_shift_min"] = int(kmin.min()) if summary["min_shift_min"] is None else min(summary["min_shift_min"], int(kmin.min()))
            summary["min_shift_max"] = int(kmin.max()) if summary["min_shift_max"] is None else max(summary["min_shift_max"], int(kmin.max()))
            for r in range(16):
                row_diff = diff[r]
                span = int(row_diff.max() - row_diff.min())
                uniform = bool(np.all(row_diff == expected[r]) and span == 0)
                row_out_eq = bool(np.array_equal(rs["output"][r], out[e, 0, j, r]))
                summary["rows_total"] += 1
                summary["uniform_rows"] += int(uniform)
                summary["output_rows_equal"] += int(row_out_eq)
                summary["max_score_span_raw"] = max(summary["max_score_span_raw"], span)
                csv_rows.append([
                    e, mode, j, c["case"], c["group"], c["split"], r,
                    int(kmin.min()), int(kmin.max()), int(kmin[r % 32]),
                    int(expected[r]), int(row_diff.min()), int(row_diff.max()), span,
                    f"{expected[r] / 65536.0:.15g}", f"{float(row_diff.min()) / 65536.0:.15g}",
                    f"{float(row_diff.max()) / 65536.0:.15g}", f"{span / 65536.0:.15g}",
                    "PASS" if uniform else "FAIL", "PASS" if row_out_eq else "FAIL",
                    int(np.abs(out_diff[r]).max()),
                    "shared_column_min_across_both_blocks" if uniform else "check_failed",
                ])
    header = ["exp", "mode", "case_idx", "case", "group", "split", "row",
              "min_shift_code_min", "min_shift_code_max", "min_shift_code_rowmod",
              "expected_score_diff_raw", "score_diff_min_raw", "score_diff_max_raw",
              "score_diff_span_raw", "expected_score_diff_real", "score_diff_min_real",
              "score_diff_max_real", "score_diff_span_real", "uniform_ok",
              "row_output_equal", "row_max_abs_out_diff_code", "note"]
    C.write_csv(C.REPORTS / "shift_control.csv", header, csv_rows)
    summary["ok"] = (summary["uniform_rows"] == summary["rows_total"] and
                     summary["output_rows_equal"] == summary["rows_total"] and
                     summary["output_all_equal_cases"] == 2 * nc)
    summary["elapsed_s"] = round(time.time() - t0, 3)
    summary["note"] = ("Per-column K shift subtracts min over all 16 keys for each d=0..31, "
                       "shared across both 8-key blocks; REF model both modes; Q/V/other unchanged; "
                       "control only, not in 46 configs and no compressed cache implemented.")
    (C.RUNS / "shift").mkdir(parents=True, exist_ok=True)
    C.write_json(C.RUNS / "shift" / "shift_summary.json", summary)
    print(json.dumps(summary))
    return 0 if summary["ok"] else 1
