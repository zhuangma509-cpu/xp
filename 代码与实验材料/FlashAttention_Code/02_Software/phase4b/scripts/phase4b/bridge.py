#!/usr/bin/env python3
"""Phase 4B section 6: software-only check of old online Softmax interface.
Uses actual results/tile4.npy outputs; no full-chip RTL integration is claimed.
"""
from __future__ import annotations
import csv, json, math, sys
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "model"))
import fp8_model as FP8

MASK43 = (1 << 43) - 1
SIGN43 = 1 << 42
MAX37 = (1 << 37) - 1
E0_LIMIT = 524289
E1_LIMIT = 1048577
E0_THRESH = 524288
E1_THRESH = 1048576


def rne_div_vec(num: np.ndarray, den) -> np.ndarray:
    num = np.asarray(num, dtype=np.int64)
    den = np.asarray(den, dtype=np.int64)
    q = num // den
    r = num % den
    up = (2 * r > den) | ((2 * r == den) & ((q & 1) == 1))
    return (q + up.astype(np.int64)).astype(np.int64)


def rne_shift2_vec(x: np.ndarray) -> np.ndarray:
    x = np.asarray(x, dtype=np.int64)
    q = x >> 2
    r = x & 3
    up = (r > 2) | ((r == 2) & ((q & 1) == 1))
    return (q + up.astype(np.int64)).astype(np.int64)


def rne_shift2_one(x: int) -> int:
    q = x >> 2
    r = x & 3
    up = 1 if (r > 2 or (r == 2 and (q & 1))) else 0
    return q + up


def load_roms():
    lut = np.array([int(t, 16) for t in (ROOT / "model/phase4a_rom_lut.hex").read_text().split()], dtype=np.int64)
    b2 = np.array([int(t, 16) for t in (ROOT / "model/phase4a_rom_base2.hex").read_text().split()], dtype=np.int64)
    assert lut.size == 256 and b2.size == 256
    return {"lut": lut, "base2": b2}


def exp_old_vec(d: np.ndarray, exp_mode: str, roms: dict):
    d = np.asarray(d, dtype=np.int64)
    if d.size and int(d.min()) < 0:
        raise ValueError("negative d")
    if exp_mode == "E0":
        oor = d > E0_THRESH
        ds = np.where(oor, 0, d)
        idx = rne_div_vec(255 * ds, E0_THRESH)
        out = np.where(oor, 0, roms["lut"][idx]).astype(np.int64)
    else:
        oor = d >= E1_THRESH
        ds = np.where(oor, 0, d)
        t = rne_div_vec(ds * 94548, 1 << 24)
        j = t & 255
        k = t >> 8
        den = np.left_shift(np.int64(1), k)
        out = np.where(oor, 0, rne_div_vec(roms["base2"][j], den)).astype(np.int64)
    return out, oor


def sex43(x: int) -> int:
    return int(x) & MASK43


def sub43(a: int, b: int) -> int:
    d = (sex43(a) - sex43(b)) & MASK43
    return d - (1 << 43) if d >= SIGN43 else d


