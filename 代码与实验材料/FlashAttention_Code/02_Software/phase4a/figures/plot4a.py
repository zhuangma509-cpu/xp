#!/usr/bin/env python3
"""Rebuild all five Phase 4A figure groups from frozen reports.

Outputs: figures/data/fig{1..5}_*.csv, figures/fig{1..5}_*.svg, and .png.
All paths are relative to the project root. Every figure states dataset,
sample count, Exp mode, units, normalization and saturation rules.
"""
from __future__ import annotations

import csv
import math
import sys
from pathlib import Path

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.gridspec import GridSpec, GridSpecFromSubplotSpec

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from model.phase4a import model4a as M

REP = ROOT / "reports"
FIG = ROOT / "figures"
DATA = FIG / "data"
DATA.mkdir(parents=True, exist_ok=True)

plt.rcParams.update({
    "svg.fonttype": "none",
    "pdf.fonttype": 42,
    "font.size": 9,
    "axes.titlesize": 10,
    "axes.labelsize": 9,
    "legend.fontsize": 7.5,
    "xtick.labelsize": 8,
    "ytick.labelsize": 8,
    "axes.grid": True,
    "grid.alpha": 0.28,
    "grid.linewidth": 0.5,
    "figure.dpi": 120,
    "savefig.dpi": 180,
})


def rd_csv(path: Path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def wr_csv(path: Path, rows: list[dict], fields: list[str] | None = None):
    if fields is None:
        fields = []
        for r in rows:
            for k in r:
                if k not in fields:
                    fields.append(k)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)
    return fields


def save(fig, stem: str):
    fig.savefig(FIG / f"{stem}.svg", bbox_inches="tight")
    fig.savefig(FIG / f"{stem}.png", bbox_inches="tight")
    plt.close(fig)
    print(f"[fig] wrote {stem}.svg/.png")


def ffloat(x):
    return f"{float(x):.8g}"


# ---------------------------------------------------------------- Figure 1
def build_fig1():
    summary = rd_csv(REP / "summary4a.csv")
    matrix = rd_csv(REP / "matrix4a.csv")
    smap = {(r["scope"], r["exp"], r["mode"], r["config"]): r for r in summary}
    ref_mae = {e: float(smap[("full", str(e), ("lut" if e == 0 else "base2"), "REF")]["mae"])
               for e in (0, 1)}
    key_cases = ["sample", "max", "edge_k_lsb", "edge_sat_edge", "new_rare_00"]
    key_style = {
        "sample": ("o", "#111111", "sample"),
        "max": ("s", "#7f3b96", "max"),
        "edge_k_lsb": ("^", "#1f77b4", "edge_k_lsb"),
        "edge_sat_edge": ("D", "#d62728", "edge_sat_edge"),
        "new_rare_00": ("P", "#2ca02c", "new_rare_00"),
    }
    tensor_cfg = {"Q": ["Q6", "Q4", "Q2", "Q0"], "K": ["K6", "K4", "K2", "K0"],
                  "V": ["V6", "V4", "V2", "V0"]}
    cfg_fb = {c: int(c[1]) for cs in tensor_cfg.values() for c in cs}
    rows_out = []
    for r in matrix:
        cfg = r["config"]
        if cfg not in cfg_fb:
            continue
        tensor = cfg[0]
        exp = int(r["exp"])
        mode = "lut" if exp == 0 else "base2"
        agg = float(smap[("full", str(exp), mode, cfg)]["mae"])
        rows_out.append({
            "exp": exp, "mode": mode, "tensor": tensor, "config": cfg,
            "kept_frac_bits": cfg_fb[cfg], "dropped_frac_bits": 8 - cfg_fb[cfg],
            "format": f"UQ8.{cfg_fb[cfg]}", "case": r["case"],
            "group": r["group"], "split": r["split"],
            "case_n_elements": 512,
            "mae_real_units": ffloat(r["mae"]), "rmse": ffloat(r["rmse"]),
            "max_abs": ffloat(r["max_abs"]),
            "aggregate_full152_mae": ffloat(agg),
            "ref_full152_mae": ffloat(ref_mae[exp]),
            "is_key_sample": int(r["case"] in key_cases),
            "normalization": "output real units (code/32768); error vs O64; RNE input quantization backfilled to UQ8.8",
        })
    wr_csv(DATA / "fig1_qkv_error_data.csv", rows_out)

    rows = rd_csv(DATA / "fig1_qkv_error_data.csv")
    fig, axes = plt.subplots(2, 3, figsize=(12.2, 7.0), sharey="row")
    mode_titles = [("lut", "Exp E0: LUT (d>524288 -> 0)"), ("base2", "Exp E1: BASE2 (d>=1048576 -> 0)")]
    dropped = [2, 4, 6, 8]
    for ri, (mode, mt) in enumerate(mode_titles):
        exp = ri
        for ci, tensor in enumerate(["Q", "K", "V"]):
            ax = axes[ri, ci]
            sub = [r for r in rows if r["mode"] == mode and r["tensor"] == tensor]
            data = []
            aggs = []
            for d in dropped:
                vals = [float(r["mae_real_units"]) for r in sub if int(r["dropped_frac_bits"]) == d]
                data.append(vals)
                cfg = tensor_cfg[tensor][dropped.index(d)]
                aggs.append(float(smap[("full", str(exp), mode, cfg)]["mae"]))
            bp = ax.boxplot(data, positions=dropped, widths=1.25, patch_artist=True,
                            showfliers=True, flierprops=dict(marker=".", markersize=2.2,
                            markerfacecolor="#4c78a8", markeredgecolor="none", alpha=0.45),
                            medianprops=dict(color="#1f3b57", linewidth=1.1),
                            whiskerprops=dict(color="#555555", linewidth=0.7),
                            capprops=dict(color="#555555", linewidth=0.7))
            for patch in bp["boxes"]:
                patch.set_facecolor("#d6e6f5")
                patch.set_edgecolor("#4c78a8")
                patch.set_linewidth(0.7)
            ax.plot(dropped, aggs, "-o", color="#0b5394", lw=1.6, ms=4.5,
                    label="element-weighted aggregate MAE")
            ax.axhline(ref_mae[exp], color="#777777", ls="--", lw=0.9,
                       label="REF (no input quant) aggregate MAE")
            for kc in key_cases:
                pts = []
                for d in dropped:
                    rr = next((r for r in sub if r["case"] == kc and int(r["dropped_frac_bits"]) == d), None)
                    if rr is not None:
                        pts.append(float(rr["mae_real_units"]))
                mk, col, _ = key_style[kc]
                ax.plot(dropped, pts, ls=":", lw=0.8, color=col, alpha=0.9)
                ax.scatter(dropped, pts, marker=mk, s=18, color=col, zorder=5,
                           edgecolors="white", linewidths=0.35)
            ax.set_title(f"{tensor} input site ({tensor}6..{tensor}0, UQ8.6..UQ8.0)")
            ax.set_xlabel("Dropped fractional bits from UQ8.8 baseline")
            ax.set_xticks(dropped)
            ax.set_xlim(1.0, 9.0)
            if ci == 0:
                ax.set_ylabel("MAE in real output units (linear, starts at 0)")
            if ri == 0 and ci == 2:
                handles = [Line2D([0], [0], color="#0b5394", marker="o", lw=1.6, label="aggregate MAE (full 152)"),
                           Line2D([0], [0], color="#777777", ls="--", lw=1.0, label="REF aggregate MAE")]
                for kc in key_cases:
                    mk, col, lab = key_style[kc]
                    handles.append(Line2D([0], [0], color=col, marker=mk, ls=":", lw=0.8, ms=4, label=f"key: {lab}"))
                ax.legend(handles=handles, loc="upper left", fontsize=6.2, framealpha=0.92)
    for ci in range(3):
        axes[0, ci].text(0.99, 0.02, f"n=152 cases / 77824 elements/curve\nREF MAE={ref_mae[0]:.4g}",
                         transform=axes[0, ci].transAxes, ha="right", va="bottom", fontsize=6.4,
                         bbox=dict(fc="white", ec="#cccccc", lw=0.4, alpha=0.85))
        axes[1, ci].text(0.99, 0.02, f"n=152 cases / 77824 elements/curve\nREF MAE={ref_mae[1]:.4g}",
                         transform=axes[1, ci].transAxes, ha="right", va="bottom", fontsize=6.4,
                         bbox=dict(fc="white", ec="#cccccc", lw=0.4, alpha=0.85))
    fig.suptitle("Fig 1. Single-site Q/K/V input quantization error: faceted LUT/BASE2 modes and Q/K/V sites", y=0.99)
    fig.text(0.5, 0.005,
             "Dataset: all 152 cases (legacy 26 + dev 72 + holdout 48 + edge 6; n=77824 elements per full-set curve). "
             "Boxes: per-case MAE distribution (n=152 cases, 512 elements/case); box=quartiles, whiskers=1.5 IQR, dots=all outlier cases; no data removed or clipped. "
             "Normalization: output real units (code/32768); error vs O64. Rules: RNE at the named UQ8.F input site, narrow code backfilled to UQ8.8; "
             "saturation clamps at the site format maximum and is counted in the CSV (not shown as a curve here). Only one site is quantized per config; linear y-axis.",
             ha="center", va="bottom", fontsize=6.7, wrap=True)
    fig.tight_layout(rect=(0, 0.055, 1, 0.97))
    save(fig, "fig1_qkv_error")


