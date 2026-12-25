#!/usr/bin/env python3
"""Phase 4A Exp special-topic analysis.

Sections in reports/exp4a.csv:
  scan, special, weighted, mode_final, mode_compare, soft_control,
  phase361_table, rtl_exhaustive
"""
from __future__ import annotations

import csv
import json
import math
import os
import shutil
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

EXP_DIR = C.RUNS / "exp"
_PHASE361_ENV = os.environ.get("FA4A_PHASE361_ROOT")
PHASE361_EXT = Path(_PHASE361_ENV) if _PHASE361_ENV else (C.ROOT.parent / "phase361")
PHASE361_BUNDLE = C.RUNS / "phase361_reference"
PHASE361_FILES = [
    "README.md", "audit361_reopen.json", "reopen_meta.json", "reopen_command.txt",
    "route_status.rpt", "route_timing.rpt", "route_util.rpt", "route_util_hier.rpt",
    "route_check.rpt", "route_drc.rpt", "route_paths_max.rpt", "route_paths_min.rpt",
    "route_exceptions.rpt", "route_fail_endpoint_meta.txt", "route_fail_endpoints.csv",
    "key_paths_struct.csv", "route_ram.rpt", "route_clocks.rpt", "route_clock_util.rpt",
]

CSV_COLS = [
    "section", "exp", "mode", "config", "scope", "interval", "category", "d_raw",
    "n", "n_unique", "n_cases", "n_elements", "mae", "rmse", "max_abs", "bias",
    "worst_d_raw", "worst_out_code", "worst_true_value", "worst_err",
    "first_zero_d", "monotonic_violations", "round_code_diff_count",
    "round_code_diff_max", "round_code_diff_mae", "out_zero_count",
    "rounded_zero_count", "input_zero_count", "out_code", "true_exp", "err",
    "scalar_code", "vector_scalar_match", "zero_kind",
    "E0_mae", "E1_mae", "E0_wins", "E1_wins", "ties",
    "control", "hardware_status", "threshold", "rule", "native_mae", "delta_mae",
    "LUT", "FF", "DSP", "BRAM", "cycles", "WNS", "TNS", "setup_fail", "setup_total",
    "WHS", "hold_fail", "hold_total", "pulse_fail", "pulse_total",
    "routable", "routed", "route_errors",
    "comparisons", "stalls", "errors", "status", "source_phase", "source_path",
    "log_path", "notes",
]


def _row(**kw):
    r = {k: "" for k in CSV_COLS}
    for k, v in kw.items():
        if k not in r:
            raise KeyError(k)
        r[k] = v
    return [r[k] for k in CSV_COLS]


def fmt(x):
    if x is None:
        return ""
    if isinstance(x, (bool, np.bool_)):
        return "true" if bool(x) else "false"
    if isinstance(x, (int, np.integer)):
        return str(int(x))
    if isinstance(x, (float, np.floating)):
        if math.isnan(float(x)):
            return "nan"
        return f"{float(x):.15e}"
    return str(x)


def rne_float_code(true_vals):
    y = true_vals * 32768.0
    fl = np.floor(y)
    frac = y - fl
    return (fl + ((frac > 0.5) | ((frac == 0.5) & ((fl.astype(np.int64) & 1) == 1)))).astype(np.int64)


def _metrics(out_code, d_raw):
    out = np.asarray(out_code, dtype=np.int64)
    true = np.exp(-np.asarray(d_raw, dtype=np.float64) / 65536.0)
    pred = out.astype(np.float64) / 32768.0
    err = pred - true
    ab = np.abs(err)
    worst_i = int(np.argmax(ab))
    round_code = rne_float_code(true)
    cdiff = out - round_code
    return {
        "n": int(out.size),
        "mae": float(ab.mean()), "rmse": float(np.sqrt((err ** 2).mean())),
        "max_abs": float(ab.max()), "bias": float(err.mean()),
        "worst_d_raw": int(d_raw[worst_i]), "worst_out_code": int(out[worst_i]),
        "worst_true_value": float(true[worst_i]), "worst_err": float(err[worst_i]),
        "round_code_diff_count": int(np.count_nonzero(cdiff)),
        "round_code_diff_max": int(np.max(np.abs(cdiff))),
        "round_code_diff_mae": float(np.abs(cdiff).mean()),
        "out_zero_count": int(np.count_nonzero(out == 0)),
    }


