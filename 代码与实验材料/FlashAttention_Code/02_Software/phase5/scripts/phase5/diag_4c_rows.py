#!/usr/bin/env python3
"""Regenerate Phase 4C row-level diagnostics from the original raw QKV inputs.

Corrects the earlier misattribution of fresh_wide_04 row 7: the winner stays
unchanged there, while quantization distorts the top-2 score gap and Softmax
weights. Case 170 row 9 is included as the true winner-flip contrast.
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "4c_closeout"))
import model4c as M4C  # noqa: E402

CASES = [
    (170, 9, "fresh_wide_02", "fresh"),
    (172, 7, "fresh_wide_04", "fresh"),
]
CONFIGS = ["ref", "E4-direct", "E4-mid", "E4-first", "U8",
           "Switch-direct", "Switch-mid", "E4-direct-Vref", "E4-mid-Vref"]


def softmax_row(s):
    e = np.exp(s - np.max(s))
    return e / np.sum(e)


def case_row(raw, meta, case_idx, row, label, split):
    x = raw[case_idx].astype(np.int64)
    ref_vals = x.astype(np.float64) / 256.0
    qd = M4C.decode_e4_real(M4C.encode_direct_codes(x[0]))
    kd = M4C.decode_e4_real(M4C.encode_direct_codes(x[1]))
    vd = M4C.decode_e4_real(M4C.encode_direct_codes(x[2]))
    km = M4C.decode_e4_real(M4C.encode_mid_codes(x[1]))
    kf = M4C.decode_e4_real(M4C.encode_first_codes(x[1]))
    u8, _ = M4C.u8_real(x)
    qcount = int(np.sum(x[0] >= M4C.SWITCH_THRESHOLD_RAW))
    trigger = qcount >= M4C.SWITCH_MIN_COUNT

    ref_s = ref_vals[0, row] @ ref_vals[1].T
    ref_p = softmax_row(ref_s)
    ref_top = np.argsort(-ref_s, kind="stable")[:2]
    ref_out = ref_p @ ref_vals[2]

    variants = {
        "ref": (ref_vals[0], ref_vals[1], ref_vals[2], ref_vals[2], "ref"),
        "E4-direct": (qd, kd, ref_vals[2], vd, "E4-direct"),
        "E4-mid": (qd, km, ref_vals[2], vd, "E4-mid"),
        "E4-first": (qd, kf, ref_vals[2], vd, "E4-first"),
        "U8": (u8[0], u8[1], ref_vals[2], u8[2], "U8"),
        "Switch-direct": ((u8[0], u8[1], ref_vals[2], u8[2], "U8") if trigger
                          else (qd, kd, ref_vals[2], vd, "E4-direct")),
        "Switch-mid": ((u8[0], u8[1], ref_vals[2], u8[2], "U8") if trigger
                       else (qd, km, ref_vals[2], vd, "E4-mid")),
        "E4-direct-Vref": (qd, kd, ref_vals[2], ref_vals[2], "E4-direct-Vref"),
        "E4-mid-Vref": (qd, km, ref_vals[2], ref_vals[2], "E4-mid-Vref"),
    }

    out_rows = []
    for cfg in CONFIGS:
        q, k, vraw, vq, _sel = variants[cfg]
        if cfg == "ref":
            selected = "ref"
        elif cfg.startswith("Switch"):
            selected = "U8" if trigger else cfg.replace("Switch-", "E4-")
        else:
            selected = cfg
        s = q[row] @ k.T
        p = softmax_row(s)
        top = np.argsort(-s, kind="stable")[:2]
        o_vref = p @ vraw
        o_vq = p @ vq
        d_vref = o_vref - ref_out
        d_vq = o_vq - ref_out
        rank_changed = int(top[0] != ref_top[0])
        row_mae = float(np.mean(np.abs(d_vq)))
        row_mae_vref = float(np.mean(np.abs(d_vref)))
        max_idx = int(np.argmax(np.abs(d_vq)))
        if rank_changed:
            note = "ranking changed: top1 key changes"
        elif cfg in ("E4-direct", "E4-mid", "E4-first", "E4-direct-Vref", "E4-mid-Vref"):
            shift = float(np.max(np.abs(p - ref_p)))
            if shift > 1e-6:
                note = "ranking kept, Softmax weights distorted"
            else:
                note = "ranking kept, weights close"
        else:
            note = "ranking kept"
        rec = {
            "source_id": "SRC4C_CASES",
            "case_idx": case_idx,
            "case": label,
            "split": split,
            "row_idx0": row,
            "config": cfg,
            "selected_mode": selected,
            "q_ge4096_count": qcount,
            "switch_trigger": int(trigger),
            "ref_top1_key": int(ref_top[0]),
            "ref_top2_key": int(ref_top[1]),
            "ref_top1_score": float(ref_s[ref_top[0]]),
            "ref_top2_score": float(ref_s[ref_top[1]]),
            "ref_gap": float(ref_s[ref_top[0]] - ref_s[ref_top[1]]),
            "ref_p1": float(ref_p[ref_top[0]]),
            "ref_p2": float(ref_p[ref_top[1]]),
            "top1_key": int(top[0]),
            "top2_key": int(top[1]),
            "top1_score": float(s[top[0]]),
            "top2_score": float(s[top[1]]),
            "gap": float(s[top[0]] - s[top[1]]),
            "p1": float(p[top[0]]),
            "p2": float(p[top[1]]),
            "ranking_changed": rank_changed,
            "max_prob_shift": float(np.max(np.abs(p - ref_p))),
            "row_mae": row_mae,
            "row_mae_vref": row_mae_vref,
            "max_abs_err_vq": float(np.max(np.abs(d_vq))),
            "max_abs_col_vq": max_idx,
            "max_abs_err_vref": float(np.max(np.abs(d_vref))),
            "col28_diff_vq": float(d_vq[28]),
            "col28_diff_vref": float(d_vref[28]),
            "col28_v_effect": float(d_vq[28] - d_vref[28]),
            "col31_diff_vq": float(d_vq[31]),
            "col31_diff_vref": float(d_vref[31]),
            "diagnosis": note,
        }
        for j in range(16):
            rec[f"score_{j:02d}"] = float(s[j])
            rec[f"prob_{j:02d}"] = float(p[j])
            rec[f"ref_prob_{j:02d}"] = float(ref_p[j])
        for j in range(32):
            rec[f"ref_out_{j:02d}"] = float(ref_out[j])
            rec[f"vref_out_{j:02d}"] = float(o_vref[j])
            rec[f"vq_out_{j:02d}"] = float(o_vq[j])
            rec[f"diff_vref_{j:02d}"] = float(d_vref[j])
            rec[f"diff_vq_{j:02d}"] = float(d_vq[j])
            rec[f"v_effect_{j:02d}"] = float(o_vq[j] - o_vref[j])
        out_rows.append(rec)
    return out_rows


def main():
    inp = ROOT / "4c_closeout" / "source_inputs"
    raw = np.concatenate([np.load(inp / "qkv.npy"), np.load(inp / "fresh.npy")], axis=0)
    meta = list(csv.DictReader((inp / "fresh.csv").open(encoding="utf-8")))
    rows = []
    for idx, row, label, split in CASES:
        rows.extend(case_row(raw, meta, idx, row, label, split))
    out_csv = ROOT / "results" / "4c_row_diagnostics.csv"
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    with out_csv.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {out_csv} rows={len(rows)} cols={len(rows[0])}")
    for r in rows:
        if r["case"].endswith("wide_04") and r["config"] in (
                "ref", "E4-direct", "E4-mid", "E4-direct-Vref"):
            print(r["case"], r["row_idx0"], r["config"], r["top1_key"],
                  r["top2_key"], f"gap={r['gap']:.4f}", f"p1={r['p1']:.6f}",
                  f"mae={r['row_mae']:.6f}", f"mae_vref={r['row_mae_vref']:.6f}",
                  f"maxerr={r['max_abs_err_vq']:.6f}@{r['max_abs_col_vq']}",
                  f"col28={r['col28_diff_vq']:.6f}",
                  f"col28_vref={r['col28_diff_vref']:.6f}",
                  r["diagnosis"])
        if r["case"].endswith("wide_02") and r["config"] in (
                "ref", "E4-direct", "E4-mid", "E4-first"):
            print(r["case"], r["row_idx0"], r["config"], r["top1_key"],
                  r["top2_key"], f"gap={r['gap']:.4f}",
                  f"mae={r['row_mae']:.6f}", r["diagnosis"])


if __name__ == "__main__":
    main()
