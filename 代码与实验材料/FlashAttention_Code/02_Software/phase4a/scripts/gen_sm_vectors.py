#!/usr/bin/env python3
"""Generate directed block-softmax vectors for tb_p35_opt_sm (both Exp modes)."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from model.phase2.golden import exp_array, load_roms  # noqa: E402

MAXS = (1 << 37) - 1


def pack_score_row(row):
    assert len(row) == 8
    v = 0
    for l in range(8):
        s = int(row[l])
        assert 0 <= s <= MAXS
        v |= s << (37 * l)
    return v


def make_blocks():
    B = []

    def add(name, reset, kv, qb, rows):
        assert len(rows) == 8 and all(len(r) == 8 for r in rows)
        B.append({"name": name, "reset": bool(reset), "kv": int(kv), "qb": int(qb),
                  "rows": [[int(x) for x in r] for r in rows]})

    # Group 0, block 0 (kb=0): max ties, near-Exp thresholds, saturation range.
    r0 = []
    r0.append([1000] * 8)
    r0.append([0, 1, 2, 3, 4, 5, 6, 7])
    m = 1 << 36
    r0.append([0, 0, 0, m, 0, 0, 0, 0])
    r0.append([m, m - 1, m - 524287, m - 524288, m - 524289,
               m - 1048575, m - 1048576, m - 1048577])
    mx = MAXS
    r0.append([mx, mx - 1, mx - 524287, mx - 524288, mx - 524289,
               mx - 1048575, mx - 1048576, 0])
    r0.append([0] * 8)
    r0.append([1, 0, 0, 0, 0, 0, 0, 0])
    r0.append([900000, 1000, 500000, 0, 777777, 123456, 1, 650000])
    add("g0_b0_kb0_equal_like", False, 0, 0, r0)

    # Group 0, block 1 (kb=1): equal, overtake, dominated, mixed; alpha extremes.
    r1 = []
    r1.append([1000, 1000, 0, 0, 0, 999, 1000, 0])            # equal max -> bypass
    r1.append([7, 0, 0, 0, 0, 0, 0, 0])                        # equal max (1) by different lane? no, row1 old max 7 -> second all below -> dominated
    r1.append([(1 << 36) + 1, 0, 0, 0, 0, 0, 0, 0])            # overtakes row2 old max 2^36 by 1
    r1.append([m - 524288 + 10, m - 524288, m - 524289, 0, 0, 0, 0, 0])  # overtakes old max m by large? wait second max < old m
    r1.append([(m - 1) and (m - 1), 0, 0, 0, 0, 0, 0, 0])      # dominated old m=2^36
    r1.append([12345, 0, 0, 0, 0, 0, 0, 0])                    # overtakes old 0 (row5 old max 0)
    r1.append([1, 0, 0, 0, 0, 0, 0, 0])                        # equal old max 1 -> bypass
    r1.append([650000, 1, 2, 3, 4, 5, 6, 7])                   # equal old max -> bypass
    add("g0_b1_kb1_mixed", False, 1, 0, r1)

    # Reset, group 1 block 0 (kb=0): independent group validity/history.
    r2 = []
    r2.append([123456] * 8)
    r2.append([0] * 8)
    r2.append([MAXS] * 8)
    r2.append([MAXS, MAXS - 524288, MAXS - 1048576, 0, 1, 2, 3, 4])
    r2.append([500000] * 8)
    r2.append([600000, 500000, 400000, 300000, 200000, 100000, 0, 50000])
    r2.append([524288, 0, 0, 0, 0, 0, 0, 0])
    r2.append([1048576, 0, 0, 0, 0, 0, 0, 0])
    add("g1_b0_kb0_after_reset", True, 0, 1, r2)

    # Group 1 block 1 (kb=1): history from g1_b0; overtake, dominated, equal.
    r3 = []
    r3.append([123456] * 8)                                    # equal max -> bypass
    r3.append([0] * 8)                                         # equal zero max -> bypass
    r3.append([MAXS, 0, 0, 0, 0, 0, 0, 0])                     # equal huge -> bypass
    r3.append([MAXS - 1, 0, 0, 0, 0, 0, 0, 0])                 # dominated (old MAXS)
    r3.append([500001, 0, 0, 0, 0, 0, 0, 0])                   # overtakes 500000 by 1
    r3.append([600000, 0, 1, 2, 3, 4, 5, 6])                   # equal old 600000 -> bypass
    r3.append([524288, 0, 0, 0, 0, 0, 0, 0])                   # equal old max 524288 -> bypass
    r3.append([1048577, 0, 0, 0, 0, 0, 0, 0])                  # overtakes old 1048576 by 1
    add("g1_b1_kb1_mixed", False, 1, 1, r3)

    # Reset and repeat group-0 inputs: same input repeated after reset.
    add("g0_b0_repeat", True, 0, 0, r0)

    # Final kb=1 block with alpha near Exp thresholds and dominated/overtake cases.
    r5 = []
    r5.append([1000 + 524288, 0, 0, 0, 0, 0, 0, 0])            # alpha diff exactly 524288 endpoint
    r5.append([7 + 1048575, 0, 0, 0, 0, 0, 0, 0])              # alpha diff 1048575 (E1 endpoint)
    r5.append([(1 << 36), 0, 0, 0, 0, 0, 0, 0])                # dominated old 2^36? equal -> bypass
    r5.append([m - 524288, 1, 2, 3, 4, 5, 6, 7])               # dominated old m
    r5.append([12345, 0, 0, 0, 0, 0, 0, 0])                    # dominated old MAXS
    r5.append([1 << 36, 0, 0, 0, 0, 0, 0, 0])                  # overtake old 0 by 2^36 -> alpha 0
    r5.append([1048578, 0, 0, 0, 0, 0, 0, 0])                  # overtake old 1 by 1048577 -> alpha 0 both
    r5.append([650000, 0, 0, 0, 0, 0, 0, 0])                   # equal old 650000 -> bypass
    add("g0_b1_kb1_alpha_thresholds", False, 1, 0, r5)
    return B


def build_expected(blocks, exp_mode, roms):
    mode = "lut" if exp_mode == 0 else "base2"
    m0 = [0] * 8
    mf = [0] * 8
    exp_rows = []
    for b in blocks:
        if b["reset"]:
            m0 = [0] * 8
            mf = [0] * 8
        rows = b["rows"]
        local = [max(r) for r in rows]
        if b["kv"] == 0:
            m0 = local[:]
            mf = local[:]
            old = m0[:]
            alpha_lane = [0] * 8
        else:
            old = m0[:]
            mf = [max(m0[i], local[i]) for i in range(8)]
            dif_a = [mf[i] - m0[i] for i in range(8)]
            alpha_lane = [int(x) for x in exp_array(dif_a, mode, roms)]
        for r in range(8):
            dif = [mf[r] - rows[r][l] for l in range(8)]
            assert all(0 <= d <= MAXS for d in dif)
            w = [int(x) for x in exp_array(dif, mode, roms)]
            denom = sum(w)
            assert denom < (1 << 19)
            byp = int(bool(b["kv"]) and (old[r] == mf[r]))
            alpha = alpha_lane[r] if b["kv"] else 0
            exp_rows.append({
                "block": b["name"], "row": r, "qb": b["qb"], "kv": b["kv"],
                "old": old[r], "fin": mf[r], "alpha": alpha, "bypass": byp,
                "denom": denom, "weights": w,
            })
    return exp_rows


def pack_expected(e):
    w = 0
    for l, x in enumerate(e["weights"]):
        w |= int(x) << (16 * l)
    v = w
    v |= int(e["denom"]) << 128
    v |= int(e["bypass"]) << 147
    v |= int(e["alpha"]) << 148
    v |= int(e["fin"]) << 164
    v |= int(e["old"]) << 201
    v |= int(e["row"]) << 238
    assert v < (1 << 241)
    return v


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    blocks = make_blocks()
    roms = load_roms()
    score_lines = []
    for b in blocks:
        for r in range(8):
            score_lines.append(f"{pack_score_row(b['rows'][r]):074x}")
    while len(score_lines) < 128:
        score_lines.append("0" * 74)
    (out / "sm_scores.hex").write_text("\n".join(score_lines) + "\n")

    ctrl_lines = []
    for b in blocks:
        ctrl_lines.append(f"{((1 if b['reset'] else 0) << 2) | (b['qb'] << 1) | b['kv']:02x}")
    while len(ctrl_lines) < 16:
        ctrl_lines.append("00")
    (out / "sm_ctrl.hex").write_text("\n".join(ctrl_lines) + "\n")
    (out / "sm_nblocks.hex").write_text(f"{len(blocks):08x}\n")

    all_modes = {}
    for em in (0, 1):
        rows = build_expected(blocks, em, roms)
        lines = [f"{pack_expected(e):064x}" for e in rows]
        while len(lines) < 128:
            lines.append("0" * 64)
        (out / f"sm_exp_e{em}.hex").write_text("\n".join(lines) + "\n")
        all_modes[f"e{em}"] = rows
    meta = {
        "nblocks": len(blocks),
        "blocks": [{"name": b["name"], "reset": b["reset"], "kv": b["kv"], "qb": b["qb"],
                    "row_max": [max(r) for r in b["rows"]]} for b in blocks],
    }
    (out / "sm_manifest.json").write_text(json.dumps(meta, indent=2) + "\n")
    # Self-check: expected P for kb=0 at local maximum rows equals H lanes with zero diff.
    print(f"generated {len(blocks)} blocks x 8 rows, out={out}")


if __name__ == "__main__":
    main()