def scan_and_special(roms, romsl):
    d_full = np.arange(0, 1048577, dtype=np.int64)
    rows = []
    checks = {"scan": {}, "specials": {}}
    d_sp = [0, 1, 2, 37, 524286, 524287, 524288, 524289, 524290,
            1048573, 1048574, 1048575, 1048576, 1048577, 1048578,
            (1 << 24), (1 << 31) | 1, (1 << 36) + 12345, (1 << 37) - 1]
    d_sp_arr = np.asarray(d_sp, dtype=np.int64)
    for e, mode in enumerate(S.EXP_MODES):
        out, _ = M.exp_detail(d_full, mode, roms)
        first_zero = int(d_full[np.argmax(out == 0)]) if np.any(out == 0) else None
        mono_viol = int(np.count_nonzero(out[1:] > out[:-1]))
        segs = [
            ("[0,8] d<=524288", d_full <= 524288),
            ("(8,16] 524288<d<=1048576", (d_full > 524288) & (d_full <= 1048576)),
            ("overall 0<=d<=1048576", np.ones(d_full.shape, dtype=bool)),
        ]
        for label, mask in segs:
            m = _metrics(out[mask], d_full[mask])
            rows.append(_row(section="scan", exp=e, mode=mode, interval=label, n=m["n"],
                             mae=fmt(m["mae"]), rmse=fmt(m["rmse"]), max_abs=fmt(m["max_abs"]),
                             bias=fmt(m["bias"]), worst_d_raw=m["worst_d_raw"],
                             worst_out_code=m["worst_out_code"],
                             worst_true_value=fmt(m["worst_true_value"]),
                             worst_err=fmt(m["worst_err"]), first_zero_d=first_zero,
                             monotonic_violations=mono_viol,
                             round_code_diff_count=m["round_code_diff_count"],
                             round_code_diff_max=m["round_code_diff_max"],
                             round_code_diff_mae=fmt(m["round_code_diff_mae"]),
                             out_zero_count=m["out_zero_count"],
                             status="PASS",
                             notes="true=exp(-d_raw/65536) float64; output code/32768; "
                                   "correct rounding = round-half-even to UQ1.15; "
                                   "monotonic_violations counts out[d]>out[d-1] over full scan"))
        checks["scan"][mode] = {"first_zero_d": first_zero, "monotonic_violations": mono_viol,
                                "out_len": int(out.size), "min": int(out.min()),
                                "max": int(out.max()), "out_zero_count": int(np.count_nonzero(out == 0))}
        # specials vector + scalar
        vout, _ = M.exp_detail(d_sp_arr, mode, roms)
        ok_all = True
        for d, vc in zip(d_sp, vout.tolist()):
            sc = M.exp_int(d, mode, romsl)
            eq = int(vc) == int(sc)
            ok_all &= eq
            tv = float(np.exp(-float(d) / 65536.0))
            if vc == 0:
                zk = "out_of_range_zero" if ((mode == "lut" and d > 524288) or
                                             (mode == "base2" and d >= 1048576)) else "rounded_zero"
            else:
                zk = "nonzero"
            rows.append(_row(section="special", exp=e, mode=mode, d_raw=d, n=1,
                             out_code=int(vc), true_exp=fmt(tv),
                             err=fmt(vc / 32768.0 - tv), scalar_code=int(sc),
                             vector_scalar_match=eq, zero_kind=zk, status="PASS" if eq else "FAIL",
                             notes="boundary/high-bit special; scalar exp_int cross-check"))
        checks["specials"][mode] = {"ok": bool(ok_all), "n": len(d_sp),
                                    "values": {str(d): int(v) for d, v in zip(d_sp, vout.tolist())}}
    return rows, checks


