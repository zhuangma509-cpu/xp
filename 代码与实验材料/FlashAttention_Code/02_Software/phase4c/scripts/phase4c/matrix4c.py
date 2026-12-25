#!/usr/bin/env python3
"""Phase 4C software experiment: six configurations on old200 + frozen stress96.

Outputs per-case CSV, grouped summaries, paired win/tie/loss, independent
cross-check against the Phase 4B arrays, fresh_wide explanations, failure
counterexamples and switch-rule analysis.
"""
from __future__ import annotations

import csv
import hashlib
import json
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "model"))
import model4c as M

RESULTS = ROOT / "results"
PAIR_TOL = 1e-12

PAIRS_MAIN = [
    ("mid_vs_direct", "E4-mid", "E4-direct"),
    ("first_vs_direct", "E4-first", "E4-direct"),
    ("first_vs_mid", "E4-first", "E4-mid"),
    ("u8_vs_direct", "U8", "E4-direct"),
    ("u8_vs_mid", "U8", "E4-mid"),
    ("switch_direct_vs_direct", "Switch-direct", "E4-direct"),
    ("switch_mid_vs_mid", "Switch-mid", "E4-mid"),
    ("switch_mid_vs_switch_direct", "Switch-mid", "Switch-direct"),
]
PAIRS_VREF = [
    ("mid_vref_vs_direct_vref", "E4-mid-Vref", "E4-direct-Vref"),
    ("direct_vs_direct_vref", "E4-direct", "E4-direct-Vref"),
    ("mid_vs_mid_vref", "E4-mid", "E4-mid-Vref"),
]
CASE_FIELDS = [
    "dataset", "idx", "case", "group", "split", "stress_amp", "stress_j",
    "stress_class", "config", "selected_mode", "q_ge4096_count",
    "switch_trigger", "mae", "rmse", "max_abs", "bias",
    "maxset_changed_rows", "unique_max_displaced_rows",
    "unique_max_retained_tie_rows", "quant_tie_rows",
]


def sha_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha_file(p: Path) -> str:
    return sha_bytes(Path(p).read_bytes())


def sha_arr(a: np.ndarray) -> str:
    return sha_bytes(np.ascontiguousarray(a).tobytes())