# ---------------------------------------------------------------- Figure 2
def build_fig2():
    summary = rd_csv(REP / "summary4a.csv")
    configs = ["QKV0", "RANGE6", "RANGE4", "RANGE2"]
    formats = {"QKV0": "UQ8.0", "RANGE6": "UQ6.2", "RANGE4": "UQ4.4", "RANGE2": "UQ2.6"}
    rows_out = []
    for exp in (0, 1):
        mode = "lut" if exp == 0 else "base2"
        for cfg in configs:
            r = next(x for x in summary if x["scope"] == "full" and x["exp"] == str(exp)
                     and x["mode"] == mode and x["config"] == cfg)
            sq, sk, sv = int(r["sat_q"]), int(r["sat_k"]), int(r["sat_v"])
            elems_t = 152 * 512
            total_elems = 3 * elems_t
            rows_out.append({
                "exp": exp, "mode": mode, "config": cfg, "format": formats[cfg],
                "site": "QKV", "int_bits": 8 if cfg == "QKV0" else {"RANGE6": 6, "RANGE4": 4, "RANGE2": 2}[cfg],
                "frac_bits": 0 if cfg == "QKV0" else {"RANGE6": 2, "RANGE4": 4, "RANGE2": 6}[cfg],
                "scope": "full", "n_cases": int(r["n_cases"]), "n_elements": int(r["output_elems"]),
                "mae": ffloat(r["mae"]), "rmse": ffloat(r["rmse"]), "max_abs": ffloat(r["max_abs"]),
                "bias": ffloat(r["bias"]), "site_sat": int(r["site_sat"]),
                "site_sat_rate": ffloat(r["site_sat_rate"]),
                "sat_q": sq, "sat_k": sk, "sat_v": sv,
                "sat_q_ratio": ffloat(sq / elems_t), "sat_k_ratio": ffloat(sk / elems_t),
                "sat_v_ratio": ffloat(sv / elems_t),
                "sat_share_q": ffloat(sq / total_elems), "sat_share_k": ffloat(sk / total_elems),
                "sat_share_v": ffloat(sv / total_elems),
                "output_sat": int(r["output_sat"]),
                "normalization": "error in output real units vs O64; RNE/clamp; backfilled to UQ8.8",
            })
    wr_csv(DATA / "fig2_equal8_range_data.csv", rows_out)
    rows = rd_csv(DATA / "fig2_equal8_range_data.csv")
    fig, axes = plt.subplots(2, 2, figsize=(10.6, 7.2))
    x = np.arange(len(configs))
    colors = ["#4c78a8", "#f58518", "#54a24b", "#e45756"]
    for ri, (exp, mode, mtitle) in enumerate([(0, "lut", "Exp E0 LUT"), (1, "base2", "Exp E1 BASE2")]):
        ax = axes[ri, 0]
        sub = [next(r for r in rows if int(r["exp"]) == exp and r["config"] == c) for c in configs]
        maes = [float(r["mae"]) for r in sub]
        bars = ax.bar(x, maes, width=0.62, color=colors, edgecolor="#333333", lw=0.6)
        for b, v in zip(bars, maes):
            ax.text(b.get_x() + b.get_width() / 2, v * 1.02, f"{v:.3g}", ha="center", va="bottom", fontsize=7)
        ax.set_yscale("log")
        ax.set_ylabel("MAE vs O64 (real units, log10 axis; all >0)")
        ax.set_xticks(x)
        ax.set_xticklabels([f"{formats[c]}\n{c}" for c in configs])
        ax.set_title(f"Equal 8-bit total width: error ({mtitle})")
        ax2 = ax.twinx()
        maxabs = [float(r["max_abs"]) for r in sub]
        ax2.plot(x, maxabs, "D--", color="#111111", ms=5, lw=1.1, label="max_abs (right axis)")
        ax2.set_ylabel("max |error| (real units, linear)")
        ax2.grid(False)
        for xi, v in zip(x, maxabs):
            ax2.annotate(f"{v:.3g}", (xi, v), textcoords="offset points", xytext=(0, 6),
                         ha="center", fontsize=6.5, color="#111111")
        ax2.legend(loc="upper left", fontsize=6.5)
        ax.text(0.01, 0.98, f"n=152 cases, {int(sub[0]['n_elements'])} output elements",
                transform=ax.transAxes, va="top", ha="left", fontsize=6.7,
                bbox=dict(fc="white", ec="#cccccc", lw=0.4, alpha=0.9))

        axr = axes[ri, 1]
        qsh = [float(r["sat_share_q"]) * 100 for r in sub]
        ksh = [float(r["sat_share_k"]) * 100 for r in sub]
        vsh = [float(r["sat_share_v"]) * 100 for r in sub]
        axr.bar(x, qsh, width=0.62, label="Q share", color="#4c78a8", edgecolor="#333333", lw=0.5)
        axr.bar(x, ksh, width=0.62, bottom=qsh, label="K share", color="#f58518", edgecolor="#333333", lw=0.5)
        axr.bar(x, vsh, width=0.62, bottom=np.array(qsh) + np.array(ksh), label="V share",
                color="#54a24b", edgecolor="#333333", lw=0.5)
        for xi, r, tot in zip(x, sub, np.array(qsh) + np.array(ksh) + np.array(vsh)):
            axr.text(xi, tot + 0.35, f"{float(r['site_sat_rate'])*100:.2f}%\n({int(r['site_sat'])})",
                     ha="center", va="bottom", fontsize=6.6)
        axr.set_ylim(0, max(qsh) + max(ksh) + max(vsh) + 5.5)
        axr.set_ylabel("Site saturation share of 233472 QKV site elements (%)")
        axr.set_xticks(x)
        axr.set_xticklabels([f"{formats[c]}\n{c}" for c in configs])
        axr.set_title(f"Site saturation ratio by tensor ({mtitle})")
        axr.legend(loc="upper left", fontsize=6.5, ncol=3)
    fig.suptitle("Fig 2. Equal 8-bit QKV range-vs-precision allocation: error and saturation ratio", y=0.99)
    fig.text(0.5, 0.005,
             "Formats applied to all Q/K/V input sites: QKV0=UQ8.0, RANGE6=UQ6.2, RANGE4=UQ4.4, RANGE2=UQ2.6 (all 8 bits). RNE; clamp on overflow; narrow code backfilled to UQ8.8. "
             "Dataset: all 152 cases x 512 = 77824 output elements (233472 QKV site elements). MAE uses log10 axis (all values >0, no clipping); max_abs is linear on right axis. "
             "Saturation stacks count each Q/K/V site element once over 233472 total; output_sat=0 for these four configs. LUT and BASE2 shown in separate rows.",
             ha="center", va="bottom", fontsize=6.7, wrap=True)
    fig.tight_layout(rect=(0, 0.06, 1, 0.97))
    save(fig, "fig2_equal8_range")