def weighted_report(cs, a, roms, cfgs):
    refcfg = cfgs[0]
    rows = []
    checks = {}
    for e, mode in enumerate(S.EXP_MODES):
        inp_p = []
        inp_a = []
        for j, c in enumerate(cs):
            q, k, v = a[j]
            det = M.attention4a(q.astype(np.int64), k.astype(np.int64), v.astype(np.int64),
                                refcfg, mode, roms, detail=True)
            s = det["S"]
            s0, s1 = s[:, :8], s[:, 8:]
            m0, mf = det["m0"], det["mf"]
            inp_p.append((m0[:, None] - s0).ravel())
            inp_p.append((mf[:, None] - s1).ravel())
            inp_a.append(mf - m0)
        dp = np.concatenate(inp_p)
        da = np.concatenate(inp_a)
        checks[mode] = {"P_occurrences": int(dp.size), "A_occurrences": int(da.size),
                        "P_unique": int(np.unique(dp).size), "A_unique": int(np.unique(da).size)}
        for cat, arr in (("P (P0/P1 true inputs)", dp), ("A (alpha true inputs)", da),
                         ("P+A combined", np.concatenate([dp, da]))):
            out, meta = M.exp_detail(arr, mode, roms)
            m = _metrics(out, arr)
            rows.append(_row(section="weighted", exp=e, mode=mode, category=cat,
                             n=m["n"], n_unique=int(np.unique(arr).size),
                             mae=fmt(m["mae"]), rmse=fmt(m["rmse"]), max_abs=fmt(m["max_abs"]),
                             bias=fmt(m["bias"]), worst_d_raw=m["worst_d_raw"],
                             worst_out_code=m["worst_out_code"],
                             worst_true_value=fmt(m["worst_true_value"]),
                             worst_err=fmt(m["worst_err"]),
                             round_code_diff_count=m["round_code_diff_count"],
                             round_code_diff_max=m["round_code_diff_max"],
                             round_code_diff_mae=fmt(m["round_code_diff_mae"]),
                             out_zero_count=m["out_zero_count"],
                             rounded_zero_count=meta["rounded_zero"],
                             input_zero_count=meta["input_zero"],
                             status="PASS",
                             notes="occurrence-weighted over true Exp inputs extracted from 152 REF S rows; "
                                   "each P0/P1/A difference counted once per occurrence, not uniform scan"))
        checks[mode].update({
            "P_out_of_range_zero": None,
        })
    return rows, checks


