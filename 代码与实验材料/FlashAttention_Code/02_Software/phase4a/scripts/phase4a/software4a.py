#!/usr/bin/env python3
"""Phase 4A software pipeline: dev freeze, full 13984 matrix, and analysis reports.

All arithmetic in the model is exact integer arithmetic (model/phase4a/model4a.py);
float64 is used only for O64 reference and error metrics.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common4a as C
sys.path.insert(0, str(C.MODEL_DIR))
import model4a as M

MODEL_VERSION = "phase4a-int-v1"
EXP_MODES = ("lut", "base2")
EXP_NAMES = ("E0", "E1")
NEW_DISTS = ("small", "medium", "wide", "near", "block", "rare")
SITE_KEYS = ("Q", "K", "V", "S", "P", "A", "U", "D")
SAT_KEYS = ("q", "k", "v", "s", "p", "a", "u", "d")


def model_hash() -> str:
    return C.sha256_file(C.MODEL_DIR / "model4a.py")


def qa_hashes() -> dict:
    return {f: C.sha256_file(C.QA / f) for f in sorted(p.name for p in C.QA.iterdir() if p.is_file())}


def o64_all(a: np.ndarray) -> np.ndarray:
    x, k, v = (a.astype(np.float64) / 256.0).transpose(1, 0, 2, 3)
    s = x @ k.swapaxes(1, 2)
    w = np.exp(s - s.max(2, keepdims=True))
    return (w / w.sum(2, keepdims=True)) @ v


def load_data():
    cs, a = M.load_cases()
    rows, cfgs = M.load_configs()
    roms = M.load_roms()
    o64 = o64_all(a)
    return cs, a, rows, cfgs, roms, o64


def metrics_from_output(out: np.ndarray, o64_j: np.ndarray, ref_j: np.ndarray) -> dict:
    o = out.astype(np.float64)
    err = o / 256.0 - o64_j
    delta = (out.astype(np.int64) - ref_j.astype(np.int64)) / 256.0
    return {
        "mae": float(np.abs(err).mean()),
        "rmse": float(np.sqrt((err ** 2).mean())),
        "max_abs": float(np.abs(err).max()),
        "bias": float(err.mean()),
        "delta_mae": float(np.abs(delta).mean()),
        "changed": int(np.count_nonzero(out != ref_j)),
    }


def fmt_f(x: float) -> str:
    return f"{float(x):.15e}"


def site_per_case(cfg: dict) -> tuple[int, int]:
    """Return (quantized site elements per case, output elements per case)."""
    site = cfg["site"]
    if site in ("REF",):
        return 0, 512
    if site in ("Q", "K", "V"):
        return 512, 512
    if site in ("QKV", "MIX"):
        return 1536, 512
    if site == "S":
        return 256, 512
    if site == "P":
        return 256, 512
    if site == "A":
        return 16, 512
    if site == "U":
        return 512, 512
    if site == "D":
        return 16, 512
    raise ValueError(site)


def config_family(name: str) -> str:
    if name == "REF":
        return "REF"
    if "/" in name:
        return name.split("/")[0]
    if name.startswith("GUARD_"):
        return "GUARD"
    if name.startswith("TR_"):
        return "TR"
    if name.startswith("MIX"):
        return "MIX"
    if name.startswith("RANGE"):
        return "RANGE"
    if name in ("QKV6", "QKV4", "QKV2", "QKV0"):
        return "QKV"
    if name[0] in "QKVSAPUD" and name[1:].isdigit():
        return name[0]
    return name


def scope_indices(cs: list[dict]) -> dict:
    """Named scopes -> list of case indices."""
    idx = {c["case"]: j for j, c in enumerate(cs)}
    scopes = {
        "sample": [idx["sample"]],
        "legacy": [j for j, c in enumerate(cs) if c["group"] == "legacy"],
        "edge": [j for j, c in enumerate(cs) if c["group"] == "edge"],
        "dev": [j for j, c in enumerate(cs) if c["split"] == "dev"],
        "holdout": [j for j, c in enumerate(cs) if c["split"] == "holdout"],
        "full": list(range(len(cs))),
        "small": [j for j, c in enumerate(cs) if c["group"] == "small"],
        "medium": [j for j, c in enumerate(cs) if c["group"] == "medium"],
        "wide": [j for j, c in enumerate(cs) if c["group"] == "wide"],
        "near": [j for j, c in enumerate(cs) if c["group"] == "near"],
        "block": [j for j, c in enumerate(cs) if c["group"] == "block"],
        "rare": [j for j, c in enumerate(cs) if c["group"] == "rare"],
    }
    for g in NEW_DISTS:
        scopes[f"{g}/dev"] = [j for j, c in enumerate(cs) if c["group"] == g and c["split"] == "dev"]
        scopes[f"{g}/holdout"] = [j for j, c in enumerate(cs) if c["group"] == g and c["split"] == "holdout"]
    return scopes


def scope_order() -> list[str]:
    out = ["sample", "legacy", "dev", "holdout", "edge", "full"]
    for g in NEW_DISTS:
        out += [g, f"{g}/dev", f"{g}/holdout"]
    return out


# ---------------------------------------------------------------------------
# Dev freeze
# ---------------------------------------------------------------------------
def run_dev(_args=None) -> int:
    t0 = time.time()
    cs, a, rows, cfgs, roms, o64 = load_data()
    non_hold = [j for j, c in enumerate(cs) if c["split"] != "holdout"]
    hold = [j for j, c in enumerate(cs) if c["split"] == "holdout"]
    if len(non_hold) != 104 or len(hold) != 48:
        raise RuntimeError(f"unexpected split sizes {len(non_hold)} {len(hold)}")
    out = np.zeros((2, len(cfgs), len(non_hold), 16, 32), dtype=np.uint16)
    mrows = []
    for e, mode in enumerate(EXP_MODES):
        for i, cfg in enumerate(cfgs):
            for k, j in enumerate(non_hold):
                q, kk, v = a[j]
                r = M.attention4a(q.astype(np.int64), kk.astype(np.int64), v.astype(np.int64), cfg, mode, roms)
                out[e, i, k] = r["output"].astype(np.uint16)
                met = metrics_from_output(out[e, i, k], o64[j], out[e, 0, k])
                mrows.append([e, cfg["config"], cs[j]["case"], cs[j]["group"], cs[j]["split"], "PASS",
                              M.sha_matrix(out[e, i, k]), fmt_f(met["mae"]), fmt_f(met["rmse"]),
                              fmt_f(met["max_abs"]), fmt_f(met["bias"]), fmt_f(met["delta_mae"]),
                              met["changed"], r["site_sat"], r["output_sat"]])
    dev_dir = C.RUNS / "dev"
    header = (C.QA / "matrix_header.csv").read_text(encoding="utf-8").strip().split(",")
    C.write_csv(dev_dir / "dev_matrix.csv", header, mrows)
    np.save(dev_dir / "dev_outputs.npy", out, allow_pickle=False)
    # Save per-case/dev metrics array helper: recompute metric table from out
    # Build equal-weight six-distribution mean MAE for candidate MIX configs.
    case_to_k = {j: k for k, j in enumerate(non_hold)}
    dev_idx = {c["case"]: j for j, c in enumerate(cs)}
    metric = {}
    for e, mode in enumerate(EXP_MODES):
        for i, cfg in enumerate(cfgs):
            for k, j in enumerate(non_hold):
                err = out[e, i, k].astype(np.float64) / 256.0 - o64[j]
                metric[(e, cfg["config"], cs[j]["case"])] = {
                    "mae": float(np.abs(err).mean()),
                    "rmse": float(np.sqrt((err ** 2).mean())),
                    "max_abs": float(np.abs(err).max()),
                    "bias": float(err.mean()),
                }
    mix_names = ["MIX660", "MIX228", "MIX444"]
    rankings = {}
    for e, mode in enumerate(EXP_MODES):
        ranks = []
        for name in mix_names:
            per_dist = {}
            for g in NEW_DISTS:
                cases = [c["case"] for c in cs if c["group"] == g and c["split"] == "dev"]
                val = float(np.mean([metric[(e, name, cn)]["mae"] for cn in cases]))
                per_dist[g] = val
            eq = float(np.mean(list(per_dist.values())))
            worst_case = max((c["case"] for c in cs if c["split"] == "dev"),
                             key=lambda cn: (metric[(e, name, cn)]["max_abs"], cn))
            ranks.append({"config": name, "per_distribution_mae": per_dist,
                          "equal_weight_six_dist_mae": eq,
                          "dev_mae_all72": float(np.mean([metric[(e, name, c["case"])]["mae"]
                                                          for c in cs if c["split"] == "dev"])),
                          "worst_case_max_abs": metric[(e, name, worst_case)]["max_abs"],
                          "worst_case": worst_case})
        ranks.sort(key=lambda r: (r["equal_weight_six_dist_mae"], mix_names.index(r["config"])))
        rankings[EXP_NAMES[e]] = ranks
    combined = []
    for name in mix_names:
        per_dist = {}
        for g in NEW_DISTS:
            cases = [c["case"] for c in cs if c["group"] == g and c["split"] == "dev"]
            per_dist[g] = float(np.mean([metric[(e, name, cn)]["mae"]
                                         for e in range(2) for cn in cases]))
        eq = float(np.mean(list(per_dist.values())))
        worst_case = max((c["case"] for c in cs if c["split"] == "dev"),
                         key=lambda cn: (max(metric[(e, name, cn)]["max_abs"] for e in range(2)), cn))
        combined.append({"config": name, "per_distribution_mae": per_dist,
                         "equal_weight_six_dist_mae": eq,
                         "worst_case_max_abs": max(metric[(e, name, worst_case)]["max_abs"] for e in range(2)),
                         "worst_case": worst_case})
    # Tie-break order fixed in advance: prefer simplest uniform MIX444 on ties.
    tie_order = ["MIX444", "MIX660", "MIX228"]
    combined_sorted = sorted(combined, key=lambda r: (round(r["equal_weight_six_dist_mae"], 15),
                                                      tie_order.index(r["config"])))
    candidate = combined_sorted[0]["config"]

    # compact dev summary for all configs
    cfg_summary = []
    for e, mode in enumerate(EXP_MODES):
        for i, cfg in enumerate(cfgs):
            err_rows = []
            for k, j in enumerate(non_hold):
                if cs[j]["group"] in NEW_DISTS and cs[j]["split"] == "dev":
                    err = np.abs(out[e, i, k].astype(np.float64) / 256.0 - o64[j])
                    err_rows.append(float(err.mean()))
            eq6 = float(np.mean(err_rows))
            all_mae = float(np.mean([metric[(e, cfg["config"], cs[j]["case"])]["mae"] for j in non_hold]))
            cfg_summary.append({"exp": e, "mode": mode, "config": cfg["config"],
                                "dev_mean_mae_all104": all_mae,
                                "dev_equal_weight_six_dist_mae_mean_over_12each": eq6})
    freeze = {
        "schema": "phase4a_dev_freeze_v1",
        "frozen_at": C.now_iso(),
        "stage": "dev_freeze_before_holdout",
        "holdout_visited": False,
        "model": {"version": MODEL_VERSION, "path": "model/phase4a/model4a.py",
                  "sha256": model_hash()},
        "inputs": {"qa4a_sha256": qa_hashes(), "n_cases": len(cs),
                   "n_dev_cases_run": len(non_hold), "n_holdout_cases_not_run": len(hold),
                   "split_counts": {"legacy": 26, "edge": 6, "dev": 72, "holdout": 48}},
        "config_order": [c["config"] for c in cfgs],
        "tools": {"python": sys.version, "numpy": np.__version__},
        "selection_rule": (
            "Candidate MIX config is chosen on dev only (legacy 26 + edge 6 + new dev 72; "
            "holdout 48 not executed). Metric: for each Exp mode, compute per-distribution "
            "mean per-element MAE = mean(|Otest-O64|) over each of the six new dev distributions "
            "(small, medium, wide, near, block, rare; 12 cases each), average the six distributions "
            "with equal weight, then average the two Exp modes with equal weight. "
            "Lowest mean wins; ties (within 0 would be exact) prefer simplest uniform MIX444, "
            "then MIX660, then MIX228. This is a fixed one-shot dev selection, not a deployable "
            "dynamic selector."
        ),
        "mix_candidates": mix_names,
        "tie_break_order": tie_order,
        "dev_rankings_per_exp": rankings,
        "dev_rankings_combined": combined_sorted,
        "candidate_mix_config": candidate,
        "candidate_mix_rule_note": "Frozen before any holdout execution.",
        "dev_config_summary": cfg_summary,
        "dev_worst": {
            "note": "dev max_abs per candidate config/mode",
            "rows": [{"exp": e, "config": name,
                      "max_abs_over_dev": max(metric[(e, name, c["case"])]["max_abs"]
                                              for c in cs if c["split"] == "dev"),
                      "worst_case": max((c["case"] for c in cs if c["split"] == "dev"),
                                        key=lambda cn: (metric[(e, name, cn)]["max_abs"], cn))}
                     for e in range(2) for name in mix_names],
        },
        "elapsed_s": round(time.time() - t0, 3),
    }
    C.write_json(C.REPORTS / "dev_freeze.json", freeze)
    print(json.dumps({"candidate": candidate, "combined": [
        {"config": r["config"], "eq6": r["equal_weight_six_dist_mae"],
         "per_dist": r["per_distribution_mae"], "worst": r["worst_case_max_abs"]}
        for r in combined_sorted], "elapsed_s": freeze["elapsed_s"]}, indent=2))
    return 0


# ---------------------------------------------------------------------------
# Full matrix
# ---------------------------------------------------------------------------
def run_full(_args=None) -> int:
    t0 = time.time()
    if not (C.REPORTS / "dev_freeze.json").is_file():
        raise RuntimeError("dev_freeze.json missing; run dev freeze before holdout/full")
    freeze = json.loads((C.REPORTS / "dev_freeze.json").read_text(encoding="utf-8"))
    if freeze["model"]["sha256"] != model_hash() or freeze["inputs"]["qa4a_sha256"] != qa_hashes():
        raise RuntimeError("model or qa4a inputs changed since dev freeze; document fix and re-freeze")
    cs, a, rows, cfgs, roms, o64 = load_data()
    nc, ncf = len(cs), len(cfgs)
    outputs = np.zeros((2, ncf, nc, 16, 32), dtype=np.uint16)
    site_sat = np.zeros((2, ncf, nc), dtype=np.int64)
    output_sat = np.zeros((2, ncf, nc), dtype=np.int64)
    breakdown = np.zeros((2, ncf, nc, 8), dtype=np.int64)
    for e, mode in enumerate(EXP_MODES):
        for i, cfg in enumerate(cfgs):
            for j, c in enumerate(cs):
                q, k, v = a[j]
                r = M.attention4a(q.astype(np.int64), k.astype(np.int64), v.astype(np.int64), cfg, mode, roms)
                outputs[e, i, j] = r["output"].astype(np.uint16)
                site_sat[e, i, j] = r["site_sat"]
                output_sat[e, i, j] = r["output_sat"]
                bd = r["sat_breakdown"]
                breakdown[e, i, j] = [bd[x] for x in SITE_KEYS]
    # verify REF equals frozen golden signature and output_sha
    ref_rows = C.read_csv(C.QA / "reference.csv")
    ref_map = {(int(r["exp"]), r["case"]): r for r in ref_rows}
    for e in range(2):
        for j, c in enumerate(cs):
            sha = M.sha_matrix(outputs[e, 0, j])
            if sha != ref_map[(e, c["case"])]["output_sha"]:
                raise RuntimeError(f"REF output hash mismatch e{e} {c['case']}")
            if np.any(breakdown[e, 0, j]) or site_sat[e, 0, j] != 0 or output_sat[e, 0, j] != 0:
                raise RuntimeError("REF has unexpected saturation")
    # signatures aggregate over 152 cases for each (exp, config)
    sig = {(int(r["exp"]), r["config"]): r["sha_all"] for r in C.read_csv(C.QA / "signatures.csv")}
    if len(sig) != 92:
        raise RuntimeError("signatures count")
    for e in range(2):
        for i, cfg in enumerate(cfgs):
            if M.sha_matrix(outputs[e, i]) != sig[(e, cfg["config"])]:
                raise RuntimeError(f"aggregate signature mismatch e{e} {cfg['config']}")
    # MIX444 must equal QKV4 outputs and saturation counters
    names = [c["config"] for c in cfgs]
    iq, im = names.index("QKV4"), names.index("MIX444")
    for e in range(2):
        if not np.array_equal(outputs[e, iq], outputs[e, im]):
            raise RuntimeError("MIX444 output != QKV4")
        if not np.array_equal(site_sat[e, iq], site_sat[e, im]) or not np.array_equal(breakdown[e, iq], breakdown[e, im]):
            raise RuntimeError("MIX444 saturation != QKV4")
        if not np.array_equal(output_sat[e, iq], output_sat[e, im]):
            raise RuntimeError("MIX444 output_sat != QKV4")
    # write outputs.npy in required layout [2,46,152,16,32] C-order uint16
    C.REPORTS.mkdir(parents=True, exist_ok=True)
    (C.RUNS / "full").mkdir(parents=True, exist_ok=True)
    np.save(C.REPORTS / "outputs.npy", np.ascontiguousarray(outputs), allow_pickle=False)
    np.savez_compressed(C.RUNS / "full" / "sats.npz", site_sat=site_sat, output_sat=output_sat,
                        breakdown=breakdown, site_keys=np.array(SITE_KEYS))
    header = (C.QA / "matrix_header.csv").read_text(encoding="utf-8").strip().split(",")
    mrows = []
    for e, mode in enumerate(EXP_MODES):
        ref = outputs[e, 0]
        for i, cfg in enumerate(cfgs):
            for j, c in enumerate(cs):
                out = outputs[e, i, j]
                met = metrics_from_output(out, o64[j], ref[j])
                mrows.append([e, cfg["config"], c["case"], c["group"], c["split"], "PASS",
                              M.sha_matrix(out), fmt_f(met["mae"]), fmt_f(met["rmse"]),
                              fmt_f(met["max_abs"]), fmt_f(met["bias"]), fmt_f(met["delta_mae"]),
                              met["changed"], int(site_sat[e, i, j]), int(output_sat[e, i, j])])
    if len(mrows) != 13984:
        raise RuntimeError("row count")
    C.write_csv(C.REPORTS / "matrix4a.csv", header, mrows)
    C.write_json(C.RUNS / "full" / "full_meta.json", {
        "started": C.now_iso(), "elapsed_s": round(time.time() - t0, 3),
        "model_version": MODEL_VERSION, "model_sha256": model_hash(),
        "outputs_shape": list(outputs.shape), "outputs_dtype": "uint16",
        "outputs_sha256": C.sha256_file(C.REPORTS / "outputs.npy"),
        "matrix_rows": len(mrows), "aggregate_signatures_verified": 92,
        "ref_rows_verified": 304, "mix444_equals_qkv4": True,
        "dev_freeze_sha256": C.sha256_file(C.REPORTS / "dev_freeze.json"),
        "holdout_cases": 48,
    })
    # run official checker and save complete log
    r = C.run_cmd([sys.executable, "qa4a/check4a.py", "."], cwd=C.ROOT, timeout=600,
                  log_path=C.RUNS / "check4a.log")
    print(r["stdout"].strip())
    if r["rc"] != 0 or "OK 13984 rows" not in r["stdout"]:
        print(r["stderr"])
        return 1
    print(f"full done in {time.time() - t0:.1f}s")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["dev", "full"])
    a = ap.parse_args()
    raise SystemExit({"dev": run_dev, "full": run_full}[a.action](a))