# ---------------------------------------------------------------- Figure 3
def build_fig3():
    summary = rd_csv(REP / "summary4a.csv")
    cfgrows = {r["config"]: r for r in rd_csv(ROOT / "qa4a" / "configs.csv")}
    site_specs = {
        "S": {"natural_f0": 16, "configs": [("S12", 4), ("S8", 8), ("S4", 12)]},
        "P": {"natural_f0": 15, "configs": [("P12", 3), ("P10", 5), ("P7", 8)]},
        "A": {"natural_f0": 15, "configs": [("A12", 3), ("A10", 5), ("A7", 8)]},
        "U": {"natural_f0": 23, "configs": [("U19", 4), ("U15", 8), ("U11", 12)]},
        "D": {"natural_f0": 16, "configs": [("D12", 4), ("D8", 8), ("D4", 12)]},
    }
    baseline_cfgs = ["REF", "QKV6", "QKV4", "QKV2", "QKV0", "TR_QKV"]
    guard_cfgs = ["GUARD_U11", "GUARD_U10", "GUARD_D4", "GUARD_D3"]
    rows_out = []
    for exp in (0, 1):
        mode = "lut" if exp == 0 else "base2"
        s = lambda cfg: next(x for x in summary if x["scope"] == "full" and x["exp"] == str(exp)
                             and x["mode"] == mode and x["config"] == cfg)
        ref_mae = float(s("REF")["mae"])
        for site, spec in site_specs.items():
            for cfg, drop in spec["configs"]:
                r = s(cfg)
                mae = float(r["mae"])
                rows_out.append({
                    "exp": exp, "mode": mode, "block": "site_heatmap", "row_label": site,
                    "config": cfg, "site": site, "int_bits": int(cfgrows[cfg]["int_bits"]),
                    "frac_bits": int(cfgrows[cfg]["frac_bits"]), "natural_frac_bits": spec["natural_f0"],
                    "dropped_frac_bits": drop, "format": f"UQ{cfgrows[cfg]['int_bits']}.{cfgrows[cfg]['frac_bits']}",
                    "mae": ffloat(mae), "ref_mae": ffloat(ref_mae), "ratio_to_ref": ffloat(mae / ref_mae),
                    "log10_ratio": ffloat(math.log10(mae / ref_mae)),
                    "site_sat_rate": ffloat(r["site_sat_rate"]), "site_sat": int(r["site_sat"]),
                    "n_cases": int(r["n_cases"]), "n_elements": int(r["output_elems"]),
                    "normalization": "MAE vs O64 in output real units; ratio to full-set REF MAE",
                })
        for cfg in baseline_cfgs:
            r = s(cfg)
            mae = float(r["mae"])
            fmt = (f"UQ{cfgrows[cfg]['int_bits']}.{cfgrows[cfg]['frac_bits']}"
                   if cfgrows[cfg]["site"] != "MIX" else "MIX")
            rows_out.append({
                "exp": exp, "mode": mode, "block": "baseline", "row_label": "baseline",
                "config": cfg, "site": cfgrows[cfg]["site"], "int_bits": cfgrows[cfg]["int_bits"],
                "frac_bits": cfgrows[cfg]["frac_bits"], "natural_frac_bits": "",
                "dropped_frac_bits": "", "format": fmt,
                "mae": ffloat(mae), "ref_mae": ffloat(ref_mae), "ratio_to_ref": ffloat(mae / ref_mae),
                "log10_ratio": ffloat(math.log10(mae / ref_mae)),
                "site_sat_rate": ffloat(r["site_sat_rate"]), "site_sat": int(r["site_sat"]),
                "n_cases": int(r["n_cases"]), "n_elements": int(r["output_elems"]),
                "normalization": "MAE vs O64 in output real units; ratio to full-set REF MAE",
            })
        for cfg in guard_cfgs:
            r = s(cfg)
            mae = float(r["mae"])
            rows_out.append({
                "exp": exp, "mode": mode, "block": "guard", "row_label": "guard",
                "config": cfg, "site": cfgrows[cfg]["site"], "int_bits": cfgrows[cfg]["int_bits"],
                "frac_bits": cfgrows[cfg]["frac_bits"], "natural_frac_bits": "",
                "dropped_frac_bits": "", "format": f"UQ{cfgrows[cfg]['int_bits']}.{cfgrows[cfg]['frac_bits']}",
                "mae": ffloat(mae), "ref_mae": ffloat(ref_mae), "ratio_to_ref": ffloat(mae / ref_mae),
                "log10_ratio": ffloat(math.log10(mae / ref_mae)),
                "site_sat_rate": ffloat(r["site_sat_rate"]), "site_sat": int(r["site_sat"]),
                "n_cases": int(r["n_cases"]), "n_elements": int(r["output_elems"]),
                "normalization": "MAE vs O64 in output real units; ratio to full-set REF MAE",
            })
    wr_csv(DATA / "fig3_site_sensitivity_data.csv", rows_out)
    rows = rd_csv(DATA / "fig3_site_sensitivity_data.csv")

    fig = plt.figure(figsize=(16.4, 9.2))
    outer = GridSpec(2, 2, figure=fig, width_ratios=[1.55, 1.45], height_ratios=[1, 1],
                     hspace=0.46, wspace=0.12, left=0.075, right=0.925, top=0.92, bottom=0.14)
    site_order = ["S", "P", "A", "U", "D"]
    cmap = plt.get_cmap("magma")
    vals = [float(r["log10_ratio"]) for r in rows]
    vmin, vmax = min(vals), max(vals)
    im = None
    for ri, (exp, mode, mtitle) in enumerate([(0, "lut", "Exp E0 LUT"), (1, "base2", "Exp E1 BASE2")]):
        ax = fig.add_subplot(outer[ri, 0])
        sub = [r for r in rows if int(r["exp"]) == exp and r["block"] == "site_heatmap"]
        mat = np.zeros((len(site_order), 3))
        info = {}
        for i, site in enumerate(site_order):
            for j, (cfg, drop) in enumerate(site_specs[site]["configs"]):
                r0 = next(r for r in sub if r["config"] == cfg)
                mat[i, j] = float(r0["log10_ratio"])
                info[(i, j)] = r0
        im = ax.imshow(mat, aspect="auto", cmap=cmap, vmin=vmin, vmax=vmax)
        for i, site in enumerate(site_order):
            for j in range(3):
                r0 = info[(i, j)]
                ratio = float(r0["ratio_to_ref"])
                txtc = "black" if mat[i, j] > (vmin + 0.55 * (vmax - vmin)) else "white"
                ax.text(j, i, f"{r0['config']} {r0['format']} (-{r0['dropped_frac_bits']}f)\n{ratio:.2f}x / {float(r0['mae']):.2e}",
                        ha="center", va="center", fontsize=6.6, color=txtc, linespacing=1.05)
        ax.set_yticks(range(len(site_order)))
        ax.set_yticklabels([f"{s} site (f0={site_specs[s]['natural_f0']})" for s in site_order])
        ax.set_xticks([0, 1, 2])
        ax.set_xticklabels(["Mild removal\n(site format in cell)", "Moderate removal\n(site format in cell)",
                            "Aggressive removal\n(site format in cell)"], fontsize=7.2)
        ax.set_title(f"{mtitle}: S/P/A/U/D sensitivity (each cell states config, dropped frac bits and format)", fontsize=9)
        ax.grid(False)
        ax.set_xlabel("Removed fractional-bit level; exact dropped bits / UQ format printed in every cell")

        right = GridSpecFromSubplotSpec(2, 1, subplot_spec=outer[ri, 1], height_ratios=[1.35, 1.0], hspace=0.55)
        for bi, (block, cfgs, title) in enumerate([
                ("baseline", baseline_cfgs, "Baseline configs (separate columns)"),
                ("guard", guard_cfgs, "Guard-bit configs (separate columns)")]):
            axr = fig.add_subplot(right[bi])
            subr = [next(r for r in rows if int(r["exp"]) == exp and r["block"] == block and r["config"] == c)
                    for c in cfgs]
            m = np.array([[float(r["log10_ratio"]) for r in subr]])
            axr.imshow(m, aspect="auto", cmap=cmap, vmin=vmin, vmax=vmax)
            labels = [f"{cfg}\n{r0['format']}" for r0, cfg in zip(subr, cfgs)]
            axr.set_xticks(range(len(cfgs)))
            axr.set_xticklabels(labels, fontsize=6.4)
            axr.set_yticks([0])
            axr.set_yticklabels(["MAE/REF"], fontsize=6.4)
            for j, r0 in enumerate(subr):
                ratio = float(r0["ratio_to_ref"])
                col = "black" if float(r0["log10_ratio"]) > (vmin + 0.55 * (vmax - vmin)) else "white"
                axr.text(j, 0, f"{ratio:.2f}x\n{float(r0['mae']):.2e}", ha="center", va="center",
                         fontsize=6.0, color=col, linespacing=0.95)
            axr.set_title(f"{mtitle}: {title}", fontsize=8.5)
            axr.grid(False)
    cax = fig.add_axes((0.935, 0.22, 0.012, 0.56))
    cb = fig.colorbar(im, cax=cax)
    cb.set_label("log10(MAE / REF MAE), full 152 cases")
    fig.suptitle("Fig 3. Site sensitivity to fractional-bit removal (S, P, A, U, D) with separate baseline and guard-bit columns", y=0.985)
    fig.text(0.5, 0.012,
             "Dataset: all 152 cases (77824 output elements), error vs O64 in output real units; cell labels show MAE and ratio to full-set REF MAE. "
             "Normalization: colour = log10(MAE/REF MAE), shared linear colour scale (all ratios >0; no clipping); REF=1.00x. "
             "Site formats: S/P/A/U/D RNE at the named narrow UQ format (natural f0: S=16, P/A=15, U=23, D=16); baseline=REF/QKV6/4/2/0 and TR_QKV=QKV4 floor; guard configs are separate protected-width cases "
             "(GUARD_U11 UQ11.23, GUARD_U10 UQ10.23, GUARD_D4 UQ4.16, GUARD_D3 UQ3.16). Site saturation counts are in the CSV "
             "(GUARD_U11/U10/D4/D3 site_sat=1024/1728/112/514; site element denominators differ by site); LUT and BASE2 are separate rows, each with its own REF denominator.",
             ha="center", va="bottom", fontsize=6.75, wrap=True)
    save(fig, "fig3_site_sensitivity")