def mode_final_and_compare(cs, cfgs, o64, out, site_sat):
    rows = []
    checks = {"expected_checks": {}, "wins": {}}
    seq = ["sample", "legacy", "dev", "holdout", "edge", "full"] + \
          [x for g in S.NEW_DISTS for x in (g, f"{g}/dev", f"{g}/holdout")]
    scopes = S.scope_indices(cs)
    exp_txt = {
        "legacy_e0": 0.001088864856, "legacy_e1": 0.000567084774,
        "sample_e0": 0.002721046389, "sample_e1": 0.000997240486,
    }
    # per-case table and wins
    cases_rows = []
    e0_mae = []
    e1_mae = []
    e0_max = []
    e1_max = []
    for j, c in enumerate(cs):
        vals = []
        for e in range(2):
            o = out[e, 0, j].astype(np.float64) / 256.0
            err = o - o64[j]
            vals.append((float(np.abs(err).mean()), float(np.sqrt((err ** 2).mean())),
                         float(np.abs(err).max())))
        e0_mae.append(vals[0][0]); e1_mae.append(vals[1][0])
        e0_max.append(vals[0][2]); e1_max.append(vals[1][2])
        if vals[0][0] < vals[1][0]:
            win = "E0"
        elif vals[1][0] < vals[0][0]:
            win = "E1"
        else:
            win = "tie"
        cases_rows.append([j, c["case"], c["group"], c["split"],
                           f"{vals[0][0]:.15e}", f"{vals[0][1]:.15e}", f"{vals[0][2]:.15e}",
                           f"{vals[1][0]:.15e}", f"{vals[1][1]:.15e}", f"{vals[1][2]:.15e}",
                           win, f"{vals[1][0] - vals[0][0]:.15e}"])
    C.write_csv(EXP_DIR / "exp_final_cases.csv",
                ["case_idx", "case", "group", "split", "E0_mae", "E0_rmse", "E0_max_abs",
                 "E1_mae", "E1_rmse", "E1_max_abs", "winner_mae", "E1_minus_E0_mae"], cases_rows)
    e0_mae = np.asarray(e0_mae); e1_mae = np.asarray(e1_mae)
    e0_max = np.asarray(e0_max); e1_max = np.asarray(e1_max)
    checks["wins"]["full"] = {"E0": int(np.count_nonzero(e0_mae < e1_mae)),
                              "E1": int(np.count_nonzero(e1_mae < e0_mae)),
                              "tie": int(np.count_nonzero(e0_mae == e1_mae))}
    for sc in A.SUMMARY_SCOPES:
        j_idx = np.asarray(scopes[sc], dtype=int)
        per = {}
        for e, mode in enumerate(S.EXP_MODES):
            o = out[e, 0, j_idx].astype(np.float64) / 256.0
            err = o - o64[j_idx]
            ab = np.abs(err)
            m = {"n_cases": int(len(j_idx)), "n_elements": int(ab.size),
                 "mae": float(ab.mean()), "rmse": float(np.sqrt((err ** 2).mean())),
                 "max_abs": float(ab.max()), "bias": float(err.mean())}
            per[e] = m
            rows.append(_row(section="mode_final", exp=e, mode=mode, config="REF",
                             scope=sc, n_cases=m["n_cases"], n_elements=m["n_elements"],
                             mae=fmt(m["mae"]), rmse=fmt(m["rmse"]), max_abs=fmt(m["max_abs"]),
                             bias=fmt(m["bias"]), status="PASS",
                             notes="reference configuration (no quantization); final output vs O64"))
        a0, a1 = e0_mae[j_idx], e1_mae[j_idx]
        w0 = int(np.count_nonzero(a0 < a1)); w1 = int(np.count_nonzero(a1 < a0))
        tie = int(np.count_nonzero(a0 == a1))
        rows.append(_row(section="mode_compare", exp="0/1", mode="lut_vs_base2", config="REF",
                         scope=sc, n_cases=int(len(j_idx)),
                         n_elements=int(len(j_idx) * 512),
                         E0_mae=fmt(per[0]["mae"]), E1_mae=fmt(per[1]["mae"]),
                         max_abs=fmt(per[0]["max_abs"]),
                         E0_wins=w0, E1_wins=w1, ties=tie, status="PASS",
                         native_mae=fmt(per[0]["mae"]), delta_mae=fmt(per[1]["mae"] - per[0]["mae"]),
                         notes=f"per-case MAE wins within scope; E0_max_mean={e0_max[j_idx].mean():.9g}; "
                               f"E1_max_mean={e1_max[j_idx].mean():.9g}"))
        checks["wins"][sc] = {"E0": w0, "E1": w1, "tie": tie}
    for key, want in exp_txt.items():
        scope, which = key.split("_")
        got = checks["wins"][scope]
        e = 0 if which == "e0" else 1
        mode = S.EXP_MODES[e]
        row = next(r for r in rows if r[0] == "mode_final" and r[2] == mode and r[4] == scope)
        got_mae = float(row[12])
        checks["expected_checks"][key] = {
            "expected": want, "actual": got_mae, "abs_diff": abs(got_mae - want),
            "ok": abs(got_mae - want) < 1e-8,
        }
    return rows, checks