def load_old_meta():
    meta = []
    for fn in ("cases.csv", "fresh.csv"):
        with (ROOT / "inputs" / "raw" / fn).open(encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                meta.append({
                    "dataset": "oldfresh", "idx": int(r["idx"]), "case": r["case"],
                    "group": r["group"], "split": r["split"],
                    "stress_amp": "", "stress_j": "", "stress_class": "",
                })
    assert len(meta) == 200 and [m["idx"] for m in meta] == list(range(200))
    return meta


def load_stress_meta():
    meta = []
    with (ROOT / "inputs" / "stress_meta.csv").open(encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            meta.append({
                "dataset": "stress", "idx": int(r["stress_idx"]), "case": r["case"],
                "group": r["group"], "split": r["split"],
                "stress_amp": int(r["amp"]), "stress_j": int(r["j"]),
                "stress_class": r["stress_class"],
            })
    assert len(meta) == 96
    return meta


def write_csv(path: Path, rows: list[dict], fields: list[str]):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            rr = {}
            for k in fields:
                v = r.get(k, "")
                if isinstance(v, float):
                    rr[k] = format(v, ".17g")
                else:
                    rr[k] = v
            w.writerow(rr)


def normalize(rows):
    out = []
    for r in rows:
        rr = dict(r)
        if rr.get("stress_amp") in ("", None):
            rr["stress_amp"] = ""
            rr["stress_j"] = ""
            rr["stress_class"] = ""
        out.append(rr)
    return out


def group_scopes(rows_old, rows_stress, rows_vref):
    scopes = []
    scopes.append(("old152", [r for r in rows_old if r["idx"] < 152]))
    scopes.append(("fresh48", [r for r in rows_old if r["idx"] >= 152]))
    scopes.append(("all200", rows_old))
    scopes.append(("stress_all", rows_stress))
    for amp in [8, 12, 16, 24, 32, 48, 96, 256]:
        scopes.append((f"stress_A{amp}", [r for r in rows_stress if r["stress_amp"] == amp]))
    for cls in ["normal", "near", "outlier"]:
        scopes.append((f"stress_class_{cls}", [r for r in rows_stress if r["stress_class"] == cls]))
    return scopes


def stats_for(rows):
    mae = np.array([r["mae"] for r in rows], dtype=np.float64)
    maxabs = np.array([r["max_abs"] for r in rows], dtype=np.float64)
    rmse = np.array([r["rmse"] for r in rows], dtype=np.float64)
    changed = np.array([r["maxset_changed_rows"] for r in rows], dtype=np.int64)
    displ = np.array([r["unique_max_displaced_rows"] for r in rows], dtype=np.int64)
    rettie = np.array([r["unique_max_retained_tie_rows"] for r in rows], dtype=np.int64)
    qtie = np.array([r["quant_tie_rows"] for r in rows], dtype=np.int64)
    trig = np.array([int(r["switch_trigger"]) for r in rows], dtype=np.int64)
    sel_u8 = np.array([1 if r["selected_mode"] == "U8" else 0 for r in rows], dtype=np.int64)
    return {
        "n": int(len(rows)),
        "mae_mean": float(np.mean(mae)),
        "mae_median": float(np.median(mae)),
        "mae_p95": float(np.percentile(mae, 95, method="linear")),
        "mae_max": float(np.max(mae)),
        "mae_std": float(np.std(mae)),
        "max_abs_mean": float(np.mean(maxabs)),
        "max_abs_p95": float(np.percentile(maxabs, 95, method="linear")),
        "max_abs_max": float(np.max(maxabs)),
        "rmse_mean": float(np.mean(rmse)),
        "changed_rows_mean": float(np.mean(changed)),
        "changed_rows_max": int(np.max(changed)),
        "unique_displaced_total": int(np.sum(displ)),
        "unique_displaced_mean": float(np.mean(displ)),
        "unique_retained_tie_total": int(np.sum(rettie)),
        "quant_tie_rows_total": int(np.sum(qtie)),
        "trigger_count": int(np.sum(trig)),
        "trigger_ratio": float(np.mean(trig)),
        "u8_selected_count": int(np.sum(sel_u8)),
        "u8_selected_ratio": float(np.mean(sel_u8)),
    }


def pair_stats(rows, a, b):
    ra = {r["idx"]: r for r in rows if r["config"] == a}
    rb = {r["idx"]: r for r in rows if r["config"] == b}
    common = sorted(set(ra) & set(rb))
    wins = ties = losses = 0
    deltas = []
    for i in common:
        d = ra[i]["mae"] - rb[i]["mae"]
        deltas.append(d)
        if d < -PAIR_TOL:
            wins += 1
        elif d > PAIR_TOL:
            losses += 1
        else:
            ties += 1
    dd = np.asarray(deltas, dtype=np.float64)
    return {
        "n": len(common), "wins_a": wins, "ties": ties, "losses_a": losses,
        "mean_delta_a_minus_b": float(np.mean(dd)) if len(dd) else 0.0,
        "median_delta_a_minus_b": float(np.median(dd)) if len(dd) else 0.0,
        "p95_delta_a_minus_b": float(np.percentile(dd, 95, method="linear")) if len(dd) else 0.0,
    }


def qkv_for(aux, i, cfg):
    ref = aux["ref_vals"][i]
    d = aux["direct_vals"][i]
    if cfg == "E4-direct":
        return d[0], d[1], d[2]
    if cfg == "E4-mid":
        return d[0], aux["mid_vals"][i], d[2]
    if cfg == "E4-first":
        return d[0], aux["first_vals"][i], d[2]
    if cfg == "U8":
        u = aux["u8_vals"][i]
        return u[0], u[1], u[2]
    if cfg == "Switch-direct":
        if bool(aux["switch_trigger"][i]):
            u = aux["u8_vals"][i]
            return u[0], u[1], u[2]
        return d[0], d[1], d[2]
    if cfg == "Switch-mid":
        if bool(aux["switch_trigger"][i]):
            u = aux["u8_vals"][i]
            return u[0], u[1], u[2]
        return d[0], aux["mid_vals"][i], d[2]
    if cfg == "E4-direct-Vref":
        return d[0], d[1], ref[2]
    if cfg == "E4-mid-Vref":
        return d[0], aux["mid_vals"][i], ref[2]
    raise ValueError(cfg)


def case_detail(raw, meta, aux, i, cfg, row=None, col=None):
    ref = raw[i].astype(np.float64) / 256.0
    q, k, v = qkv_for(aux, i, cfg)
    ref_out, ref_s, ref_set = M._attention(ref[0], ref[1], ref[2])
    out, s, maxset = M._attention(q, k, v)
    if row is None:
        err = np.abs(out - ref_out)
        row, col = np.unravel_index(int(np.argmax(err)), err.shape)
    row = int(row)
    if col is None:
        col = int(np.argmax(np.abs(out[row] - ref_out[row])))
    col = int(col)
    order_raw = np.argsort(-ref_s[row], kind="stable")
    order_q = np.argsort(-s[row], kind="stable")
    raw_top2 = [int(order_raw[0]), int(order_raw[1])]
    q_top2 = [int(order_q[0]), int(order_q[1])]
    raw_winners = [int(x) for x in np.flatnonzero(ref_set[row])]
    q_winners = [int(x) for x in np.flatnonzero(maxset[row])]
    raw_gap = float(ref_s[row, raw_top2[0]] - ref_s[row, raw_top2[1]])
    q_gap = float(s[row, q_top2[0]] - s[row, q_top2[1]])
    raw_v_used = ref[2]
    v_used = v
    err_val = float(out[row, col] - ref_out[row, col])
    return {
        "config": cfg, "dataset": meta["dataset"], "idx": int(meta["idx"]),
        "case": meta["case"], "group": meta["group"], "split": meta["split"],
        "stress_amp": meta.get("stress_amp", ""), "stress_class": meta.get("stress_class", ""),
        "row": row, "col": col,
        "selected_mode": ("U8" if (cfg.startswith("Switch") and bool(aux["switch_trigger"][i]))
                          else cfg.replace("Switch-", "E4-") if cfg.startswith("Switch") else cfg),
        "switch_trigger": int(bool(aux["switch_trigger"][i])),
        "raw_top2_keys": raw_top2,
        "raw_top2_scores": [float(ref_s[row, raw_top2[0]]), float(ref_s[row, raw_top2[1]])],
        "raw_gap": raw_gap, "raw_winners": raw_winners,
        "quant_top2_keys": q_top2,
        "quant_top2_scores": [float(s[row, q_top2[0]]), float(s[row, q_top2[1]])],
        "quant_gap": q_gap, "quant_winners": q_winners,
        "winner_changed": bool(not np.array_equal(ref_set[row], maxset[row])),
        "raw_v_top1": float(raw_v_used[raw_top2[0], col]),
        "raw_v_top2": float(raw_v_used[raw_top2[1], col]),
        "quant_v_top1": float(v_used[q_top2[0], col]),
        "quant_v_top2": float(v_used[q_top2[1], col]),
        "v_raw_between_top1_top2": float(raw_v_used[raw_top2[0], col] - raw_v_used[raw_top2[1], col]),
        "ref_out": float(ref_out[row, col]), "quant_out": float(out[row, col]),
        "out_error": err_val, "abs_error": float(abs(err_val)),
        "row_mae": float(np.mean(np.abs(out[row] - ref_out[row]))),
        "case_mae": float(np.mean(np.abs(out - ref_out))),
        "case_max_abs": float(np.max(np.abs(out - ref_out))),
    }


def main():
    t0 = time.time()
    RESULTS.mkdir(parents=True, exist_ok=True)
    raw_old = np.concatenate([np.load(ROOT / "inputs/raw/qkv.npy"), np.load(ROOT / "inputs/raw/fresh.npy")]).astype(np.int64)
    raw_stress = np.load(ROOT / "inputs/stress.npy").astype(np.int64)
    meta_old = load_old_meta()
    meta_stress = load_stress_meta()
    assert raw_old.shape == (200, 3, 16, 32) and raw_stress.shape == (96, 3, 16, 32)

    rows_old_all, aux_old = M.evaluate_dataset(raw_old, meta_old, M.MAIN_CONFIGS + M.VREF_CONFIGS)
    rows_stress_raw, aux_stress = M.evaluate_dataset(raw_stress, meta_stress, M.MAIN_CONFIGS)
    rows_old_all = normalize(rows_old_all)
    rows_stress = normalize(rows_stress_raw)
    rows_old = [r for r in rows_old_all if r["config"] in M.MAIN_CONFIGS]
    rows_vref = [r for r in rows_old_all if r["config"] in M.VREF_CONFIGS]
    assert len(rows_old) == 1200 and len(rows_vref) == 400 and len(rows_stress) == 576

    # Per-case CSV files.
    write_csv(RESULTS / "cases_oldfresh.csv", rows_old, CASE_FIELDS)
    write_csv(RESULTS / "cases_stress.csv", rows_stress, CASE_FIELDS)
    write_csv(RESULTS / "cases_all.csv", rows_old + rows_stress, CASE_FIELDS)
    write_csv(RESULTS / "cases_qk_vref.csv", rows_vref, CASE_FIELDS)

    # Independent vs 4B comparison.
    base_codes = np.load(ROOT / "inputs/baseline4b/results/codes.npy")
    base_mid = np.load(ROOT / "inputs/baseline4b/results/mid.npy")
    base_model = np.load(ROOT / "inputs/baseline4b/results/model.npy")
    our_model = np.stack([
        M.tile4_expected(aux_old["direct_codes"][:, 0], aux_old["direct_codes"][:, 1]),
        M.tile4_expected(aux_old["direct_codes"][:, 0], aux_old["mid_codes"]),
    ], axis=0).astype("<i8")
    with (ROOT / "inputs/baseline4b/results/matrix.csv").open(encoding="utf-8", newline="") as f:
        base_matrix = list(csv.DictReader(f))
    base_by = {(r["config"], r["case"]): r for r in base_matrix}
    metric_fields = [("E4-direct", "E4_QKV"), ("E4-direct-Vref", "E4_QK"), ("U8", "U8")]
    metric_check = {}
    for our_cfg, bcfg in metric_fields:
        maxd = {"mae": 0.0, "rmse": 0.0, "max_abs": 0.0, "bias": 0.0, "changed_rows": 0}
        nonfinite = 0
        for r in rows_old_all:
            if r["config"] != our_cfg:
                continue
            b = base_by[(bcfg, r["case"])]
            pairs = [("mae", "mae"), ("rmse", "rmse"), ("max_abs", "max_abs"),
                     ("bias", "bias"), ("changed_rows", "maxset_changed_rows")]
            for bk, rk in pairs:
                d = abs(float(b[bk]) - float(r[rk]))
                if not np.isfinite(d):
                    nonfinite += 1
                maxd[bk] = max(maxd[bk], d)
        metric_check[f"{our_cfg} vs {bcfg}"] = {"max_abs_diff": maxd, "nonfinite": nonfinite}
    model_crosscheck = {
        "note": "Phase 4C model independently encodes/decodes and evaluates; compared only after its own results exist.",
        "codes_exact_equal": bool(np.array_equal(aux_old["direct_codes"], base_codes)),
        "mid_exact_equal": bool(np.array_equal(aux_old["mid_codes"], base_mid)),
        "score_model_exact_equal": bool(np.array_equal(our_model, base_model)),
        "codes_sha256": {"independent": sha_arr(aux_old["direct_codes"]), "phase4b": sha_arr(base_codes)},
        "mid_sha256": {"independent": sha_arr(aux_old["mid_codes"]), "phase4b": sha_arr(base_mid)},
        "score_model_sha256": {"independent": sha_arr(our_model), "phase4b": sha_arr(base_model)},
        "metric_crosscheck": metric_check,
        "all_match": bool(np.array_equal(aux_old["direct_codes"], base_codes)
                          and np.array_equal(aux_old["mid_codes"], base_mid)
                          and np.array_equal(our_model, base_model)
                          and all(v["nonfinite"] == 0 and max(v["max_abs_diff"].values()) <= 1e-9
                                  for v in metric_check.values())),
    }
    (RESULTS / "model_crosscheck.json").write_text(json.dumps(model_crosscheck, indent=2) + "\n", encoding="utf-8")

    # Group summaries and paired win/tie/loss.
    scopes = group_scopes(rows_old, rows_stress, rows_vref)
    group_rows = []
    pair_rows = []
    for scope, rows in scopes:
        cfgs_here = M.MAIN_CONFIGS + (M.VREF_CONFIGS if scope in ("old152", "fresh48", "all200") else [])
        for cfg in cfgs_here:
            sub = [r for r in rows if r["config"] == cfg]
            if not sub:
                continue
            st = stats_for(sub)
            st.update({"scope": scope, "config": cfg})
            group_rows.append(st)
        pairs_here = PAIRS_MAIN + (PAIRS_VREF if scope in ("old152", "fresh48", "all200") else [])
        for pname, a, b in pairs_here:
            if not any(r["config"] == a for r in rows) or not any(r["config"] == b for r in rows):
                continue
            ps = pair_stats(rows, a, b)
            ps.update({"scope": scope, "pair": pname, "a": a, "b": b, "mae_tie_tol": PAIR_TOL})
            pair_rows.append(ps)
    group_fields = ["scope", "config", "n", "mae_mean", "mae_median", "mae_p95", "mae_max",
                    "mae_std", "max_abs_mean", "max_abs_p95", "max_abs_max", "rmse_mean",
                    "changed_rows_mean", "changed_rows_max", "unique_displaced_total",
                    "unique_displaced_mean", "unique_retained_tie_total", "quant_tie_rows_total",
                    "trigger_count", "trigger_ratio", "u8_selected_count", "u8_selected_ratio"]
    pair_fields = ["scope", "pair", "a", "b", "n", "wins_a", "ties", "losses_a",
                   "mean_delta_a_minus_b", "median_delta_a_minus_b",
                   "p95_delta_a_minus_b", "mae_tie_tol"]
    write_csv(RESULTS / "summary_groups.csv", group_rows, group_fields)
    write_csv(RESULTS / "summary_pairs.csv", pair_rows, pair_fields)

    # fresh_wide_02 row 9 and fresh_wide_04 row 7 (0-based).
    explain = {
        "note": "Rows are zero-based. Scores are decoded/accumulated values; raw scores are Q_raw*K_raw^T with real inputs raw/256.",
        "cases": [],
    }
    for case_name, row in (("fresh_wide_02", 9), ("fresh_wide_04", 7)):
        i = next(m["idx"] for m in meta_old if m["case"] == case_name)
        rec = {"case": case_name, "idx": i, "row": row, "raw_top": case_detail(raw_old, meta_old[i], aux_old, i, "E4-direct", row=row)}
        rec["configs"] = {}
        for cfg in M.MAIN_CONFIGS + M.VREF_CONFIGS:
            # pick the max-error output column of this row for that config
            ref = raw_old[i].astype(np.float64) / 256.0
            q, k, v = qkv_for(aux_old, i, cfg)
            ref_out, _, _ = M._attention(ref[0], ref[1], ref[2])
            out, s, maxset = M._attention(q, k, v)
            col = int(np.argmax(np.abs(out[row] - ref_out[row])))
            ref_s = ref[0] @ ref[1].T
            order_raw = np.argsort(-ref_s[row], kind="stable")
            order_q = np.argsort(-s[row], kind="stable")
            rec["configs"][cfg] = {
                "quant_top2_keys": [int(order_q[0]), int(order_q[1])],
                "quant_top2_scores": [float(s[row, order_q[0]]), float(s[row, order_q[1]])],
                "quant_gap": float(s[row, order_q[0]] - s[row, order_q[1]]),
                "quant_winners": [int(x) for x in np.flatnonzero(maxset[row])],
                "winner_changed": bool(not np.array_equal((ref_s[row] == ref_s[row].max()), maxset[row])),
                "max_error_col": col,
                "raw_v_top1": float(ref[2][order_raw[0], col]),
                "raw_v_top2": float(ref[2][order_raw[1], col]),
                "quant_v_top1": float(v[order_q[0], col]),
                "quant_v_top2": float(v[order_q[1], col]),
                "ref_out": float(ref_out[row, col]),
                "quant_out": float(out[row, col]),
                "out_error": float(out[row, col] - ref_out[row, col]),
                "row_max_abs_error": float(np.max(np.abs(out[row] - ref_out[row]))),
                "row_mae": float(np.mean(np.abs(out[row] - ref_out[row]))),
            }
        explain["cases"].append(rec)
    (RESULTS / "fresh_wide_explain.json").write_text(json.dumps(explain, indent=2) + "\n", encoding="utf-8")

    # Failure counterexamples per config: worst old/fresh 200 and worst stress 96.
    counter = {"note": "Worst absolute output error coordinate per config; rows/cols zero-based.", "oldfresh": {}, "stress": {}}
    for cfg in M.MAIN_CONFIGS + M.VREF_CONFIGS:
        cand = [r for r in rows_old_all if r["config"] == cfg]
        if not cand:
            continue
        wi = max(cand, key=lambda r: (r["max_abs"], r["mae"]))["idx"]
        counter["oldfresh"][cfg] = case_detail(raw_old, meta_old[wi], aux_old, wi, cfg)
    for cfg in M.MAIN_CONFIGS:
        cand = [r for r in rows_stress if r["config"] == cfg]
        wi = max(cand, key=lambda r: (r["max_abs"], r["mae"]))["idx"]
        counter["stress"][cfg] = case_detail(raw_stress, meta_stress[wi], aux_stress, wi, cfg)
    (RESULTS / "counterexamples.json").write_text(json.dumps(counter, indent=2) + "\n", encoding="utf-8")

    # Switch trigger analysis.
    def trig_summary(scopes_rows):
        d = {}
        for name, rows in scopes_rows:
            cases = {}
            for r in rows:
                if r["config"] == "Switch-direct":
                    cases[r["case"]] = (int(r["switch_trigger"]), int(r["q_ge4096_count"]))
            n = len(cases)
            t = sum(v[0] for v in cases.values())
            d[name] = {
                "cases": n, "triggered": t, "ratio": (t / n if n else 0.0),
                "triggered_cases": sorted(k for k, v in cases.items() if v[0]),
                "triggered_ratio_within_scope": (t / n if n else 0.0),
            }
        return d

    trig_scopes = [("old152", [r for r in rows_old if r["idx"] < 152]),
                   ("fresh48", [r for r in rows_old if r["idx"] >= 152]),
                   ("all200", rows_old), ("stress_all", rows_stress)]
    for amp in [8, 12, 16, 24, 32, 48, 96, 256]:
        trig_scopes.append((f"stress_A{amp}", [r for r in rows_stress if r["stress_amp"] == amp]))
    for cls in ["normal", "near", "outlier"]:
        trig_scopes.append((f"stress_class_{cls}", [r for r in rows_stress if r["stress_class"] == cls]))
    trig = trig_summary(trig_scopes)
    # Triggered vs non-triggered MAE for key configs.
    def split_stats(rows):
        out = {}
        for group_name, flag in (("triggered", 1), ("nontriggered", 0)):
            subrows = [r for r in rows if r["switch_trigger"] == flag]
            out[group_name] = {}
            for cfg in ["E4-direct", "E4-mid", "U8", "Switch-direct", "Switch-mid"]:
                ss = [r for r in subrows if r["config"] == cfg]
                if ss:
                    out[group_name][cfg] = {
                        "n": len(ss),
                        "mae_mean": float(np.mean([x["mae"] for x in ss])),
                        "mae_max": float(np.max([x["mae"] for x in ss])),
                        "mae_p95": float(np.percentile([x["mae"] for x in ss], 95, method="linear")),
                    }
        return out
    switch_info = {
        "rule": {"raw_q_ge": M.SWITCH_THRESHOLD_RAW, "element_count": 512,
                 "min_ge_count": M.SWITCH_MIN_COUNT, "note": "frozen rule tried on old data; no tuning"},
        "trigger_scopes": trig,
        "triggered_vs_nontriggered_all200": split_stats(rows_old),
        "triggered_vs_nontriggered_stress": split_stats(rows_stress),
        "potential_mode_marker": {
            "bits_per_frame": 1,
            "meaning": "1 => whole frame uses U8 path; 0 => E4-direct or E4-mid path",
            "threshold_counter_width_bits": 9,
            "threshold_compare": "512 Q raw codes >= 4096, majority threshold >= 256",
        },
        "dual_datalath_cost": {
            "formats_retained": ["U8 Q/K/V path", "E4M3FN Q/K/V path"],
            "k_paths_retained": ["direct E4 K encoder", "mid K preprocessor + signed E4 encoder", "U8 K RNE/saturate path"],
            "selection_hardware": "per-frame Q compare/count + 1-bit mode flag + output muxes; requires both datapaths to be present",
            "not_synthesized": "switch is software exploration only in 4C",
        },
    }
    (RESULTS / "switch_analysis.json").write_text(json.dumps(switch_info, indent=2) + "\n", encoding="utf-8")

    # Save summary4c.json for quick reverify / sanity.
    summary = {
        "phase": "4C",
        "elapsed_s": round(time.time() - t0, 3),
        "counts": {"oldfresh": 200, "stress": 96, "configs_oldfresh": 6, "configs_stress": 6,
                   "rows_oldfresh": len(rows_old), "rows_stress": len(rows_stress),
                   "rows_vref": len(rows_vref)},
        "freeze_sha256": sha_file(ROOT / "reports/freeze.json") if (ROOT / "reports/freeze.json").is_file() else None,
        "input_hashes": {
            "inputs/raw/qkv.npy": sha_file(ROOT / "inputs/raw/qkv.npy"),
            "inputs/raw/fresh.npy": sha_file(ROOT / "inputs/raw/fresh.npy"),
            "inputs/raw/cases.csv": sha_file(ROOT / "inputs/raw/cases.csv"),
            "inputs/raw/fresh.csv": sha_file(ROOT / "inputs/raw/fresh.csv"),
            "inputs/stress.npy": sha_file(ROOT / "inputs/stress.npy"),
            "inputs/stress_meta.csv": sha_file(ROOT / "inputs/stress_meta.csv"),
            "reports/stress_generation.json": sha_file(ROOT / "reports/stress_generation.json"),
        },
        "output_hashes": {
            "results/cases_oldfresh.csv": sha_file(RESULTS / "cases_oldfresh.csv"),
            "results/cases_stress.csv": sha_file(RESULTS / "cases_stress.csv"),
            "results/cases_all.csv": sha_file(RESULTS / "cases_all.csv"),
            "results/cases_qk_vref.csv": sha_file(RESULTS / "cases_qk_vref.csv"),
            "results/summary_groups.csv": sha_file(RESULTS / "summary_groups.csv"),
            "results/summary_pairs.csv": sha_file(RESULTS / "summary_pairs.csv"),
            "results/fresh_wide_explain.json": sha_file(RESULTS / "fresh_wide_explain.json"),
            "results/counterexamples.json": sha_file(RESULTS / "counterexamples.json"),
            "results/switch_analysis.json": sha_file(RESULTS / "switch_analysis.json"),
            "results/model_crosscheck.json": sha_file(RESULTS / "model_crosscheck.json"),
        },
        "model_crosscheck_all_match": model_crosscheck["all_match"],
        "all_matches_4b": model_crosscheck["all_match"],
    }
    (RESULTS / "summary4c.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "elapsed_s": summary["elapsed_s"], "all_matches_4b": summary["all_matches_4b"],
        "groups": len(group_rows), "pairs": len(pair_rows),
        "codes_equal": model_crosscheck["codes_exact_equal"],
        "mid_equal": model_crosscheck["mid_exact_equal"],
        "model_equal": model_crosscheck["score_model_exact_equal"],
    }, indent=2))
    return 0 if model_crosscheck["all_match"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
