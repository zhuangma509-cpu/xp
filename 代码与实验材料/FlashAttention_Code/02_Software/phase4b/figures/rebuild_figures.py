#!/usr/bin/env python3
"""Rebuild the four Phase 4B figure groups from the CSV data in this folder.

Usage: python figures/rebuild_figures.py
Writes SVG and PNG next to the CSV inputs (no network, no external data)."""
from __future__ import annotations

import csv
from collections import defaultdict
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

HERE = Path(__file__).resolve().parent


def read(name):
    with open(HERE / name, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def fnum(x):
    try:
        return float(x)
    except Exception:
        return float("nan")


def save(fig, stem):
    fig.tight_layout()
    fig.savefig(HERE / f"{stem}.svg", format="svg")
    fig.savefig(HERE / f"{stem}.png", dpi=150, format="png")
    plt.close(fig)


CFG_ORDER = ["U8", "U6", "U4", "U2", "E4_Q", "E4_K", "E4_V", "E4_QK", "E4_QKV",
             "E5_Q", "E5_K", "E5_V", "E5_QK", "E5_QKV"]


def fig1():
    rows = read("fig1_quantization_error.csv")
    per = defaultdict(list)
    for r in rows:
        if r["config"] == "REF":
            continue
        per[r["config"]].append((fnum(r["mae"]), r["group"]))
    fig, axes = plt.subplots(1, 2, figsize=(14, 5.4))
    data = [[max(x[0], 1e-6) for x in per[c]] for c in CFG_ORDER]
    bp = axes[0].boxplot(data, tick_labels=CFG_ORDER, showfliers=True, patch_artist=True)
    for patch in bp["boxes"]:
        patch.set_facecolor("#9ecae1")
    axes[0].set_yscale("log")
    axes[0].set_ylabel("per-case output MAE (Float64, log scale)")
    axes[0].set_title("Per-case MAE distribution over 200 cases (14 configs)")
    axes[0].tick_params(axis="x", rotation=45)
    axes[0].grid(axis="y", alpha=0.3)

    groups = sorted({x[1] for c in CFG_ORDER for x in per[c]})
    sel = ["U8", "E4_Q", "E4_K", "E4_QK", "E4_QKV", "E5_QK"]
    width = 0.13
    x = np.arange(len(groups))
    cmap = plt.get_cmap("tab10")
    for i, c in enumerate(sel):
        vals = []
        for g in groups:
            a = [x_[0] for x_ in per[c] if x_[1] == g]
            vals.append(max(float(np.mean(a)), 1e-6) if a else np.nan)
        axes[1].bar(x + (i - (len(sel) - 1) / 2) * width, vals, width, label=c,
                    color=cmap(i % 10))
    axes[1].set_yscale("log")
    axes[1].set_xticks(x)
    axes[1].set_xticklabels(groups, rotation=30)
    axes[1].set_ylabel("group mean MAE (log scale)")
    axes[1].set_title("Mean MAE by data group (quantization error distribution)")
    axes[1].legend(fontsize=7, ncol=2)
    axes[1].grid(axis="y", alpha=0.3)
    save(fig, "fig1_quantization_error")


def fig2():
    rk = [r for r in read("fig2_ranking_change.csv")
          if r["scope"] == "all200" and r["config"] != "REF"]
    order = [r["config"] for r in rk]
    x = np.arange(len(order))
    disp = np.array([int(r["unique_max_displaced_rows"]) for r in rk])
    tie = np.array([int(r["retained_but_tie_created_rows"]) for r in rk])
    other = np.array([int(r["other_changed_rows"]) for r in rk])

    fig, axes = plt.subplots(1, 3, figsize=(16, 5.2))
    axes[0].bar(x, disp, label="unique max displaced")
    axes[0].bar(x, tie, bottom=disp, label="retained, tie created")
    axes[0].bar(x, other, bottom=disp + tie, label="original tie set changed")
    axes[0].set_xticks(x)
    axes[0].set_xticklabels(order, rotation=45)
    axes[0].set_ylabel("changed rows (of 3200 row-scores)")
    axes[0].set_title("Max-index set changes over all 200 cases")
    axes[0].legend(fontsize=7, loc="upper center", bbox_to_anchor=(0.5, -0.17), ncol=4)
    axes[0].grid(axis="y", alpha=0.3)

    m = read("fig1_quantization_error.csv")
    sel = ["U8", "U4", "E4_Q", "E4_K", "E4_QK", "E4_QKV", "E5_QK"]
    per = defaultdict(list)
    for r in m:
        if r["config"] in sel:
            per[r["config"]].append(max(fnum(r["max_abs"]), 1e-6))
    bp = axes[1].boxplot([per[c] for c in sel], tick_labels=sel, showfliers=True, patch_artist=True)
    for patch in bp["boxes"]:
        patch.set_facecolor("#fdae6b")
    axes[1].set_yscale("log")
    axes[1].set_ylabel("per-case max |output error| (log scale)")
    axes[1].set_title("Extreme output error distribution")
    axes[1].tick_params(axis="x", rotation=35)
    axes[1].grid(axis="y", alpha=0.3)

    ev = read("fig2_extreme_events.csv")
    labels = [f"{e['event']}\nrow {e['row']} col {e['col']}" for e in ev]
    raw_out = [fnum(e["ref_output"]) for e in ev]
    qout = [fnum(e["quant_output"]) for e in ev]
    raw_gap = [fnum(e["raw_gap"]) for e in ev]
    qgap = [fnum(e["quant_gap"]) for e in ev]
    xx = np.arange(len(ev))
    ax2 = axes[2]
    ax2.bar(xx - 0.18, raw_out, 0.36, label="REF output", color="#74c476")
    ax2.bar(xx + 0.18, qout, 0.36, label="E4_QK output", color="#de2d26")
    ax2.set_xticks(xx)
    ax2.set_xticklabels(labels, fontsize=7)
    ax2.set_ylabel("attention output value")
    ax2.set_title("Counterexamples: output jump & top-gap inversion")
    for i, e in enumerate(ev):
        ax2.annotate(f"gap raw {raw_gap[i]:.1f}\n-> quant {qgap[i]:.1f}\nkey {e['raw_top1_key']} -> {e['quant_top1_key']}",
                     (i, max(raw_out[i], qout[i])), xytext=(0, 8), textcoords="offset points",
                     ha="center", fontsize=6)
    ax2.set_ylim(0, max(qout + raw_out) * 1.55)
    ax2.legend(fontsize=7)
    ax2.grid(axis="y", alpha=0.3)
    save(fig, "fig2_ranking_extreme")


def fig3():
    rows = read("fig3_dot_resource_timing.csv")
    targets = [r["target"] for r in rows]
    x = np.arange(len(targets))
    lut = [fnum(r["lut"]) for r in rows]
    ff = [fnum(r["ff"]) for r in rows]
    car = [fnum(r["carry4"]) for r in rows]
    dsp = [fnum(r["dsp"]) for r in rows]
    wns = [fnum(r["wns_ns"]) for r in rows]
    whs = [fnum(r["whs_ns"]) for r in rows]

    fig, axes = plt.subplots(1, 2, figsize=(12, 5.0))
    w = 0.2
    axes[0].bar(x - 1.5 * w, np.maximum(lut, 0.5), w, label="LUT")
    axes[0].bar(x - 0.5 * w, np.maximum(ff, 0.5), w, label="FF")
    axes[0].bar(x + 0.5 * w, np.maximum(car, 0.5), w, label="CARRY4")
    axes[0].bar(x + 1.5 * w, np.maximum(dsp, 0.5), w, label="DSP")
    axes[0].set_yscale("log")
    axes[0].set_ylim(0.5, max(max(lut), max(ff), max(car)) * 3.5)
    axes[0].set_xticks(x)
    axes[0].set_xticklabels(targets)
    axes[0].set_ylabel("post-route cells / primitives (log scale)")
    axes[0].set_title("Dot unit resources (Vivado 2018.1 xc7a35tcpg236-1)")
    for i, r in enumerate(rows):
        axes[0].annotate(f"DSP {int(dsp[i])}", (i, max(lut[i], ff[i], car[i], dsp[i], 1) * 1.25),
                         ha="center", fontsize=7)
    axes[0].legend(fontsize=7, loc="upper center", bbox_to_anchor=(0.5, -0.17), ncol=4)
    axes[0].grid(axis="y", alpha=0.3)

    axes[1].bar(x - 0.18, wns, 0.36, label="WNS setup (ns)", color="#3182bd")
    axes[1].bar(x + 0.18, whs, 0.36, label="WHS hold (ns)", color="#9ecae1")
    axes[1].axhline(0, color="black", linewidth=0.8)
    axes[1].set_xticks(x)
    axes[1].set_xticklabels(targets)
    axes[1].set_ylabel("slack at 10.000 ns clock (ns)")
    axes[1].set_title("Dot unit post-route timing slack (all PASS)")
    for i, r in enumerate(rows):
        axes[1].annotate(f"{fnum(r['wns_ns']):.2f}", (i - 0.18, fnum(r['wns_ns'])),
                         ha="center", va="bottom", fontsize=7)
    axes[1].legend(fontsize=7)
    axes[1].grid(axis="y", alpha=0.3)
    save(fig, "fig3_dot_resource_timing")


def fig4():
    rows = read("fig4_array_resources.csv")
    thr = {r["target"]: r for r in read("fig4_array_throughput.csv")}
    labels = [r["target"] + (" (" + r["stage"].replace("synth_place_route", "full") + ")" if r["target"].startswith("tile") else "") for r in rows]
    x = np.arange(len(rows))
    fig, axes = plt.subplots(1, 2, figsize=(12.5, 5.2))
    w = 0.2
    lut = [fnum(r["lut"]) for r in rows]
    ff = [fnum(r["ff"]) for r in rows]
    car = [fnum(r["carry4"]) for r in rows]
    dsp = [fnum(r["dsp"]) for r in rows]
    axes[0].bar(x - 1.5 * w, np.maximum(lut, 0.5), w, label="LUT")
    axes[0].bar(x - 0.5 * w, np.maximum(ff, 0.5), w, label="FF")
    axes[0].bar(x + 0.5 * w, np.maximum(car, 0.5), w, label="CARRY4")
    axes[0].bar(x + 1.5 * w, np.maximum(dsp, 0.5), w, label="DSP")
    axes[0].set_yscale("log")
    axes[0].set_ylim(0.5, max(max(lut), max(ff), max(car)) * 3.5)
    axes[0].set_xticks(x)
    axes[0].set_xticklabels(labels, fontsize=8)
    axes[0].set_ylabel("cells / primitives (log scale)")
    axes[0].set_title("QK array resources (PE counts shown)")
    for i, r in enumerate(rows):
        axes[0].annotate(f"PE netlist={r['pe_cells_in_netlist'] or 'NA'}\nWNS={r['wns_ns'] or 'NA'}\n{r['status']}",
                         (i, max(lut[i], ff[i], car[i], 1) * 1.2), ha="center", fontsize=6.5)
    axes[0].legend(fontsize=7, loc="upper center", bbox_to_anchor=(0.5, -0.17), ncol=4)
    axes[0].grid(axis="y", alpha=0.3)

    tlabels = list(thr.keys())
    edges = [fnum(thr[t]["total_edges_inclusive"]) for t in tlabels]
    rate = [fnum(thr[t]["scores_per_edge"]) for t in tlabels]
    xx = np.arange(len(tlabels))
    ax = axes[1]
    ax.bar(xx - 0.18, edges, 0.36, label="full-speed first->last edges (inclusive)", color="#756bb1")
    ax.set_xticks(xx)
    ax.set_xticklabels([f"{t}\nN={4 if t == 'tile4' else 8}, {thr[t]['blocks_per_full_matrix']} blocks, "
                        f"{thr[t]['scores_per_matrix']} scores" for t in tlabels], fontsize=8)
    ax.set_ylabel("edges (cycles, inclusive)")
    ax.set_title("Full 16x16 QK matrix full-speed QK phase (precoded)")
    for i, t in enumerate(tlabels):
        ax.annotate(f"first {thr[t]['first_output_cycle']} / last {thr[t]['last_output_cycle']}\n"
                    f"{rate[i]:.2f} scores/edge", (i - 0.18, edges[i]),
                    xytext=(0, 5), textcoords="offset points", ha="center", fontsize=7)
    ax.set_ylim(0, max(edges) * 1.28)
    ax2 = ax.twinx()
    ax2.plot(xx + 0.18, rate, "o-", color="#e6550d", label="scores/edge")
    ax2.set_ylabel("scores per edge")
    ax2.set_ylim(0, max(rate) * 1.35)
    lines, lbls = ax.get_legend_handles_labels()
    l2, lb2 = ax2.get_legend_handles_labels()
    ax.legend(lines + l2, lbls + lb2, fontsize=7, loc="upper right")
    ax.grid(axis="y", alpha=0.3)
    fig.subplots_adjust(bottom=0.22)
    save(fig, "fig4_array_scale_throughput")


if __name__ == "__main__":
    fig1(); fig2(); fig3(); fig4()
    print("rebuilt SVG/PNG figures 1-4")