def directed_tests(roms: dict) -> list[dict]:
    rows = []
    # 18->16 RNE ties: low two bits == 2, q even/odd.
    for d18 in [1002, 1006, 10, 14, 524288 * 4 + 2, 524288 * 4 + 6]:
        got = rne_shift2_one(d18)
        q = d18 >> 2
        exp = q + (1 if ((d18 & 3) == 3 or ((d18 & 3) == 2 and (q & 1))) else 0)
        rows.append({"test": "rne_tie_18_to_16", "d18": d18, "d16": got,
                     "expected": exp, "ok": got == exp})
    # Exp zero-region boundaries both sides and equality.
    for exp_mode, thresh, limit in [("E0", E0_THRESH, E0_LIMIT), ("E1", E1_THRESH, E1_LIMIT)]:
        for d in [thresh - 1, thresh, thresh + 1, limit, limit + 1]:
            clamped = min(d, limit)
            out, oor = exp_old_vec(np.array([d]), exp_mode, roms)
            out_c, oor_c = exp_old_vec(np.array([clamped]), exp_mode, roms)
            out = int(out[0]); out_c = int(out_c[0]); clampsame = bool(out == out_c)
            rows.append({"test": f"{exp_mode}_zero_boundary", "d16": d, "clamped": clamped,
                         "old_out_uq1_15": out, "clamped_out": out_c,
                         "out_of_range_zero": bool(oor[0]),
                         "clamp_preserves_output": clampsame,
                         "high_precision": math.exp(-d / 65536.0),
                         "ok": clampsame and bool(oor[0]) == (d > thresh if exp_mode == "E0" else d >= thresh)})
    # Ties inside Exp rounding.
    # E0 index tie: 255*d mod 524288 == 262144 (solution 262144 below threshold).
    d_tie = (262144 * pow(255, -1, 524288)) % 524288
    num = 255 * d_tie
    assert num % 524288 == 262144
    out, _ = exp_old_vec(np.array([d_tie]), "E0", roms)
    idx = int(rne_div_vec(np.array([num]), 524288)[0])
    q0 = num // 524288
    exp_idx = q0 + (q0 & 1)
    rows.append({"test": "E0_idx_tie", "d16": d_tie, "idx": idx,
                 "expected_idx": exp_idx, "old_out_uq1_15": int(out[0]),
                 "ok": idx == exp_idx})
    # E1 scaling tie has no legal d<1048576 (congruence residue is 2097152);
    # E1 final RNE(rom/2^k) ties exist for both even/odd quotient parity.
    for d_tie in (45516, 46580):
        out, _ = exp_old_vec(np.array([d_tie]), "E1", roms)
        t = int(rne_div_vec(np.array([d_tie * 94548]), 1 << 24)[0])
        j = t & 255
        k = t >> 8
        den = 1 << k
        rv = int(roms["base2"][j])
        q = rv // den
        r = rv % den
        exp_out = q + (1 if (2 * r > den or (2 * r == den and (q & 1))) else 0)
        rows.append({"test": "E1_out_rne_tie", "d16": d_tie, "j": j, "k": k,
                     "rom_val": rv, "rem": r, "old_out_uq1_15": int(out[0]),
                     "expected_out": exp_out, "ok": int(out[0]) == exp_out})
    # Cross-block max equality and both orderings.
    # S0 max == S1 max; S1 max < m0; S1 max > m0.
    syn = [
        ("cross_max_equal", [1000, 0, 0, 0, 0, 0, 0, 0], [0, 0, 0, 1000, 0, 0, 0, 0]),
        ("cross_m1_eq_m0_below", [1000, 0, 0, 0, 0, 0, 0, 0], [0, 0, 0, 900, 0, 0, 0, 0]),
        ("cross_m1_gt_m0", [900, 0, 0, 0, 0, 0, 0, 0], [0, 0, 0, 1000, 0, 0, 0, 0]),
    ]
    for name, s0, s1 in syn:
        s0a = np.array(s0, dtype=np.int64); s1a = np.array(s1, dtype=np.int64)
        m0 = int(s0a.max()); m1 = max(m0, int(s1a.max()))
        diffs = [sub43(m0, int(x)) for x in s0a] + [sub43(m1, int(x)) for x in s1a] + [sub43(m1, m0)]
        rows.append({"test": f"cross_{name}", "m0": m0, "m1": m1,
                     "d18": diffs, "all_nonnegative": all(d >= 0 for d in diffs),
                     "cross_delta": diffs[-1], "ok": all(d >= 0 for d in diffs)})
    return rows