# ---------------------------------------------------------------- Figure 4
def build_fig4():
    summary = rd_csv(REP / "summary4a.csv")
    matrix = rd_csv(REP / "matrix4a.csv")
    mix_cfgs = ["MIX444", "MIX660", "MIX228"]
    payload = {"MIX444": "Q/K/V = UQ8.4/UQ8.4/UQ8.4 (12 frac bits; 36 payload bits)",
               "MIX660": "Q/K/V = UQ8.6/UQ8.6/UQ8.0 (12 frac bits; 36 payload bits)",
               "MIX228": "Q/K/V = UQ8.2/UQ8.2/UQ8.8 (12 frac bits; 36 payload bits)"}
    rows_out = []
    for exp in (0, 1):
        mode = "lut" if exp == 0 else "base2"
        for split in ("dev", "holdout"):
            for cfg in mix_cfgs:
                r = next(x for x in summary if x["scope"] == split and x["exp"] == str(exp)
                         and x["mode"] == mode and x["config"] == cfg)
                per_case = [x for x in matrix if x["exp"] == str(exp) and x["config"] == cfg
                            and x["split"] == split]
                wc = max(per_case, key=lambda x: float(x["max_abs"]))
                rows_out.append({
                    "exp": exp, "mode": mode, "config": cfg, "equal_payload": payload[cfg],
                    "split": split, "n_cases": int(r["n_cases"]), "n_elements": int(r["output_elems"]),
                    "mae": ffloat(r["mae"]), "rmse": ffloat(r["rmse"]), "max_abs": ffloat(r["max_abs"]),
                    "bias": ffloat(r["bias"]), "site_sat": int(r["site_sat"]),
                    "site_sat_rate": ffloat(r["site_sat_rate"]), "output_sat": int(r["output_sat"]),
                    "worst_case": wc["case"], "worst_case_max_abs": ffloat(wc["max_abs"]),
                    "normalization": "output real units vs O64; RNE input quantization backfilled to UQ8.8",
                })
    wr_csv(DATA / "fig4_mix_equal_payload_data.csv", rows_out)
    rows = rd_csv(DATA / "fig4_mix_equal_payload_data.csv")
    fig, axes = plt.subplots(2, 2, figsize=(11.2, 7.8))
    x = np.arange(len(mix_cfgs))
    colors = {"dev": "#4c78a8", "holdout": "#f58518"}
    for ri, (exp, mode, mtitle) in enumerate([(0, "lut", "Exp E0 LUT"), (1, "base2", "Exp E1 BASE2")]):
        for ci, split in enumerate(("dev", "holdout")):
            ax = axes[ri, ci]
            sub = [next(r for r in rows if int(r["exp"]) == exp and r["split"] == split and r["config"] == c)
                   for c in mix_cfgs]
            maes = [float(r["mae"]) for r in sub]
            bars = ax.bar(x, maes, width=0.60, color=colors[split], edgecolor="#333333", lw=0.6,
                          label=f"{split} MAE (n={sub[0]['n_cases']} cases)")
            for b, v in zip(bars, maes):
                ax.text(b.get_x() + b.get_width() / 2, v + max(maes) * 0.015, f"{v:.4g}",
                        ha="center", va="bottom", fontsize=7)
            ax.set_ylim(0, max(maes) * 1.28)
            ax.set_ylabel("MAE vs O64 (real output units, linear)")
            ax.set_xticks(x)
            ax.set_xticklabels(["MIX444\n4/4/4", "MIX660\n6/6/0", "MIX228\n2/2/8"])
            ax.set_title(f"{mtitle}, {split} split: MAE and worst |error|")
            ax2 = ax.twinx()
            maxa = [float(r["max_abs"]) for r in sub]
            ax2.plot(x, maxa, "D--", color="#111111", ms=5.5, lw=1.1, label="worst |error| (right, log10)")
            ax2.set_yscale("log")
            ax2.set_ylim(0.35, max(maxa) * 4.0)
            ax2.set_ylabel("max |error| (real units, log10; all >0)")
            ax2.grid(False)
            offs = [(0, 9), (0, -20), (0, 8)]
            for xi, r, v, ofs in zip(x, sub, maxa, offs):
                txt = f"{v:.3g}\n[{r['worst_case']}]"
                ax2.annotate(txt, (xi, v), textcoords="offset points", xytext=ofs,
                             ha="center", fontsize=5.9, color="#111111")
            ax.legend(loc="upper left", fontsize=6.5)
            ax2.legend(loc="upper right", fontsize=6.5)
    fig.suptitle("Fig 4. MIX equal-payload (36 input bits per Q/K/V column) comparison: dev vs holdout, mean and worst error", y=0.99)
    fig.text(0.5, 0.005,
             "Three equal-payload allocations: MIX444=UQ8.4/UQ8.4/UQ8.4, MIX660=UQ8.6/UQ8.6/UQ8.0, MIX228=UQ8.2/UQ8.2/UQ8.8 (every allocation has 8+8+8 integer and 12 fraction bits = 36 payload bits per Q/K/V word). "
             "Dataset: dev split n=72 cases, holdout n=48 cases (fixed split from qa4a/cases.csv; holdout not used for dev ranking). "
             "Normalization: error vs O64 in real output units (code/32768); bars=MAE (linear left axis), diamonds=maximum |error| over all elements (right axis log10; all >0, no clipping); worst case name annotated. "
             "Rules: RNE at each named input site, clamp on overflow, backfilled to UQ8.8. Output saturation=0; site saturation counts/rates are in the CSV. LUT/BASE2 shown separately.",
             ha="center", va="bottom", fontsize=6.7, wrap=True)
    fig.tight_layout(rect=(0, 0.06, 1, 0.97))
    save(fig, "fig4_mix_equal_payload")