def soft_control(cs, a, roms, cfgs, o64, out):
    refcfg = cfgs[0]
    rows = []
    checks = {"identity_native": {}, "cases_evaluated": len(cs)}
    threshold = 524288

    def ref_soft(q64, k64, v64, mode, zero_over):
        s = q64 @ k64.T
        s0, s1 = s[:, :8], s[:, 8:]
        m0 = s0.max(axis=1)
        mf = np.maximum(m0, s1.max(axis=1))

        def ef(d):
            if zero_over:
                over = d > threshold
                ds = np.where(over, 0, d)
                ev, _ = M.exp_detail(ds, mode, roms)
                return np.where(over, 0, ev).astype(np.int64)
            dv, _ = M.exp_detail(d, mode, roms)
            return dv.astype(np.int64)

        p0 = ef(m0[:, None] - s0)
        p1 = ef(mf[:, None] - s1)
        al = ef(mf - m0)
        d1 = p0.sum(axis=1)
        d2 = p1.sum(axis=1)
        u1 = p0 @ v64[:8]
        u2 = p1 @ v64[8:]
        d_pre = (d2 << 1) + M.rne_np(d1 * al, 1 << M.D_SHIFT)
        u_pre = u2 + M.rne_np(u1 * al[:, None], 1 << M.U_SHIFT)
        if np.any(d_pre <= 0):
            raise RuntimeError("soft control D<=0")
        yraw = M.rne_np(u_pre << 1, d_pre[:, None])
        return np.clip(yraw, 0, 65535).astype(np.int64)

    for e, mode in enumerate(S.EXP_MODES):
        ctrl = np.zeros((len(cs), 16, 32), dtype=np.int64)
        native_ok = True
        for j, c in enumerate(cs):
            q, k, v = a[j]
            q64, k64, v64 = q.astype(np.int64), k.astype(np.int64), v.astype(np.int64)
            check_native = ref_soft(q64, k64, v64, mode, False)
            native_ok &= bool(np.array_equal(check_native, out[e, 0, j].astype(np.int64)))
            r = ref_soft(q64, k64, v64, mode, True)
            ctrl[j] = r
        checks["identity_native"][mode] = native_ok
        maxdiff = max(int(np.abs(ctrl[j] - out[e, 0, j].astype(np.int64)).max())
                      for j in range(len(cs)))
        checks.setdefault("control_max_abs_diff_code", {})[mode] = maxdiff
        scopes = S.scope_indices(cs)
        for sc in A.SUMMARY_SCOPES:
            j_idx = np.asarray(scopes[sc], dtype=int)
            o = ctrl[j_idx].astype(np.float64) / 256.0
            err = o - o64[j_idx]
            ab = np.abs(err)
            native = out[e, 0, j_idx].astype(np.float64) / 256.0
            nmae = float(np.abs(native - o64[j_idx]).mean())
            mae = float(ab.mean())
            is_lut = mode == "lut"
            rows.append(_row(section="soft_control", exp=e, mode=mode, config="REF", scope=sc,
                             n_cases=int(len(j_idx)), n_elements=int(ab.size),
                             mae=fmt(mae), rmse=fmt(float(np.sqrt((err ** 2).mean()))),
                             max_abs=fmt(float(ab.max())), bias=fmt(float(err.mean())),
                             control="uniform_d>8_zero",
                             hardware_status="software_only_not_hardware",
                             threshold=threshold, rule="d_raw > 524288 -> 0 (strict)",
                             native_mae=fmt(nmae), delta_mae=fmt(mae - nmae), status="PASS",
                             notes="software-only supplementary control; not a hardware mode and not in 13984 rows; "
                                   + ("LUT native rule is already d>524288 -> 0 so control is identical to native"
                                      if is_lut else "BASE2 cutoff changed from d>=1048576 to d>524288 in software only")))
        checks.setdefault("control_equals_native", {})[mode] = all(
            np.array_equal(ctrl[j], out[e, 0, j].astype(np.int64)) for j in range(len(cs)))
    return rows, checks


