#!/usr/bin/env python3
"""Generate extra Phase 4B report data from results/matrix.csv and the
independent software model: ranking-change partition (displaced unique max vs
retained-but-tie-created), precision counterexample rows, majority benefit
tests, and reports/summary.csv."""
from __future__ import annotations

import collections
import csv
import json
import sys
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "model"))
import fp8_model as FP8
import matrix_model as MM

RAW, META = FP8.load_cases()
X = RAW.astype(np.float64) / 256.0
CASES = [r["case"] for r in META]
BYCASE = {r["case"]: i for i, r in enumerate(META)}
GROUPS = collections.defaultdict(list)
for i, r in enumerate(META):
    GROUPS[r["group"]].append(i)

# scopes mirror reports/summary4b.json keys
SCOPES = {"old152": list(range(152)), "fresh48": list(range(152, 200)), "all200": list(range(200))}
for g, idxs in GROUPS.items():
    SCOPES[f"group:{g}"] = idxs


def compute_ranking():
    cfg_list = MM.CONFIGS
    # Precompute ref and candidate attention per case
    ref = {}
    for i in range(200):
        o, ms, s = MM.attention_ref(X[i:i + 1])
        ref[i] = (o[0], ms[0], s[0])
    stats = {cfg: {i: None for i in range(200)} for cfg in cfg_list if cfg != "REF"}
    for cfg in cfg_list:
        if cfg == "REF":
            continue
        for i in range(200):
            y = MM.apply_config(X[i:i + 1], cfg)
            o, ms, s = MM.attention_ref(y)
            ms = ms[0]
            ref_ms = ref[i][1]
            disp = retained_tie = other_changed = unchanged = orig_tie = cand_tie = 0
            changed = 0
            for r in range(16):
                rs = ref_ms[r]
                qs = ms[r]
                if qs.sum() > 1:
                    cand_tie += 1
                if not np.array_equal(rs, qs):
                    changed += 1
                    if rs.sum() == 1:
                        k = int(np.where(rs)[0][0])
                        if qs[k]:
                            if qs.sum() > 1:
                                retained_tie += 1
                            else:
                                unchanged += 1
                        else:
                            disp += 1
                    else:
                        other_changed += 1
                else:
                    if rs.sum() > 1:
                        orig_tie += 1
            stats[cfg][i] = {
                "changed": changed, "displaced_unique": disp,
                "retained_but_tie": retained_tie, "other_changed": other_changed,
                "orig_tie_rows": int((ref_ms.sum(axis=1) > 1).sum()),
                "cand_tie_rows": cand_tie,
            }
    rows = []
    for scope, idxs in SCOPES.items():
        for cfg in cfg_list:
            if cfg == "REF":
                rows.append({
                    "scope": scope, "config": cfg, "n_cases": len(idxs), "n_rows": len(idxs) * 16,
                    "changed_rows": 0, "unique_max_displaced_rows": 0,
                    "retained_but_tie_created_rows": 0, "other_changed_rows": 0,
                    "orig_tie_rows": 0, "candidate_tie_rows": 0,
                })
                continue
            acc = collections.Counter()
            for i in idxs:
                for k, v in stats[cfg][i].items():
                    acc[k] += v
            rows.append({
                "scope": scope, "config": cfg, "n_cases": len(idxs), "n_rows": len(idxs) * 16,
                "changed_rows": acc["changed"],
                "unique_max_displaced_rows": acc["displaced_unique"],
                "retained_but_tie_created_rows": acc["retained_but_tie"],
                "other_changed_rows": acc["other_changed"],
                "orig_tie_rows": acc["orig_tie_rows"],
                "candidate_tie_rows": acc["cand_tie_rows"],
            })
    with open(ROOT / "reports" / "ranking_stats.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader(); w.writerows(rows)
    return rows


def row_detail(case, row, cfg="E4_QK"):
    i = BYCASE[case]
    xi = X[i:i + 1]
    y = MM.apply_config(xi, cfg)
    out, maxset, s = MM.attention_ref(y)
    ref_out, ref_set, ref_s = MM.attention_ref(xi)
    d = out[0] - ref_out[0]
    sr = ref_s[0, row]; sq = s[0, row]
    order_r = np.argsort(-sr); order_q = np.argsort(-sq)
    col = int(np.argmax(np.abs(d[row])))
    topkeys = sorted(set([int(order_q[0]), int(order_q[1]), int(order_r[0]), int(order_r[1])]))
    vvals = {str(k): {"raw_uint16": int(RAW[i, 2, k, col]), "real": float(RAW[i, 2, k, col] / 256.0)} for k in topkeys}
    return {
        "candidate": cfg, "case": case, "case_index": i, "zero_based_row": row,
        "raw_top4": [{"key": int(k), "score": float(sr[k])} for k in order_r[:4]],
        "quantized_top4": [{"key": int(k), "score": float(sq[k])} for k in order_q[:4]],
        "raw_top1_top2_gap": float(sr[order_r[0]] - sr[order_r[1]]),
        "quantized_top1_top2_gap": float(sq[order_q[0]] - sq[order_q[1]]),
        "raw_maxset": np.where(ref_set[0, row])[0].astype(int).tolist(),
        "quantized_maxset": np.where(maxset[0, row])[0].astype(int).tolist(),
        "worst_output_col": col,
        "ref_output_at_col": float(ref_out[0, row, col]),
        "quantized_output_at_col": float(out[0, row, col]),
        "output_error_at_col": float(d[row, col]),
        "row_max_abs_output_error": float(np.max(np.abs(d[row]))),
        "row_mae": float(np.mean(np.abs(d[row]))),
        "V_at_output_col_for_keys": vvals,
    }


def compute_counterexamples():
    out = {}
    out["wide_worst_row_E4_QK"] = row_detail("fresh_wide_04", 11, "E4_QK")
    out["counterexample_new_wide_14_row10_E4_QK"] = row_detail("new_wide_14", 10, "E4_QK")
    out["recheck_new_wide_14_row10_E4_K"] = row_detail("new_wide_14", 10, "E4_K")
    d = out["counterexample_new_wide_14_row10_E4_QK"]
    i = BYCASE["new_wide_14"]
    xi = X[i:i + 1]; y = MM.apply_config(xi, "E4_QK")
    out2, maxset, s = MM.attention_ref(y); ref_out, ref_set, ref_s = MM.attention_ref(xi)
    sr = ref_s[0, 10]; sq = s[0, 10]; dv = out2[0, 10] - ref_out[0, 10]
    col = int(np.argmax(np.abs(dv)))
    d["key1_key6_detail"] = {
        "raw_scores": {"key1": float(sr[1]), "key6": float(sr[6])},
        "raw_gap_key1_minus_key6": float(sr[1] - sr[6]),
        "quantized_scores": {"key1": float(sq[1]), "key6": float(sq[6])},
        "quantized_gap_key6_minus_key1": float(sq[6] - sq[1]),
        "scores_other_key11": {"raw": float(sr[11]), "quantized": float(sq[11])},
        "V_col": col,
        "V_values_at_col": {
            "key1": {"raw_uint16": int(RAW[i, 2, 1, col]), "real": float(RAW[i, 2, 1, col] / 256.0)},
            "key6": {"raw_uint16": int(RAW[i, 2, 6, col]), "real": float(RAW[i, 2, 6, col] / 256.0)},
        },
        "output_error_at_col": float(dv[col]),
        "REF_output": float(ref_out[0, 10, col]),
        "quantized_output": float(out2[0, 10, col]),
    }
    mae = collections.defaultdict(dict)
    with open(ROOT / "results" / "matrix.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            mae[r["config"]][r["case"]] = float(r["mae"])
    def test(a, b):
        wins = sum(mae[a][c] < mae[b][c] for c in CASES)
        loses = sum(mae[a][c] > mae[b][c] for c in CASES)
        ties = len(CASES) - wins - loses
        ma = float(np.mean([mae[a][c] for c in CASES]))
        mb = float(np.mean([mae[b][c] for c in CASES]))
        return {"candidate": a, "baseline": b, "candidate_lower_case_mae_count": wins,
                "candidate_higher_count": loses, "tie_count": ties,
                "candidate_mean_case_mae": ma, "baseline_mean_case_mae": mb,
                "overall_mae_worse": bool(ma > mb)}
    out["majority_tests"] = {
        "E4_QK_vs_U8": test("E4_QK", "U8"),
        "E4_Q_vs_U8": test("E4_Q", "U8"),
        "E4_QK_vs_E5_QK": test("E4_QK", "E5_QK"),
        "U4_vs_U8": test("U4", "U8"),
    }
    (ROOT / "reports" / "precision_counterexamples.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    return out


def write_summary():
    s = json.loads((ROOT / "reports" / "summary4b.json").read_text(encoding="utf-8"))
    rank = list(csv.DictReader(open(ROOT / "reports" / "ranking_stats.csv", encoding="utf-8")))
    rk = {(r["scope"], r["config"]): r for r in rank}
    header = ["scope", "config", "n_cases", "n_outputs", "mae", "rmse", "max_abs", "bias",
              "case_mae_median", "case_mae_p95", "worst_case", "worst_case_mae",
              "paired_win", "paired_tie", "paired_loss", "changed_rows_sum", "changed_rows_rate",
              "unique_max_displaced_rows", "retained_but_tie_created_rows"]
    rows = []
    for scope, cfgs in s["scopes"].items():
        for cfg, v in cfgs.items():
            w, t, l = v["paired_win_tie_loss"]
            rr = rk.get((scope, cfg), {})
            rows.append({
                "scope": scope, "config": cfg, "n_cases": v["n_cases"], "n_outputs": v["n_outputs"],
                "mae": repr(v["mae"]), "rmse": repr(v["rmse"]), "max_abs": repr(v["max_abs"]),
                "bias": repr(v["bias"]), "case_mae_median": repr(v["case_mae_median"]),
                "case_mae_p95": repr(v["case_mae_p95"]), "worst_case": v["worst_case"],
                "worst_case_mae": repr(v["worst_case_mae"]),
                "paired_win": w, "paired_tie": t, "paired_loss": l,
                "changed_rows_sum": v["changed_rows_sum"], "changed_rows_rate": repr(v["changed_rows_rate"]),
                "unique_max_displaced_rows": rr.get("unique_max_displaced_rows", ""),
                "retained_but_tie_created_rows": rr.get("retained_but_tie_created_rows", ""),
            })
    with open(ROOT / "reports" / "summary.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=header)
        w.writeheader(); w.writerows(rows)
    return rows


def main():
    compute_ranking()
    ce = compute_counterexamples()
    rows = write_summary()
    print(json.dumps({"summary_rows": len(rows),
                      "wide_worst": [ce["wide_worst_row_E4_QK"]["case"], ce["wide_worst_row_E4_QK"]["zero_based_row"]],
                      "new_wide_14_row10": ce["counterexample_new_wide_14_row10_E4_QK"]["raw_maxset"],
                      "majority_E4_QK_vs_U8": ce["majority_tests"]["E4_QK_vs_U8"]}, indent=2))


if __name__ == "__main__":
    main()