# ---------------------------------------------------------------- Figure 5
def build_fig5():
    exp_rows = rd_csv(REP / "exp4a.csv")
    summary = rd_csv(REP / "summary4a.csv")
    synth_rows = rd_csv(REP / "synth4a.csv")
    roms = M.load_roms()
    step = 128
    d_grid = np.arange(0, 1048577, step, dtype=np.int64)
    extra = np.array([0, 1, 1023, 1024, 1028, 524287, 524288, 524289, 524290,
                      726732, 726733, 1048575, 1048576], dtype=np.int64)
    d_grid = np.unique(np.concatenate([d_grid, extra]))
    true_val = np.exp(-d_grid.astype(np.float64) / 65536.0)
    rows_out = []
    for exp, mode in ((0, "lut"), (1, "base2")):
        out, _ = M.exp_detail(d_grid, mode, roms)
        out_real = out.astype(np.float64) / 32768.0
        err = out_real - true_val
        for d, tv, oc, ov, er in zip(d_grid, true_val, out, out_real, err):
            rows_out.append({
                "section": "operator_curve", "exp": exp, "mode": mode, "config": "",
                "split": "", "scope": "scan_grid", "d_raw": int(d),
                "true_value": ffloat(tv), "out_code": int(oc), "out_value": ffloat(ov),
                "abs_err": ffloat(er), "abs_abs_err": ffloat(abs(er)),
                "note": "true=exp(-d_raw/65536) float64; out=code/32768; grid step=128 plus boundaries",
            })
    for r in exp_rows:
        if r["section"] == "weighted":
            rows_out.append({
                "section": "weighted_exp", "exp": r["exp"], "mode": r["mode"],
                "config": "", "split": "", "scope": r["category"], "d_raw": "",
                "true_value": "", "out_code": "", "out_value": "",
                "abs_err": "", "abs_abs_err": r["mae"],
                "note": f"occurrence-weighted from 152 REF S; n={r['n']}; max_abs={r['max_abs']}; out_zero_count={r['out_zero_count']}",
            })
    selected_fc = ["REF", "QKV4", "QKV2", "QKV0", "MIX444", "TR_QKV", "S4", "P7", "A7", "D4"]
    for exp in (0, 1):
        mode = "lut" if exp == 0 else "base2"
        for r in summary:
            if r["scope"] == "full" and r["exp"] == str(exp) and r["mode"] == mode:
                rows_out.append({
                    "section": "fullchip_exp", "exp": exp, "mode": mode,
                    "config": r["config"], "split": "full", "scope": "full",
                    "d_raw": "", "true_value": "", "out_code": "", "out_value": "",
                    "abs_err": ffloat(r["mae"]), "abs_abs_err": ffloat(r["max_abs"]),
                    "note": f"full-chip software output vs O64; n_cases={r['n_cases']}; selected_plot={int(r['config'] in selected_fc)}; rmse={r['rmse']}; site_sat_rate={r['site_sat_rate']}",
                })
    for r in exp_rows:
        if r["section"] == "mode_compare" and r["scope"] == "full":
            rows_out.append({
                "section": "exp_mode_wins", "exp": "0/1", "mode": "lut_vs_base2",
                "config": "REF", "split": "full", "scope": "full", "d_raw": "",
                "true_value": ffloat(r["E0_mae"]), "out_code": "", "out_value": ffloat(r["E1_mae"]),
                "abs_err": f"{r['E0_wins']}/{r['E1_wins']}/{r['ties']}",
                "abs_abs_err": "", "note": "per-case MAE wins E0/E1/ties over 152 cases; true_value=E0_mae, out_value=E1_mae",
            })
    dot_ids = ["dot_ref", "dot_qkv4", "dot_qkv2", "dot_qkv0"]
    for item_id in dot_ids:
        r = next((x for x in synth_rows if x["item_id"] == item_id), None)
        if r is None:
            raise RuntimeError(f"synth row missing for {item_id}; run synth4a first")
        rows_out.append({
            "section": "dot_resources", "exp": "", "mode": "", "config": item_id,
            "split": "", "scope": "micro_ooc", "d_raw": "",
            "true_value": r["lut"], "out_code": r["ff"], "out_value": r["dsp"],
            "abs_err": r["wns_ns"], "abs_abs_err": r["tns_ns"],
            "note": (f"LUT={r['lut']}; FF={r['ff']}; DSP={r['dsp']}; BRAM={r['bram']}; acc_width={r['acc_width']}; "
                     f"mult_input_bits={r['mult_input_bits']}; sum_frac={r['sum_frac']}; shift={r['shift']}; "
                     f"route_complete={r['route_complete']}; status={r['status']}; key_path={r['key_path']}"),
        })
    dot_to_cfg = {"dot_ref": "REF", "dot_qkv4": "QKV4", "dot_qkv2": "QKV2", "dot_qkv0": "QKV0"}
    for item_id, cfg in dot_to_cfg.items():
        for exp in (0, 1):
            mode = "lut" if exp == 0 else "base2"
            r = next(x for x in summary if x["scope"] == "full" and x["exp"] == str(exp)
                     and x["mode"] == mode and x["config"] == cfg)
            rows_out.append({
                "section": "dot_accuracy", "exp": exp, "mode": mode, "config": item_id,
                "split": "full", "scope": "full", "d_raw": "",
                "true_value": ffloat(r["mae"]), "out_code": "", "out_value": ffloat(r["max_abs"]),
                "abs_err": ffloat(r["rmse"]), "abs_abs_err": "",
                "note": f"software full-chip config={cfg}; n_cases={r['n_cases']}; accuracy is not merged with micro resources",
            })
    wr_csv(DATA / "fig5_exp_dot_data.csv", rows_out)
    rows = rd_csv(DATA / "fig5_exp_dot_data.csv")

    fig, axes = plt.subplots(2, 2, figsize=(12.6, 8.2))
    ax = axes[0, 0]
    ymax = 0.0168
    for mode, col, lab in (("lut", "#4c78a8", "E0 LUT"), ("base2", "#f58518", "E1 BASE2")):
        sub = [r for r in rows if r["section"] == "operator_curve" and r["mode"] == mode]
        xs = np.array([int(r["d_raw"]) for r in sub])
        ye = np.array([float(r["abs_abs_err"]) for r in sub])
        ymax = max(ymax, float(ye.max()) * 1.1)
        ax.plot(xs, ye, lw=0.55, color=col, alpha=0.85, label=f"{lab} |error|")
    ax.axvline(524288, color="#4c78a8", ls="--", lw=0.8)
    ax.axvline(1048576, color="#f58518", ls=":", lw=0.9)
    ax.text(524288, ymax * 0.91, " LUT cutoff d=524288\n (first zero 524289)", fontsize=6.4, color="#1f4e79")
    ax.text(1048000, ymax * 0.74, "BASE2 cutoff d>=1048576\n (first zero 726733)", fontsize=6.4,
            color="#8c4a00", ha="right")
    ax.set_xlabel("Difference code d_raw (16-bit fractional LSB, 0..1048576)")
    ax.set_ylabel("|Exp output - exp(-d_raw/65536)| (real units)")
    ax.set_title("Two Exp operator error curves vs float64 exp(-d/65536)")
    ax.set_xlim(0, 1048576)
    ax.set_ylim(0, ymax)
    ax.legend(loc="upper right", fontsize=6.8)
    wtxt = []
    for mode in ("lut", "base2"):
        for r in rows:
            if r["section"] == "weighted_exp" and r["mode"] == mode and "P+A" in r["scope"]:
                wtxt.append(f"{mode.upper()} weighted P+A MAE={float(r['abs_abs_err']):.3e} (n={r['note'].split('n=')[1].split(';')[0]})")
    ax.text(0.01, 0.96, "\n".join(wtxt), transform=ax.transAxes, va="top", ha="left", fontsize=6.2,
            bbox=dict(fc="white", ec="#cccccc", lw=0.4, alpha=0.9))

    ax = axes[0, 1]
    fc_cfg = ["REF", "QKV4", "QKV2", "QKV0", "MIX444", "TR_QKV", "S4", "P7", "A7", "D4"]
    x = np.arange(len(fc_cfg))
    w = 0.38
    for oi, (exp, mode, col, lab) in enumerate([(0, "lut", "#4c78a8", "E0 LUT"), (1, "base2", "#f58518", "E1 BASE2")]):
        vals = []
        for cfg in fc_cfg:
            r = next(r for r in rows if r["section"] == "fullchip_exp"
                     and int(r["exp"]) == exp and r["config"] == cfg)
            vals.append(float(r["abs_err"]))
        ax.bar(x + (oi - 0.5) * w, vals, width=w, color=col, edgecolor="#333333", lw=0.5, label=lab)
    ax.set_yscale("log")
    ax.set_xticks(x)
    ax.set_xticklabels(fc_cfg, rotation=35, ha="right", fontsize=7)
    ax.set_ylabel("Full-chip MAE vs O64 (real units, log10)")
    ax.set_title("Full-chip output error: E0 vs E1 (software, 152 cases)")
    wins = next(r for r in rows if r["section"] == "exp_mode_wins")
    ax.text(0.01, 0.98, f"Per-case MAE wins over 152 cases:\nE0={wins['abs_err'].split('/')[0]}, E1={wins['abs_err'].split('/')[1]}, ties={wins['abs_err'].split('/')[2]}\n"
                        f"REF MAE: E0={float(wins['true_value']):.4g}, E1={float(wins['out_value']):.4g}",
            transform=ax.transAxes, va="top", ha="left", fontsize=6.5,
            bbox=dict(fc="white", ec="#cccccc", lw=0.4, alpha=0.9))
    ax.legend(loc="lower right", fontsize=6.8)

    ax = axes[1, 0]
    dot_order = ["dot_ref", "dot_qkv4", "dot_qkv2", "dot_qkv0"]
    dot_labels = ["REF\nW16 acc37", "QKV4\nW12 acc29", "QKV2\nW10 acc25", "QKV0\nW8 acc21"]
    x = np.arange(len(dot_order))
    w = 0.25
    res = {}
    for item in dot_order:
        r = next(r for r in rows if r["section"] == "dot_resources" and r["config"] == item)
        res[item] = (int(r["true_value"]), int(r["out_code"]), int(r["out_value"]))
    for oi, (idx, col, lab) in enumerate([(0, "#4c78a8", "LUT"), (1, "#54a24b", "FF"), (2, "#e45756", "DSP")]):
        vals = [res[it][idx] for it in dot_order]
        bars = ax.bar(x + (oi - 1) * w, vals, width=w, color=col, edgecolor="#333333", lw=0.5, label=lab)
        for b, v in zip(bars, vals):
            ax.text(b.get_x() + b.get_width() / 2, v + 2, str(v), ha="center", va="bottom", fontsize=6.5)
    ax.set_xticks(x)
    ax.set_xticklabels(dot_labels)
    ax.set_ylabel("Count per micro dot unit (LUT/FF/DSP, linear)")
    ax.set_ylim(0, 132)
    ax.set_title("Micro narrow dot resources (Vivado OOC, 100 MHz target)")
    ax.text(0.02, 0.96, "Micro only: single 32-term dot datapath.\nNot x64; not full-chip area; no WNS ranking vs full chip.\nDSP auto-inferred: W16/12/10 -> 1 DSP, W8 -> 0 DSP (LUT).",
            transform=ax.transAxes, va="top", ha="left", fontsize=6.4,
            bbox=dict(fc="white", ec="#cccccc", lw=0.4, alpha=0.9))
    ax.legend(loc="upper right", fontsize=6.8, ncol=3)

    ax = axes[1, 1]
    widths = [16, 12, 10, 8]
    for exp, mode, col, lab in [(0, "lut", "#4c78a8", "E0 LUT"), (1, "base2", "#f58518", "E1 BASE2")]:
        vals = []
        for item in dot_order:
            r = next(r for r in rows if r["section"] == "dot_accuracy"
                     and int(r["exp"]) == exp and r["config"] == item)
            vals.append(float(r["true_value"]))
        ax.plot(widths, vals, "-o", color=col, lw=1.5, ms=5, label=lab)
        for wd, v in zip(widths, vals):
            ax.annotate(f"{v:.3g}", (wd, v), textcoords="offset points", xytext=(0, 6),
                        ha="center", fontsize=6.2, color=col)
    ax.set_yscale("log")
    ax.set_xlim(16.8, 7.2)
    ax.set_xticks(widths)
    ax.set_xticklabels(["16\nREF", "12\nQKV4", "10\nQKV2", "8\nQKV0"])
    ax.set_xlabel("Effective dot operand width (bits; corresponding full-chip config)")
    ax.set_ylabel("Full-chip output MAE vs O64 (real units, log10)")
    ax.set_title("Full-chip accuracy for the four dot input formats (software, 152 cases)")
    ax.text(0.98, 0.03, "Accuracy is full-chip software on 152 cases (77824 outputs),\nnot a micro-unit simulation; micro resources are reported separately (panel c).",
            transform=ax.transAxes, va="bottom", ha="right", fontsize=6.3,
            bbox=dict(fc="white", ec="#cccccc", lw=0.4, alpha=0.9))
    ax.legend(loc="upper left", fontsize=6.8)
    fig.suptitle("Fig 5. Exp operator/full-chip error and narrow dot micro-resource vs full-chip accuracy", y=0.99)
    fig.text(0.5, 0.005,
             "Top-left: exhaustive rule on a step-128 grid plus exact boundaries/worst points over d_raw 0..1048576; y is |out_real - exp(-d_raw/65536)| in real units, linear, no clipping. "
             "Top-right: full-chip software error vs O64 on all 152 cases (77824 outputs), MAE log10 axis (all >0); LUT d>524288->0, BASE2 d>=1048576->0. "
             "Bottom-left: Vivado 2018.1 xc7a35tcpg236-1 OOC 100 MHz micro dot synthesis counts (LUT/FF/DSP linear; place/route complete for all four; not x64, not full-chip area, not WNS-ranked against full chip). "
             "Bottom-right: full-chip software MAE for the corresponding input formats REF=UQ8.8, QKV4=UQ8.4, QKV2=UQ8.2, QKV0=UQ8.0; log10 axis (all >0), RNE input quantization backfilled to UQ8.8; "
             "no P/A/U/D narrowing or SRAM bandwidth change is implied.",
             ha="center", va="bottom", fontsize=6.65, wrap=True)
    fig.tight_layout(rect=(0, 0.065, 1, 0.97))
    save(fig, "fig5_exp_dot")


def main():
    build_fig1()
    build_fig2()
    build_fig3()
    build_fig4()
    build_fig5()
    print("[figs] all five groups rebuilt")


if __name__ == "__main__":
    main()