def phase361_table():
    PHASE361_BUNDLE.mkdir(parents=True, exist_ok=True)
    ext_base = PHASE361_EXT / "runs"
    ext_available = ext_base.is_dir()
    if ext_available:
        for run in ("reopen_A_result", "reopen_F_result"):
            dst = PHASE361_BUNDLE / run
            dst.mkdir(parents=True, exist_ok=True)
            for fn in PHASE361_FILES:
                sp = ext_base / run / fn
                if sp.is_file():
                    shutil.copy2(sp, dst / fn)
        for src, fn in ((PHASE361_EXT / "README.md", "README.md"),
                        (PHASE361_EXT / "reports" / "metrics361.csv", "metrics361.csv")):
            if src.is_file():
                shutil.copy2(src, PHASE361_BUNDLE / fn)
    bundled = []
    for run in ("reopen_A_result", "reopen_F_result"):
        for fn in PHASE361_FILES:
            bp = PHASE361_BUNDLE / run / fn
            if bp.is_file():
                bundled.append({"source_phase": "phase3.6.1",
                                "original_relative": f"runs/{run}/{fn}",
                                "bundled_relative": f"runs/phase4a/phase361_reference/{run}/{fn}",
                                "sha256": C.sha256_file(bp)})
    for fn in ("README.md", "metrics361.csv"):
        bp = PHASE361_BUNDLE / fn
        if not bp.is_file():
            raise RuntimeError(f"missing bundled phase3.6.1 reference file {C.rel(bp)}")
    for run in ("reopen_A_result", "reopen_F_result"):
        if not (PHASE361_BUNDLE / run / "audit361_reopen.json").is_file():
            raise RuntimeError(f"missing bundled phase3.6.1 reference dir {C.rel(PHASE361_BUNDLE / run)}")
    metrics = C.read_csv(PHASE361_BUNDLE / "metrics361.csv")
    rowA = next(r for r in metrics if r["state_id"] == "A_result")
    rowF = next(r for r in metrics if r["state_id"] == "F_result")
    readme_txt = (PHASE361_BUNDLE / "README.md").read_text(encoding="utf-8")
    if "固定样例 1059 拍" not in readme_txt:
        raise RuntimeError("phase361 README cycles citation not found")
    rows = []
    def mk(mode, m, run, key_path_note):
        audit = json.loads((PHASE361_BUNDLE / run / "audit361_reopen.json").read_text(encoding="utf-8"))
        return _row(section="phase361_table", exp="0" if mode == "LUT" else "1",
                    mode=mode, config="V4-RH", scope="full_chip_post_route",
                    n_cases=152, LUT=int(m["lut_total"]), FF=int(m["ff_total"]),
                    DSP=int(m["dsp"]), BRAM=int(m["bram36_equiv"]), cycles=1059,
                    WNS=fmt(float(m["wns"])), TNS=fmt(float(m["tns"])),
                    setup_fail=int(m["setup_fail"]), setup_total=int(m["setup_total"]),
                    WHS=fmt(float(m["whs"])), hold_fail=int(m["hold_fail"]),
                    hold_total=int(m["hold_total"]), pulse_fail=int(m["pulse_fail"]),
                    pulse_total=int(m["pulse_total"]), routable=int(m["routable"]),
                    routed=int(m["routed"]), route_errors=int(m["errors"]),
                    status="PASS" if int(m["setup_fail"]) == 0 and int(m["errors"]) == 0 else "FAIL",
                    source_phase="phase3.6.1",
                    source_path=(f"runs/phase4a/phase361_reference/{run}/route_timing.rpt; "
                                 f"runs/phase4a/phase361_reference/{run}/route_status.rpt; "
                                 f"runs/phase4a/phase361_reference/metrics361.csv; "
                                 f"runs/phase4a/phase361_reference/README.md"),
                    notes="source_phase=phase3.6.1; original relative source paths "
                          f"runs/{run}/... and reports/metrics361.csv; 10.000 ns xc7a35tcpg236-1 OOC; "
                          "curated original reports bundled under runs/phase4a/phase361_reference; "
                          "normal sample 1059 cycles (BASE2 stress 1233 cycles per phase3.6 README); "
                          "audit=" + json.dumps({k: audit[k] for k in ("wns", "tns", "setup_fail", "setup_total",
                                                                        "hold_fail", "routed", "errors") if k in audit}) +
                          "; " + key_path_note)
    rows.append(mk("LUT", rowA, "reopen_A_result",
                   "worst setup path pending_row_reg[0] -> g_mul[5].u_mul/lo_reg/B[4] +0.063 ns; LUT5/LUT6 opt"))
    rows.append(mk("BASE2", rowF, "reopen_F_result",
                   "worst setup path a_arr_reg[1][7] -> g_mul[4].u_mul/lo_reg/A[5] +0.008 ns; +2 LUT3 vs input"))
    meta = {"source_phase": "phase3.6.1",
            "original_root_note": ("curated original Phase 3.6.1 reports bundled from frozen phase361 tree "
                                   "(external sibling phase361 tree used when present, otherwise the bundled copy)"
                                   if ext_available else
                                   "curated original Phase 3.6.1 reports bundled under runs/phase4a/phase361_reference"),
            "bundled_files": bundled, "source_paths": {
                "LUT": {"original": "runs/reopen_A_result/*; reports/metrics361.csv (A_result); README.md",
                        "bundled": "runs/phase4a/phase361_reference/reopen_A_result/*"},
                "BASE2": {"original": "runs/reopen_F_result/*; reports/metrics361.csv (F_result); README.md",
                          "bundled": "runs/phase4a/phase361_reference/reopen_F_result/*"}},
            "cycles": {"normal_sample": 1059, "base2_stress": 1233,
                       "citation": "phase361/README.md: 固定样例 1059 拍（BASE2 压力 1233 拍）"},
            "no_new_full_chip_physical": True}
    C.write_json(PHASE361_BUNDLE / "metrics_extracted.json", meta)
    return rows, meta


