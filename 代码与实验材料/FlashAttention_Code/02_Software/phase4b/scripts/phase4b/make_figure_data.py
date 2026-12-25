#!/usr/bin/env python3
"""Extract the four figure data CSVs from real report artifacts."""
from __future__ import annotations

import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIG = ROOT / "figures"
FIG.mkdir(exist_ok=True)


def read_csv(p):
    with open(p, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def write_csv(name, header, rows):
    with open(FIG / name, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=header)
        w.writeheader()
        w.writerows(rows)


def main():
    # 1. quantization error distribution per case/config (all 15 configs x 200)
    m = read_csv(ROOT / "results" / "matrix.csv")
    f1 = [{"config": r["config"], "case": r["case"], "group": r["group"], "split": r["split"],
           "mae": r["mae"], "rmse": r["rmse"], "max_abs": r["max_abs"],
           "changed_rows": r["changed_rows"]} for r in m]
    write_csv("fig1_quantization_error.csv",
              ["config", "case", "group", "split", "mae", "rmse", "max_abs", "changed_rows"], f1)

    # 2. ranking change + extreme-error events
    rk = read_csv(ROOT / "reports" / "ranking_stats.csv")
    write_csv("fig2_ranking_change.csv",
              ["scope", "config", "n_cases", "n_rows", "changed_rows",
               "unique_max_displaced_rows", "retained_but_tie_created_rows",
               "other_changed_rows", "orig_tie_rows", "candidate_tie_rows"],
              [{k: r[k] for k in ["scope", "config", "n_cases", "n_rows", "changed_rows",
                                  "unique_max_displaced_rows", "retained_but_tie_created_rows",
                                  "other_changed_rows", "orig_tie_rows", "candidate_tie_rows"]} for r in rk])
    ce = json.loads((ROOT / "reports" / "precision_counterexamples.json").read_text(encoding="utf-8"))
    events = []
    w = ce["wide_worst_row_E4_QK"]
    events.append({
        "event": "wide_worst_row_E4_QK", "case": w["case"], "row": w["zero_based_row"],
        "col": w["worst_output_col"],
        "raw_top1_key": w["raw_top4"][0]["key"], "raw_top2_key": w["raw_top4"][1]["key"],
        "quant_top1_key": w["quantized_top4"][0]["key"], "quant_top2_key": w["quantized_top4"][1]["key"],
        "raw_gap": w["raw_top1_top2_gap"], "quant_gap": w["quantized_top1_top2_gap"],
        "raw_top1_score": w["raw_top4"][0]["score"], "raw_top2_score": w["raw_top4"][1]["score"],
        "quant_top1_score": w["quantized_top4"][0]["score"], "quant_top2_score": w["quantized_top4"][1]["score"],
        "ref_output": w["ref_output_at_col"], "quant_output": w["quantized_output_at_col"],
        "output_error": w["output_error_at_col"], "row_mae": w["row_mae"],
    })
    c = ce["counterexample_new_wide_14_row10_E4_QK"]
    d = c["key1_key6_detail"]
    events.append({
        "event": "new_wide_14_row10_E4_QK", "case": c["case"], "row": c["zero_based_row"],
        "col": c["worst_output_col"],
        "raw_top1_key": 1, "raw_top2_key": 11,
        "quant_top1_key": 6, "quant_top2_key": 1,
        "raw_gap": d["raw_gap_key1_minus_key6"], "quant_gap": d["quantized_gap_key6_minus_key1"],
        "raw_top1_score": d["raw_scores"]["key1"], "raw_top2_score": d["raw_scores"]["key6"],
        "quant_top1_score": d["quantized_scores"]["key6"], "quant_top2_score": d["quantized_scores"]["key1"],
        "ref_output": d["REF_output"], "quant_output": d["quantized_output"],
        "output_error": d["output_error_at_col"], "row_mae": c["row_mae"],
    })
    write_csv("fig2_extreme_events.csv",
              ["event", "case", "row", "col", "raw_top1_key", "raw_top2_key",
               "quant_top1_key", "quant_top2_key", "raw_top1_score", "raw_top2_score",
               "quant_top1_score", "quant_top2_score", "raw_gap", "quant_gap",
               "ref_output", "quant_output", "output_error", "row_mae"], events)

    # 3. dot resources/timing (Vivado post-route rows)
    s = read_csv(ROOT / "reports" / "synth.csv")
    dot_rows = []
    for r in s:
        if r["section"] != "dot":
            continue
        dot_rows.append({k: r[k] for k in [
            "target", "label", "top", "mode", "stage", "lut", "ff", "dsp", "bram",
            "carry4", "wns_ns", "tns_ns", "whs_ns", "ths_ns", "wpws_ns",
            "route_pct", "status", "first_latency", "steady_ii", "notes"]})
    write_csv("fig3_dot_resource_timing.csv", list(dot_rows[0].keys()), dot_rows)

    # 4. array scale/throughput: synthesis rows + measured full-speed simulation edges
    arr_rows = []
    for r in s:
        if r["target"] not in ("tile4", "tile8", "tile8_full"):
            continue
        arr_rows.append({
            "target": r["target"], "label": r["label"], "top": r["top"], "stage": r["stage"],
            "status": r["status"], "array_n": r["array_n"],
            "pe_count_expected": r["pe_count_expected"], "pe_cells_in_netlist": r["pe_cells_in_netlist"],
            "lut": r["lut"], "ff": r["ff"], "dsp": r["dsp"], "bram": r["bram"],
            "carry4": r["carry4"], "wns_ns": r["wns_ns"], "whs_ns": r["whs_ns"],
            "wpws_ns": r["wpws_ns"], "route_pct": r["route_pct"],
            "first_latency": r["first_latency"], "steady_ii": r["steady_ii"],
            "notes": r["notes"]})
    # measured pace0 full 16x16 matrix runs from combo logs (tile4: 16 blocks, tile8: 4 blocks)
    meas = [
        {"target": "tile4", "blocks_per_full_matrix": 16, "input_beats_per_matrix": 512,
         "rows_per_matrix": 64, "scores_per_matrix": 256, "first_output_cycle": 35,
         "last_output_cycle": 518, "total_edges_inclusive": 519,
         "scores_per_edge": 256 / 519, "sim_evidence": "runs/combos/tile4/sample_direct_pace0, reports/xsim_combos.json"},
        {"target": "tile8", "blocks_per_full_matrix": 4, "input_beats_per_matrix": 128,
         "rows_per_matrix": 32, "scores_per_matrix": 256, "first_output_cycle": 35,
         "last_output_cycle": 138, "total_edges_inclusive": 139,
         "scores_per_edge": 256 / 139, "sim_evidence": "runs/combos/tile8/sample_direct_pace0, reports/xsim_combos.json"},
    ]
    write_csv("fig4_array_resources.csv", list(arr_rows[0].keys()), arr_rows)
    write_csv("fig4_array_throughput.csv", list(meas[0].keys()), meas)
    print("wrote fig1..4 CSVs")


if __name__ == "__main__":
    main()