def main():
    S = np.load(ROOT / "results" / "tile4.npy").astype(np.int64)
    assert S.shape == (2, 200, 16, 16)
    roms = load_roms()
    scopes = [("old152", 0, 152), ("fresh48", 152, 200), ("all200", 0, 200)]
    modes = [(0, "direct"), (1, "mid")]
    csv_rows = []
    summary = {"scores_source": "results/tile4.npy", "scopes": {}, "online_softmax": {},
               "directed": [], "v_roundtrip_256": {}}

    # 1) old 37-bit UQ21.16 score-interface compatibility.
    for mi, mname in modes:
        summary["scopes"][mname] = {}
        for sname, lo, hi in scopes:
            A = S[mi, lo:hi].ravel()
            n = int(A.size)
            neg = int((A < 0).sum())
            nongrid = int((A % 4 != 0).sum())
            nonneg = A[A >= 0]
            raw_gt = int((nonneg > MAX37).sum())
            shifted = rne_shift2_vec(nonneg)
            high_ov = int((shifted > MAX37).sum())
            rec = {"mode": mname, "scope": sname, "n_scores": n,
                   "negative": neg, "high_overflow_after_rne": high_ov,
                   "raw_gt_MAX37_before_rne": raw_gt,
                   "non_grid_18_to_16": nongrid,
                   "max_shifted_raw": int(shifted.max()) if shifted.size else None,
                   "min_raw": int(A.min()), "max_raw": int(A.max())}
            summary["scopes"][mname][sname] = rec
            csv_rows.append({"section": "score_interface", "mode": mname, "scope": sname,
                             "exp_mode": "", "n": n, "metric1_negative": neg,
                             "metric2_high_overflow": high_ov,
                             "metric3_non_grid": nongrid,
                             "metric4_raw_gt_MAX37": raw_gt,
                             "details": json.dumps({k: rec[k] for k in
                                 ["max_shifted_raw", "min_raw", "max_raw"]})})
    exp_old = summary["scopes"]
    assert exp_old["direct"]["old152"]["high_overflow_after_rne"] == 512
    assert exp_old["mid"]["old152"]["negative"] == 19458
    assert exp_old["mid"]["old152"]["non_grid_18_to_16"] == 421

    # 2) Two online-Softmax blocks: 16 rows, keys 0..7 block0, 8..15 block1.
    # Per row: 8 block0 diffs + 8 block1 diffs + 1 cross-block delta = 17.
    for mi, mname in modes:
        A = S[mi]  # [200,16,16]
        # Vectorized row gather through explicit per-row 43-bit sign-extended subtraction.
        d18_rows = []
        cross_equal_rows = 0
        cross_zero_rows = 0
        for idx in range(200):
            for r in range(16):
                srow = [int(x) for x in A[idx, r]]
                m0 = max(srow[:8])
                m1 = max(m0, max(srow[8:]))
                ds = [sub43(m0, x) for x in srow[:8]]
                ds += [sub43(m1, x) for x in srow[8:16]]
                ds.append(sub43(m1, m0))
                assert all(d >= 0 for d in ds), (mname, idx, r, ds)
                if max(srow[:8]) == max(srow[8:]):
                    cross_equal_rows += 1
                if ds[-1] == 0:
                    cross_zero_rows += 1
                d18_rows.append(ds)
        d18 = np.array(d18_rows, dtype=np.int64)
        assert d18.shape == (200 * 16, 17)
        diffs = d18.ravel()
        assert diffs.size == 54400
        d16 = rne_shift2_vec(diffs)
        non_grid_diffs = int((diffs % 4 != 0).sum())
        max_d18 = int(diffs.max())
        max_d16 = int(d16.max())
        summary["online_softmax"][mname] = {
            "rows": 200 * 16, "diffs_per_row": 17, "n_diffs": int(diffs.size),
            "all_nonnegative_after_sext43_sub": True,
            "cross_block_max_equal_rows": cross_equal_rows,
            "cross_delta_zero_rows": cross_zero_rows,
            "non_grid_18_to_16_diffs": non_grid_diffs,
            "max_d18_raw": max_d18, "max_d16_raw": max_d16,
            "max_d16_fits_37bit": bool(max_d16 <= MAX37),
            "exps": {},
        }
        ideal_d16 = np.exp(-d16.astype(np.float64) / 65536.0)
        ideal_d18 = np.exp(-diffs.astype(np.float64) / 262144.0)
        for exp_mode, limit, thresh in [("E0", E0_LIMIT, E0_THRESH), ("E1", E1_LIMIT, E1_THRESH)]:
            clamped = np.minimum(d16, limit)
            n_clamped = int((d16 > limit).sum())
            out, oor = exp_old_vec(clamped, exp_mode, roms)
            out_unclamped, oor_unclamped = exp_old_vec(d16, exp_mode, roms)
            clamp_same = bool(np.array_equal(out, out_unclamped))
            assert clamp_same
            real = out.astype(np.float64) / 32768.0
            err16 = real - ideal_d16
            err18 = real - ideal_d18
            zero_count = int((out == 0).sum())
            # zero-region comparison counts on original unclamped d16
            zero_region = d16 > thresh if exp_mode == "E0" else d16 >= thresh
            rec = {
                "n_diffs": int(diffs.size), "clamp_limit": limit,
                "n_clamped": n_clamped,
                "clamp_preserves_old_output": clamp_same,
                "zero_region_rule": "d16 > 524288" if exp_mode == "E0" else "d16 >= 1048576",
                "zero_region_count": int(zero_region.sum()),
                "old_out_of_range_zero_count": int(oor.sum()),
                "old_output_zero_count": zero_count,
                "old_output_nonzero_count": int((out != 0).sum()),
                "old_output_max_code": int(out.max()),
                "error_vs_ideal_from_d16_mae": float(np.mean(np.abs(err16))),
                "error_vs_ideal_from_d16_rmse": float(np.sqrt(np.mean(err16 * err16))),
                "error_vs_ideal_from_d16_max_abs": float(np.max(np.abs(err16))),
                "error_vs_ideal_from_d18_mae": float(np.mean(np.abs(err18))),
                "error_vs_ideal_from_d18_max_abs": float(np.max(np.abs(err18))),
                "mean_bias_vs_ideal_d16": float(np.mean(err16)),
            }
            summary["online_softmax"][mname]["exps"][exp_mode] = rec
            csv_rows.append({"section": "softmax_exp", "mode": mname, "scope": "all200",
                             "exp_mode": exp_mode, "n": int(diffs.size),
                             "metric1_negative": 0, "metric2_high_overflow": int(zero_region.sum()),
                             "metric3_non_grid": non_grid_diffs, "metric4_raw_gt_MAX37": n_clamped,
                             "details": json.dumps(rec)})

    # 3) Directed supplements.
    directed = directed_tests(roms)
    summary["directed"] = directed
    for r in directed:
        rec = {k: v for k, v in r.items() if k not in ("test", "d18")}
        csv_rows.append({"section": "directed", "mode": "", "scope": "",
                         "exp_mode": r["test"], "n": 1,
                         "metric1_negative": "", "metric2_high_overflow": "",
                         "metric3_non_grid": "", "metric4_raw_gt_MAX37": "",
                         "details": json.dumps(rec)})
    assert all(r["ok"] for r in directed)

    # 4) V FP8 decoded values -> old UQ8.8 (1/256) rounding and 256.0 overflow note.
    codes = np.load(ROOT / "results" / "codes.npy")
    raw200, meta = FP8.load_cases()
    v_codes = codes[:, 2]
    v_raw_orig = raw200[:, 2].astype(np.int64)
    vnan, vscaled512 = FP8.decode_e4_array(v_codes)
    assert not vnan.any()
    # Real = scaled512/512; old UQ8.8 raw = RNE(real*256) = RNE(scaled512/2).
    half = vscaled512
    q = half >> 1
    r = half & 1
    # tie when r==1 and denominator=2: round to even
    up = (r == 1) & ((q & 1) == 1)
    v_old_raw = q + up.astype(np.int64)
    v_non_grid = int((r == 1).sum())
    overflow256 = int((v_old_raw > 65535).sum())
    code256 = int((v_codes == 0x78).sum())
    v_summary = {}
    for sname, lo, hi in scopes:
        vr = v_old_raw[lo:hi].ravel()
        orig = v_raw_orig[lo:hi].ravel()
        df = vr - orig
        v_summary[sname] = {
            "n": int(vr.size), "code_0x78_value256_count": int((v_codes[lo:hi] == 0x78).sum()),
            "old_uq8_8_raw_gt_65535_count": int((vr > 65535).sum()),
            "value_256_overflow_count": int((v_old_raw[lo:hi] > 65535).sum()),
            "non_grid_at_1_256_count": int((r[lo:hi] == 1).sum()),
            "roundtrip_raw_diff_from_original_min": int(df.min()),
            "roundtrip_raw_diff_from_original_max": int(df.max()),
            "roundtrip_raw_abs_mean": float(np.mean(np.abs(df))),
            "roundtrip_raw_abs_max": int(np.max(np.abs(df))),
            "roundtrip_real_abs_max": float(np.max(np.abs(df)) / 256.0),
        }
        csv_rows.append({"section": "v_uq8_8_rounding", "mode": "", "scope": sname,
                         "exp_mode": "", "n": int(vr.size),
                         "metric1_negative": "", "metric2_high_overflow": int((vr > 65535).sum()),
                         "metric3_non_grid": int((r[lo:hi] == 1).sum()),
                         "metric4_raw_gt_MAX37": "", "details": json.dumps(v_summary[sname])})
    summary["v_roundtrip_256"] = v_summary
    summary["note"] = ("Software-only old-interface check using actual tile4 outputs. "
                       "No full-chip RTL integration; no V/PV/online-Softmax RTL modification.")
    out = ROOT / "reports" / "bridge.csv"
    with out.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["section", "mode", "scope", "exp_mode", "n",
                                          "metric1_negative", "metric2_high_overflow",
                                          "metric3_non_grid", "metric4_raw_gt_MAX37", "details"],
                           lineterminator="\n")
        w.writeheader()
        w.writerows(csv_rows)
    (ROOT / "reports" / "bridge.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"scopes": summary["scopes"], "online_softmax": summary["online_softmax"],
                      "v_roundtrip_256": summary["v_roundtrip_256"],
                      "directed_all_ok": all(r["ok"] for r in directed)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