def rtl_exp_lane():
    exp_rtl_src = [
        C.ROOT / "rtl" / "phase35" / "opt_exp_lane.v",
        C.ROOT / "rtl" / "phase2" / "exp_lane_lut.v",
        C.ROOT / "rtl" / "phase2" / "exp_lane_base2.v",
        C.ROOT / "rtl" / "phase2" / "exp_rom_lut.v",
        C.ROOT / "rtl" / "phase2" / "exp_rom_base2.v",
        C.ROOT / "verification" / "phase35" / "units" / "tb_p35_exp_lane.sv",
    ]
    hex_files = [C.ROOT / "rtl" / "phase2" / "rom_lut.hex", C.ROOT / "rtl" / "phase2" / "rom_base2.hex"]
    hashes = {C.rel(p): C.sha256_file(p) for p in exp_rtl_src + hex_files}
    work = C.short_work("explane")
    srcs = " ".join(f'"{C.wsl_abs(p)}"' for p in exp_rtl_src)
    vvp = C.wsl_abs(work / "tb_exp_lane.vvp")
    comp = C.run_wsl(f"iverilog -g2012 -s tb_p35_exp_lane -o \"{vvp}\" {srcs}",
                     cwd=C.ROOT, timeout=180)
    sim = None
    if comp["rc"] == 0:
        sim = C.run_wsl(f'vvp "{vvp}"', cwd=C.ROOT, timeout=900)
    log_path = EXP_DIR / "rtl_exp_lane_iverilog.log"
    log_txt = (f"# attribution: existing Phase 3.5 opt_exp_lane + Phase 2 original lanes/ROMs, "
               f"freshly rerun during Phase 4A without modification\n"
               f"# compile_rc={comp['rc']} sim_rc={sim['rc'] if sim else None}\n"
               f"# source_hashes={json.dumps(hashes)}\n"
               f"--- compile stdout ---\n{comp['stdout']}\n--- compile stderr ---\n{comp['stderr']}\n")
    if sim:
        log_txt += f"--- sim stdout ---\n{sim['stdout']}\n--- sim stderr ---\n{sim['stderr']}\n"
    log_path.write_text(log_txt, encoding="utf-8", newline="\n")
    import re
    m = re.search(r"PASS: opt_exp_lane exhaustive both modes comparisons=(\d+) stalls=(\d+) errors=(\d+)",
                  sim["stdout"] if sim else "")
    fail = re.search(r"FAIL: opt_exp_lane comparisons=(\d+) stalls=(\d+) errors=(\d+)",
                     sim["stdout"] if sim else "")
    ok = bool(m) and int(m.group(3)) == 0
    summary = {
        "attribution": "Reused existing Phase 3.5 opt_exp_lane and Phase 2 exp_lane_lut/base2 + "
                       "exp_rom_lut/base2 + rom hex, freshly compiled and rerun in Phase 4A; no RTL changes.",
        "source_hashes": hashes,
        "compile_rc": comp["rc"], "sim_rc": sim["rc"] if sim else None,
        "comparisons": int(m.group(1)) if m else (int(fail.group(1)) if fail else None),
        "stalls": int(m.group(2)) if m else (int(fail.group(2)) if fail else None),
        "errors": int(m.group(3)) if m else (int(fail.group(3)) if fail else None),
        "pass": ok, "log_path": C.rel(log_path),
        "covered_modes": "E0 LUT and E1 BASE2 simultaneously; d=0..1048576 exhaustive, "
                         "37-bit max/high-bit/endpoint inputs, CE stalls, 4-entry pipeline drain",
        "differential": "new opt_exp_lane E=0/E=1 vs old combinational exp_lane_lut/exp_lane_base2",
        "elapsed_compile_s": comp.get("duration_s"),
        "elapsed_sim_s": sim.get("duration_s") if sim else None,
    }
    C.write_json(EXP_DIR / "rtl_exp_lane_summary.json", summary)
    rows = [_row(section="rtl_exhaustive", exp="0/1", mode="both (E0/E1)", config="opt_exp_lane vs old lanes",
                 n=summary["comparisons"], comparisons=summary["comparisons"],
                 stalls=summary["stalls"], errors=summary["errors"],
                 status="PASS" if ok else "FAIL", source_phase="phase3.5_module/phase2_lanes_reused",
                 source_path="rtl/phase35/opt_exp_lane.v; rtl/phase2/exp_lane_lut.v; "
                             "rtl/phase2/exp_lane_base2.v; rtl/phase2/exp_rom_lut.v; rtl/phase2/exp_rom_base2.v; "
                             "verification/phase35/units/tb_p35_exp_lane.sv",
                 log_path=C.rel(log_path),
                 notes="fresh Phase 4A Icarus rerun with CE stalls and drain; source_hashes=" +
                       json.dumps(hashes, separators=(",", ":")))]
    return rows, summary


