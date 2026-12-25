#!/usr/bin/env python3
"""Generate the five Phase 5 figures from final CSV tables and record plotted data."""
import csv
import math
import os
import textwrap
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
RES = ROOT / "results"
EVID = ROOT / "evidence"
FIGS = ROOT / "figures"
FIGS.mkdir(exist_ok=True)


def read_csv(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def fnum(x):
    try:
        return float(x)
    except Exception:
        return float("nan")


FIG_DATA = []


def rec(fig, panel, series, src, rid, xlabel, xval, ylabel, yval, qclass="", notes=""):
    FIG_DATA.append({
        "figure_id": fig, "panel_id": panel, "series": series,
        "source_csv": src, "source_row_id": rid,
        "x_label": xlabel, "x_value": "" if xval is None else xval,
        "y_label": ylabel, "y_value": "" if yval is None else yval,
        "quantity_class": qclass, "notes": notes,
        "source_id": "SRC_P5_FIGURE_DATA",
    })


def style():
    plt.rcParams.update({
        "font.size": 9, "axes.titlesize": 10, "axes.labelsize": 9,
        "legend.fontsize": 8, "xtick.labelsize": 8, "ytick.labelsize": 8,
        "figure.dpi": 150,
    })


def fig1():
    rows = read_csv(RES / "exp_comparison.csv")
    by = {r["row_id"]: r for r in rows}
    fig, axes = plt.subplots(1, 2, figsize=(11.5, 4.6))
    ax = axes[0]
    modes = ["LUT", "BASE2"]
    metrics = ["LUT", "FF", "BRAM", "DSP"]
    x = np.arange(len(metrics))
    w = 0.38
    cols = {"LUT": "#2b6cb0", "BASE2": "#dd6b20"}
    for i, m in enumerate(modes):
        r = by["PHYS_P361_A_F_" + m]
        vals = [fnum(r[k]) for k in metrics]
        bars = ax.bar(x + (i - 0.5) * w, vals, w, label=m, color=cols[m])
        for b, v in zip(bars, vals):
            ax.text(b.get_x() + b.get_width() / 2, v * 1.18, f"{int(v)}", ha="center", va="bottom", fontsize=7)
        for k, v in zip(metrics, vals):
            rec("FIG1", "A_physical_resources", m, "results/exp_comparison.csv", r["row_id"],
                k, k, "value", int(v), r.get("data_classification", "measured_physical_ooc"),
                f"WNS={r.get('WNS_ns','')} setup_fail={r.get('setup_fail','')}")
    ax.set_yscale("log")
    ax.set_ylim(1, 2.0e5)
    ax.set_xticks(x)
    ax.set_xticklabels(metrics)
    ax.set_ylabel("Count (log scale)")
    ax.set_title("A. Phase 3.6.1 A/F OOC physical resources (10 ns, PASS)")
    ax.legend(title="Exp mode", loc="upper right")

    ax = axes[1]
    acc_rows = [
        ("sample\nMAE", "ACC_MODE_FINAL_{m}_sample", "MAE"),
        ("sample\nmax abs", "ACC_MODE_FINAL_{m}_sample", "max_abs"),
        ("full152\nMAE", "ACC_MODE_FINAL_{m}_full", "MAE"),
        ("full152\nP95 per-case MAE", "ACC_P95_PER_CASE_{M}_full152", "P95_per_case_MAE"),
        ("weighted P+A\nMAE", "WEIGHTED_{M}_P_A_combined", "MAE"),
    ]
    labels = [a[0] for a in acc_rows]
    x = np.arange(len(acc_rows))
    for i, m in enumerate(modes):
        vals = []
        for label, rid_pat, col in acc_rows:
            rid = rid_pat.format(m=m, M=m)
            r = by[rid]
            v = fnum(r[col])
            vals.append(v)
            rec("FIG1", "B_quantized_accuracy", m, "results/exp_comparison.csv", rid + ":" + col,
                label, label, "error", f"{v:.9g}", r.get("data_classification", "measured_model_comparison"), col)
        bars = ax.bar(x + (i - 0.5) * w, vals, w, label=m, color=cols[m])
        for b, v in zip(bars, vals):
            ax.text(b.get_x() + b.get_width() / 2, v * 1.25, f"{v:.2e}", ha="center", va="bottom", fontsize=6)
    ax.set_yscale("log")
    ax.set_ylim(1e-4, 8e-2)
    ax.set_xticks(x)
    ax.set_xticklabels(labels)
    ax.set_ylabel("Error magnitude (log scale)")
    ax.set_title("B. Quantized Softmax modes vs unquantized REF (real data)")
    ax.legend(title="Exp mode", loc="upper right")
    fig.suptitle("Figure 1. Exp LUT vs BASE2: measured OOC resources and real Softmax error (same inputs/reference)", fontsize=11)
    fig.text(0.5, 0.012, "A: measured OOC on xc7a35tcpg236-1, both modes pass 10 ns with WNS >= 0. B: error vs unquantized REF; P95 is percentile of per-case MAE, not a per-row error; original and quantized outputs kept separate.",
             ha="center", fontsize=7)
    fig.tight_layout(rect=[0, 0.055, 1, 0.95])
    fig.savefig(FIGS / "fig1_exp_resources_accuracy.png")
    fig.savefig(FIGS / "fig1_exp_resources_accuracy.svg")
    plt.close(fig)

def fig2():
    cases = read_csv(EVID / "phase4c" / "cases_all.csv")
    diag = read_csv(RES / "4c_row_diagnostics.csv")
    bydiag = {(int(float(r["case_idx"])), int(float(r["row_idx0"])), r["config"]): r for r in diag}

    fig = plt.figure(figsize=(13, 9))
    gs = fig.add_gridspec(2, 2, height_ratios=[1, 1])
    # Panel A/B distributions: per-case MAE by dataset, configs
    configs = ["E4-direct", "E4-mid", "E4-first", "U8", "Switch-direct", "Switch-mid"]
    display = ["E4-direct", "E4-mid", "E4-first", "U8", "Switch-dir", "Switch-mid"]
    colors = ["#c53030", "#2b6cb0", "#38a169", "#805ad5", "#dd6b20", "#319795"]
    for pi, (dataset, split, title) in enumerate([
        ("oldfresh", "oldfresh", "A. Old/fresh 200 cases: per-case MAE distribution"),
        ("stress", "stress", "B. Stress 96 cases: per-case MAE distribution"),
    ]):
        ax = fig.add_subplot(gs[0, pi])
        pre = dataset + "_"
        data = []
        stats = []
        for c in configs:
            vals = [fnum(r["mae"]) for r in cases if r["dataset"] == split and r["config"] == c]
            vals = [v for v in vals if not math.isnan(v)]
            data.append(vals)
            arr = np.array(vals)
            st = (float(np.min(arr)), float(np.percentile(arr, 25)), float(np.median(arr)), float(np.percentile(arr, 75)), float(np.max(arr)), float(np.mean(arr)))
            stats.append(st)
            for nm, sv in zip(["min", "q1", "median", "q3", "max", "mean"], st):
                rec("FIG2", title[0], c, "evidence/phase4c/cases_all.csv", f"{split}:{c}:{nm}",
                    c, nm, "MAE", f"{sv:.9g}", "measured_software_4c", f"n={len(vals)}; dataset={split}")
        bp = ax.boxplot(data, patch_artist=True, showfliers=True, widths=0.55)
        for patch, col in zip(bp["boxes"], colors):
            patch.set_facecolor(col)
            patch.set_alpha(0.55)
        ax.set_yscale("log")
        ax.set_xticklabels(display, rotation=20)
        ax.set_ylabel("Per-case MAE (raw O64 units, log)")
        ax.set_title(title)
        ax.grid(axis="y", alpha=0.25)

    # Panel C: row172 winner kept but weights distorted
    ax = fig.add_subplot(gs[1, 0])
    keys = ["Key8", "Key10"]
    ref_cols = ["ref_prob_08", "ref_prob_10"]
    modes = [("REF", None, "#4a5568"), ("E4-direct", "E4-direct", "#c53030"), ("E4-mid", "E4-mid", "#2b6cb0")]
    x = np.arange(len(keys))
    w = 0.25
    for i, (label, cfg, col) in enumerate(modes):
        if cfg is None:
            r = bydiag.get((172, 7, "ref"))
            vals = [fnum(r[c]) for c in ref_cols]
        else:
            r = bydiag.get((172, 7, cfg))
            vals = [fnum(r[f"prob_{c[-2:]}"] ) for c in ref_cols]
        bars = ax.bar(x + (i - 1) * w, vals, w, label=label, color=col)
        for b, v in zip(bars, vals):
            ax.text(b.get_x() + b.get_width() / 2, min(v + 0.03, 1.04), f"{v:.4f}", ha="center", fontsize=7)
        for k, v in zip(keys, vals):
            rec("FIG2", "C_row172_fresh_wide_04_row7", label, "results/4c_row_diagnostics.csv", f"case172:row7:{cfg or 'REF'}",
                k, k, "Softmax prob", f"{v:.9g}", "measured_software_4c", "winner kept (Key8) but weights distorted")
    ax.set_xticks(x)
    ax.set_xticklabels(keys)
    ax.set_ylim(0, 1.42)
    ax.set_ylabel("Softmax probability")
    ax.set_title("C. Row172 (fresh_wide_04 row7): winner kept, weight distorted")
    ax.legend(loc="lower right")
    r172 = bydiag.get((172, 7, "E4-mid"))
    ax.text(0.02, 0.985, "REF score gap 2.0976: P(Key8)=0.8907, P(Key10)=0.1093\n"
                        "E4-direct score gap 2878; E4-mid score gap 554\n"
                        "Both keep Key8 as top1 but put ~all mass on Key8",
            transform=ax.transAxes, va="top", fontsize=7)
    # Panel D: row170 true ranking flip
    ax = fig.add_subplot(gs[1, 1])
    keys = ["Key15", "Key7"]
    cols = ["prob_15", "prob_07"]
    ref_cols = ["ref_prob_15", "ref_prob_07"]
    for i, (label, cfg, col) in enumerate(modes):
        if cfg is None:
            r = bydiag.get((170, 9, "ref"))
            vals = [fnum(r[c]) for c in ref_cols]
        else:
            r = bydiag.get((170, 9, cfg))
            vals = [fnum(r[c]) for c in cols]
        bars = ax.bar(x + (i - 1) * w, vals, w, label=label, color=col)
        for b, v in zip(bars, vals):
            ax.text(b.get_x() + b.get_width() / 2, min(v + 0.03, 1.04), f"{v:.4f}", ha="center", fontsize=7)
        for k, v in zip(keys, vals):
            rec("FIG2", "D_row170_fresh_wide_02_row9", label, "results/4c_row_diagnostics.csv", f"case170:row9:{cfg or 'REF'}",
                k, k, "Softmax prob", f"{v:.9g}", "measured_software_4c", "true ranking flip: E4-mid top1 Key7 vs REF Key15")
    ax.set_xticks(x)
    ax.set_xticklabels(keys)
    ax.set_ylim(0, 1.42)
    ax.set_ylabel("Softmax probability")
    ax.set_title("D. Row170 (fresh_wide_02 row9): true ranking flip in E4-mid")
    ax.legend(loc="lower right")
    ax.text(0.02, 0.985, "REF top1 Key15, score gap 3943.8\nE4-direct top1 Key15, gap 12536\nE4-mid top1 Key7, gap 2108 (winner flips)",
            transform=ax.transAxes, va="top", fontsize=7)
    fig.suptitle("Figure 2. Software FP8/midpoint vs stress and failure counterexamples (real Phase 4C data)", fontsize=12)
    fig.tight_layout(rect=[0, 0, 1, 0.96])
    fig.savefig(FIGS / "fig2_software_fp8_distributions_counterexamples.png")
    fig.savefig(FIGS / "fig2_software_fp8_distributions_counterexamples.svg")
    plt.close(fig)


def fig3():
    sm = read_csv(RES / "schedule_model.csv")
    arr = read_csv(RES / "array_scaling.csv")
    accru = [r for r in arr if r["experiment_type"] == "fixed_block_fixed_point_model"]
    fig, axes = plt.subplots(1, 2, figsize=(12.5, 4.6))
    ax = axes[0]
    colors = {"4": "#2b6cb0", "8": "#dd6b20"}
    markers = {"strict_serial": "o", "constrained_prefetch_pipeline": "s"}
    for s in ["4", "8"]:
        for pol, ls in [("strict_serial", "--"), ("constrained_prefetch_pipeline", "-")]:
            rows = [r for r in sm if r["s"] == s and r["policy"] == pol and r["feasible"] == "true"]
            rows.sort(key=lambda r: int(r["bandwidth_M_words_per_beat"]))
            xs = [int(r["bandwidth_M_words_per_beat"]) for r in rows]
            ys = [int(r["model_cycles"]) for r in rows]
            lbl = f"s={s}, {'strict serial' if pol=='strict_serial' else 'constrained P/C'}"
            ax.plot(xs, ys, ls + markers[pol], color=colors[s], label=lbl, alpha=0.9 if pol.startswith("constr") else 0.65)
            for r in rows:
                rec("FIG3", "A_schedule_model_vs_bandwidth", f"s{r['s']}_{pol}", "results/schedule_model.csv", r["row_id"],
                    "M (words/beat)", r["bandwidth_M_words_per_beat"], "model_cycles", r["model_cycles"], r["classification"], r["notes"])
        # annotate s16 infeasible
    ax.axhline(1059, color="black", lw=1.0, ls=":")
    ax.plot([8], [1059], marker="*", ms=11, color="black", ls="none", zorder=5,
            label="Measured s=8, M=8 baseline (T=1059, actual 128-bit)")
    ax.text(4.15, 1830, "Measured: s=8, M=8 baseline T=1059 (actual 128-bit)\nModel estimates: M=4 (64-bit), M=16 (256-bit, e.g. 1027), s=4 (e.g. 2187)",
            fontsize=6.7, bbox=dict(boxstyle="round,pad=0.3", fc="#f7fafc", ec="#cbd5e0"))
    ax.annotate("1027 (model est.)", xy=(16, 1027), xytext=(12.0, 930),
                arrowprops=dict(arrowstyle="->", lw=0.8, color="#dd6b20"),
                fontsize=7, color="#9c4221")
    ax.text(8.35, 1420, "s=16 all 6 rows INFEASIBLE:\nDSP 272 > device 90, same mapping\n(no fabricated time)", fontsize=7.5, color="#9b2c2c",
            bbox=dict(boxstyle="round", fc="#fff5f5", ec="#c53030"))
    ax.set_xticks([4, 8, 16])
    ax.set_xticklabels(["4\n(64-bit, hyp.)", "8\n(128-bit, actual)", "16\n(256-bit, hyp.)"])
    ax.set_xlabel("Interface bandwidth M (words per beat, UQ8.8)")
    ax.set_ylabel("Cycles (model; s=8 M=8 calibrated to measured)")
    ax.set_title("A. 18-row schedule model vs interface bandwidth M (s=16 infeasible)")
    ax.legend(fontsize=6.5, loc="upper right")
    ax.grid(alpha=0.25)
    ax.set_ylim(880, 2950)

    ax = axes[1]
    labels = ["s=4", "s=8", "s=16"]
    xs = np.arange(len(labels))
    w = 0.25
    peak = [int(r["peak_ideal_cycles"]) for r in accru]
    bus = [int(r["bus_lower_bound_cycles"]) for r in accru]
    proxy = [int(r["wavefront_proxy_cycles_total"]) for r in accru]
    for i, (vals, name, col) in enumerate([
        (peak, "Ideal peak MAC lower bound", "#805ad5"),
        (bus, "Bus-only lower bound (384 beats)", "#38a169"),
        (proxy, "Fixed-block wavefront proxy", "#2b6cb0"),
    ]):
        bars = ax.bar(xs + (i - 1) * w, vals, w, label=name, color=col)
        for b, v in zip(bars, vals):
            ax.text(b.get_x() + b.get_width() / 2, v + 15, str(v), ha="center", fontsize=7)
        for s, v, r in zip(labels, vals, accru):
            rec("FIG3", "B_array_scale_bounds", name, "results/array_scaling.csv", r["model_id"],
                s, s, "cycles", v, r["classification"], r.get("notes", ""))
    # measured s8 marker
    ax.plot([1], [1059], marker="*", ms=14, color="black", ls="none", label="s=8 measured full-frame T=1059")
    rec("FIG3", "B_array_scale_bounds", "s8_measured_full_frame_T", "results/cycle_accounting.csv", "V4-RH_e0p1c1_normal",
        "s=8", "s=8", "cycles", 1059, "measured_original_sim", "not comparable to wavefront proxy alone")
    ax.text(2, 700, "s=16: DSP 272 > 90\nTHEORETICAL INFEASIBLE\n(same fixed-block mapping)", ha="center", fontsize=8, color="#9b2c2c",
            bbox=dict(boxstyle="round", fc="#fff5f5", ec="#c53030"))
    ax.set_xticks(xs)
    ax.set_xticklabels(labels)
    ax.set_ylabel("Cycles")
    ax.set_title("B. Array scale: peak/bus bounds, fixed-block proxy, measured s8")
    ax.legend(fontsize=7, loc="upper right")
    ax.grid(axis="y", alpha=0.25)
    ax.set_ylim(0, 1750)
    fig.suptitle("Figure 3. Array scale x bandwidth: ideal bounds, fixed-block proxy, schedule model, and measured s=8 marker", fontsize=11)
    fig.tight_layout(rect=[0, 0, 1, 0.94])
    fig.savefig(FIGS / "fig3_array_scale_bandwidth.png")
    fig.savefig(FIGS / "fig3_array_scale_bandwidth.svg")
    plt.close(fig)


def fig4():
    ab = read_csv(RES / "schedule_ablation.csv")
    flags = read_csv(RES / "cycle_flags.csv")
    acc = read_csv(RES / "cycle_accounting.csv")
    ov = read_csv(RES / "overlap_windows.csv")
    fig = plt.figure(figsize=(13, 8.5))
    gs = fig.add_gridspec(2, 1, height_ratios=[1, 1.6])
    ax = fig.add_subplot(gs[0])
    sw = [r for r in ab if r["row_type"] == "switch_point" and r["version"] == "V4-RH" and r["exp"] == "0"]
    order = [("normal", "0", "0"), ("normal", "1", "0"), ("normal", "0", "1"), ("normal", "1", "1"),
             ("stress", "0", "0"), ("stress", "1", "0"), ("stress", "0", "1"), ("stress", "1", "1")]
    lookup = {(r["profile"], r["prefetch"], r["cross"]): r for r in sw}
    labels = ["N00\nP0C0", "N10\nP1C0", "N01\nP0C1", "N11\nP1C1",
              "S00\nP0C0", "S10\nP1C0", "S01\nP0C1", "S11\nP1C1"]
    vals = [int(lookup[k]["cycles"]) for k in order]
    cols = ["#4a5568", "#2b6cb0", "#38a169", "#c53030", "#718096", "#63b3ed", "#68d391", "#fc8181"]
    bars = ax.bar(np.arange(len(vals)), vals, color=cols)
    for b, v, k in zip(bars, vals, order):
        ax.text(b.get_x() + b.get_width() / 2, v + 8, str(v), ha="center", fontsize=8)
        rec("FIG4", "A_V4RH_switch_bar", f"{k[0]}_P{k[1]}C{k[2]}", "results/schedule_ablation.csv", lookup[k]["row_id"],
            "switch", f"P{k[1]}C{k[2]}", "cycles", v, lookup[k]["quantity_class"], k[0])
    ax.set_xticks(np.arange(len(vals)))
    ax.set_xticklabels(labels)
    ax.set_ylabel("Measured cycles")
    ax.set_title("A. V4-RH real 2x2 P/C switch ablation (E0/LUT; E1 identical cycles). Bus beats always 320R+64W=384.")
    ax.set_ylim(0, 1500)
    ax.grid(axis="y", alpha=0.25)
    ax.text(0.01, 0.96, "Normal: 1250 / 1124 / 1185 / 1059; Stress: 1325 / 1237 / 1321 / 1233\nN00 is real P=C=0 trace, not an artificial full-serial baseline",
            transform=ax.transAxes, va="top", fontsize=7)

    # Timeline
    ax = fig.add_subplot(gs[1])
    rid = "V4-RH_e0p1c1_normal"
    fr = [r for r in flags if r["run_id"] == rid]
    fr.sort(key=lambda r: int(r["cycle"]))
    n = len(fr)
    lanes = [
        ("bus_read", lambda r: int(float(r["bus_read"])) > 0, "#2b6cb0"),
        ("bus_write", lambda r: int(float(r["bus_write"])) > 0, "#38a169"),
        ("array_busy (occupy)", lambda r: int(float(r["array_busy"])) > 0, "#805ad5"),
        ("array in handshake", lambda r: int(float(r["array_in_fire"])) > 0, "#b794f4"),
        ("array row handshake", lambda r: int(float(r["array_row_fire"])) > 0, "#553c9a"),
        ("SM active", lambda r: int(float(r["sm_active"])) > 0, "#dd6b20"),
        ("VPU active", lambda r: int(float(r["vpu_active"])) > 0, "#d69e2e"),
        ("output FIFO reserved>0", lambda r: int(float(r["fifo_reserved"])) > 0, "#e53e3e"),
        ("group/final wait", lambda r: (r["state_name"].startswith("GROUP_WAIT") or r["state_name"].startswith("FINAL")) or int(float(r["group_wait_cycles"])) > 0 or r["state"] in ("s_group_wait",)),
    ]
    # use actual state numeric for wait lanes instead of possibly absent state_name text
    state_names = sorted({r["state_name"] for r in fr})
    # Build two boolean lanes for group wait and final wait from state_name matching; inspect fallback
    lanes = [
        ("bus_read", lambda r: int(float(r["bus_read"])) > 0, "#2b6cb0"),
        ("bus_write", lambda r: int(float(r["bus_write"])) > 0, "#38a169"),
        ("array_busy", lambda r: int(float(r["array_busy"])) > 0, "#805ad5"),
        ("array_in_fire", lambda r: int(float(r["array_in_fire"])) > 0, "#b794f4"),
        ("array_row_fire", lambda r: int(float(r["array_row_fire"])) > 0, "#553c9a"),
        ("SM active", lambda r: int(float(r["sm_active"])) > 0, "#dd6b20"),
        ("VPU active", lambda r: int(float(r["vpu_active"])) > 0, "#d69e2e"),
        ("FIFO reserved>0", lambda r: int(float(r["fifo_reserved"])) > 0, "#e53e3e"),
        ("GROUP_WAIT", lambda r: "GROUP_WAIT" in r["state_name"].upper(), "#718096"),
        ("FINAL_WAIT", lambda r: "FINAL" in r["state_name"].upper(), "#2d3748"),
    ]
    for li, (name, pred, col) in enumerate(lanes):
        ys = [li if pred(r) else np.nan for r in fr]
        xs = [int(r["cycle"]) for r in fr]
        ax.scatter(xs, ys, marker="|", s=60, color=col, label=name)
        cnt = sum(1 for r in fr if pred(r))
        rec("FIG4", "B_timeline_1059_cycles", name, "results/cycle_flags.csv", rid,
            "cycle", "0..1058", "active_cycles", cnt, "measured_original_sim", "separate lanes; not stacked")
    ax.set_yticks(range(len(lanes)))
    ax.set_yticklabels([x[0] for x in lanes])
    ax.set_xlim(-5, 1065)
    ax.set_ylim(-0.8, len(lanes) + 1.3)
    ax.set_xlabel("Cycle (0 = monitor start, 1058 = last cycle; T = 1059)")
    ax.set_title("B. V4-RH E0 P1C1 normal actual 1059-cycle timeline (independent lanes, no double counting)")
    ax.grid(axis="x", alpha=0.25)
    # mark key overlap windows from overlap_windows.csv
    for i, r in enumerate(ov):
        if r["row_id"] in ("OV_PREF_V0", "OV_PREF_K1", "OV_CROSS_Q1", "OV_CROSS_K0G1", "OV_OUT_WRITE_G0", "OV_OUT_WRITE_G1"):
            s = int(float(r["start_cycle"])); e = int(float(r["end_cycle"]))
            ax.axvspan(s, e, color="#38a169" if "PREF" in r["row_id"] else ("#805ad5" if "CROSS" in r["row_id"] else "#e53e3e"), alpha=0.07)
            ypos = len(lanes) + 0.4 if i % 2 == 0 else len(lanes) + 0.9
            ax.text((s + e) / 2, ypos, r["row_id"].replace("OV_", ""), ha="center", fontsize=6, rotation=0)
            rec("FIG4", "B_timeline_1059_cycles", "OVERLAP_" + r["row_id"], "results/overlap_windows.csv", r["row_id"],
                "window_start_end", f"{s}-{e}", "cycles", e - s + 1, "derived_from_measured_trace", r.get("notes", ""))
    # annotate major run blocks using critical windows
    fig.suptitle("Figure 4. V4-RH measured switch ablation and 1059-cycle E0 normal timeline/overlap", fontsize=12)
    fig.text(0.5, 0.012, "Timeline B (V4-RH E0 P1C1 normal): T=1059 cycles; cell partition A&M=230, A&!M=466, !A&M=154, !A&!M=209. Lanes overlap by design; bars are not summed.",
             ha="center", fontsize=7)
    fig.tight_layout(rect=[0, 0.035, 1, 0.95])
    fig.savefig(FIGS / "fig4_v4rh_ablation_timeline.png")
    fig.savefig(FIGS / "fig4_v4rh_ablation_timeline.svg")
    plt.close(fig)


def fig5():
    rm = read_csv(RES / "softmax_reuse_model.csv")
    by = {r["scheme_id"]: r for r in rm}
    a0 = by["A0_baseline_real"]
    a1 = by["A1_P1_array_analytical"]
    a1r = by["A1_P1_dedicated_real_reference"]
    a2 = by["A2_D_history_rescale_analytical"]
    table_rows = [
        ["A0 baseline (real)", "REAL baseline", "16384 QK+PV", "536", "536", "n/a (baseline)", "n/a", "none (baseline)", "1059 / 1233"],
        ["A1 P*1 (analytical)", "analytical (not impl.)", "256 (4 x P*1)", "60", "88", "1119 / 1147", "1 of 8", "yes (opcode, P mux, ones, 8x1 route)", "1059 / 1233"],
        ["A1 dedicated (real ref)", "REAL ref detail", "0 MAC (7-adder tree)", "0", "0", "1059", "0", "none (baseline)", "1059 / 1233"],
        ["A2 D history rescale", "analytical (not impl.)", "subset MAC; see mapping", "N/A", "N/A", "not claimed", "N/A", "yes in principle (not designed)", "1059 / 1233"],
        ["A2 all 5 operators", "analytical (not impl.)", "see CSV mapping", "N/A", "N/A", "not claimed", "N/A", "yes in principle (not designed)", "1059 / 1233"],
    ]
    headers = ["Scheme", "Classification", "Work MAC\n(per frame)", "Array proxy\ncycles", "Physical 8x8\nsens. cycles", "Worst serial\ntotal cycles", "Usable out\ncols of 8", "Interface / area constraint", "Baseline T\nnormal/stress"]
    ids_for_rows = ["A0_baseline_real", "A1_P1_array_analytical", "A1_P1_dedicated_real_reference", "A2_D_history_rescale_analytical", "A2_ALL"]
    for ri, row in enumerate(table_rows):
        rec("FIG5", "reuse_constraint_table", row[0], "results/softmax_reuse_model.csv", ids_for_rows[ri],
            "scheme", row[0], "row_values", " | ".join(row), row[1], "table source values")

    fig = plt.figure(figsize=(16, 9.0))
    fig.suptitle("Figure 5. Softmax reuse schemes: workload, cycles, and area/interface constraints (real vs theoretical separated)", fontsize=12)
    ax = fig.add_axes([0.02, 0.43, 0.96, 0.48])
    ax.axis("off")
    tbl = ax.table(cellText=table_rows, colLabels=headers, loc="center", cellLoc="left", colLoc="left",
                   colWidths=[0.145, 0.145, 0.11, 0.075, 0.09, 0.095, 0.065, 0.19, 0.085])
    tbl.auto_set_font_size(False)
    tbl.set_fontsize(8)
    for (i, j), cell in tbl.get_celld().items():
        cell.set_height(0.145)
        cell.set_text_props(wrap=True, va="center")
        if i == 0:
            cell.set_facecolor("#e2e8f0")
            cell.set_text_props(weight="bold", wrap=True)
        elif i in (1, 3):
            cell.set_facecolor("#f7fafc")
        elif i == 2:
            cell.set_facecolor("#fffaf0")
        else:
            cell.set_facecolor("#fff5f5")

    inset = fig.add_axes([0.06, 0.08, 0.40, 0.24])
    names = ["A0 real\nmeasured T", "A0 real\narray proxy", "A1 P*1\nproxy", "A1 P*1\nphys sens", "A1 dedicated\n7-adder ref"]
    vals = [1059, 536, 60, 88, 0]
    cols = ["#2d3748", "#4a5568", "#dd6b20", "#f6ad55", "#718096"]
    bars = inset.bar(range(len(vals)), vals, color=cols)
    for b, v in zip(bars, vals):
        if v > 0:
            inset.text(b.get_x() + b.get_width() / 2, v + 25, str(v), ha="center", fontsize=8)
        else:
            inset.text(b.get_x() + b.get_width() / 2, 35, "0 MAC", ha="center", fontsize=7)
    inset.set_xticks(range(len(vals)))
    inset.set_xticklabels(names, fontsize=7.5)
    inset.set_ylabel("Cycles / MAC", fontsize=8)
    inset.set_ylim(0, 1300)
    inset.set_title("Real baseline vs theoretical reuse proxies (do not add/stack)", fontsize=9)
    for name, v in zip(names, vals):
        rec("FIG5", "reuse_cycles_bar", name.replace("\n", " "), "results/softmax_reuse_model.csv" if "A1" in name else "results/cycle_accounting.csv",
            name.replace("\n", " "), "scheme", name.replace("\n", " "), "cycles_or_MAC", v,
            "measured_real_design" if "A0" in name or "dedicated" in name else "analytical_theoretical_not_implemented", "")

    note = (
        "A0 baseline (measured real design): T = 1059 normal / 1233 stress cycles; array_busy 696 cycles; "
        "16384 valid MAC/frame (8192 QK + 8192 PV); fixed 8x8 array.\n"
        "A1 P*1 (analytical only, not implemented): 256 MAC = 4 tasks x (8x8 P block x 8x1 ones); "
        "array proxy 60 cycles (k+r+c-2 abstraction); physical-readout sensitivity 88 cycles; "
        "adds 32 read beats = 4096 bits and 608 output bits; uses 1 of 8 output columns (cannot fill array); "
        "requires opcode/data-source/ones/active-region interface extension. Worst serial normal total 1119 (proxy) or 1147 (physical sensitivity).\n"
        "A1 dedicated real reference: 7-adder tree, 0 array MAC, 8 rows x 8 items; measured baseline unchanged.\n"
        "A2 (5 analytical rows): history correction / normalization multiplications could only map to the array under "
        "whole-chip sharing, width matching, and idle-window conditions; division, reciprocal, Exp and max compare are not assumed reusable; "
        "VPU remains more suitable for these non-MAC/vector steps. No third simulator and no fabricated RTL."
    )
    wrapped = "\n".join(textwrap.fill(para, width=72) for para in note.split("\n"))
    fig.text(0.50, 0.30, wrapped, ha="left", va="top", fontsize=8.2, linespacing=1.45,
             bbox=dict(boxstyle="round", fc="#f7fafc", ec="#cbd5e0"))
    fig.savefig(FIGS / "fig5_softmax_reuse_table.png")
    fig.savefig(FIGS / "fig5_softmax_reuse_table.svg")
    plt.close(fig)

def write_figure_data():
    fields = ["figure_id", "panel_id", "series", "source_csv", "source_row_id", "x_label", "x_value", "y_label", "y_value", "quantity_class", "notes", "source_id"]
    with open(RES / "figure_data.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in FIG_DATA:
            w.writerow(r)


def main():
    style()
    fig1()
    fig2()
    fig3()
    fig4()
    fig5()
    write_figure_data()
    print("figures written:", sorted(p.name for p in FIGS.glob("fig*")))
    print("figure_data rows:", len(FIG_DATA))


if __name__ == "__main__":
    main()