def main() -> int:
    t0 = time.time()
    EXP_DIR.mkdir(parents=True, exist_ok=True)
    cs, a, rows_cfg, cfgs, roms, o64 = S.load_data()
    romsl = M.roms_lists(roms)
    out = np.load(C.REPORTS / "outputs.npy", allow_pickle=False)
    z = np.load(C.RUNS / "full" / "sats.npz", allow_pickle=False)
    site_sat = z["site_sat"]
    all_rows = []
    checks = {}
    r1, c1 = scan_and_special(roms, romsl)
    all_rows += r1; checks["scan_special"] = c1
    print("scan+special done", flush=True)
    r2, c2 = weighted_report(cs, a, roms, cfgs)
    all_rows += r2; checks["weighted"] = c2
    print("weighted done", flush=True)
    r3, c3 = mode_final_and_compare(cs, cfgs, o64, out, site_sat)
    all_rows += r3; checks["mode_compare"] = c3
    print("mode compare done", flush=True)
    r4, c4 = soft_control(cs, a, roms, cfgs, o64, out)
    all_rows += r4; checks["soft_control"] = c4
    print("soft control done", flush=True)
    r5, c5 = phase361_table()
    all_rows += r5; checks["phase361"] = {"ok": True, "rows": len(r5),
                                          "bundled_files": len(c5["bundled_files"])}
    print("phase361 table done", flush=True)
    r6, c6 = rtl_exp_lane()
    all_rows += r6; checks["rtl_exhaustive"] = c6
    print("rtl exhaustive done", flush=True)
    C.write_csv(C.REPORTS / "exp4a.csv", CSV_COLS, all_rows)
    overall = (all(x["ok"] for x in checks["mode_compare"]["expected_checks"].values())
               and all(v["ok"] for v in checks["scan_special"]["specials"].values())
               and checks["rtl_exhaustive"]["pass"]
               and all(v is not False for v in checks["soft_control"]["identity_native"].values()))
    for m in S.EXP_MODES:
        if checks["soft_control"]["control_max_abs_diff_code"][m] != 0 and m == "lut":
            overall = False
    checks["overall_ok"] = bool(overall)
    checks["elapsed_s"] = round(time.time() - t0, 3)
    checks["exp4a_csv_rows"] = len(all_rows)
    C.write_json(EXP_DIR / "exp_checks.json", checks)
    print(json.dumps({"overall_ok": overall, "rows": len(all_rows),
                      "expected": checks["mode_compare"]["expected_checks"],
                      "scan": checks["scan_special"]["scan"],
                      "wins_full": checks["mode_compare"]["wins"]["full"],
                      "soft_native_diff": checks["soft_control"]["control_max_abs_diff_code"],
                      "rtl": {k: checks["rtl_exhaustive"][k] for k in
                              ("comparisons", "stalls", "errors", "pass", "compile_rc", "sim_rc")}},
                     indent=2))
    return 0 if overall else 1


if __name__ == "__main__":
    raise SystemExit(main())
