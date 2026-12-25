#!/usr/bin/env python3
"""Phase 4A exact integer fixed-point quantization model (V4-RH, two Exp modes).

All arithmetic uses Python int / NumPy int64. No float is used in the model.
Quantization follows qa4a/configs.csv and the Phase 4A taskbook semantics.
"""
from __future__ import annotations

import csv
import hashlib
from pathlib import Path

import numpy as np

H = 32768
LUT_THRESH = 524288
BASE2_THRESH = 1048576
BASE2_LOG2E_Q16 = 94548
D_SHIFT = 14
U_SHIFT = 15

ROOT = Path(__file__).resolve().parents[2]


def rne_int(n: int, d: int) -> int:
    q, r = divmod(n, d)
    return q + (1 if (2 * r > d or (2 * r == d and (q & 1) == 1)) else 0)


def rne_np(n, d):
    n = np.asarray(n, dtype=np.int64)
    q = n // d
    r = n - q * d
    return q + ((2 * r > d) | ((2 * r == d) & ((q & 1) == 1)))


def quantize_np(x, f0: int, ib: int, fb: int, rounding: str):
    """Quantize non-negative raw UQ(*,f0) code to UQ(ib,fb), return narrow, backfill, sat."""
    x = np.asarray(x, dtype=np.int64)
    s = 1 << (f0 - fb)
    q = x // s
    if rounding == "rne":
        r = x - q * s
        q = q + ((2 * r > s) | ((2 * r == s) & ((q & 1) == 1))).astype(np.int64)
    elif rounding != "floor":
        raise ValueError(f"bad rounding {rounding}")
    m = (1 << (ib + fb)) - 1
    sat = q > m
    narrow = np.where(sat, m, q)
    backfill = narrow * s
    return narrow.astype(np.int64), backfill.astype(np.int64), sat.astype(bool)


def quantize_int(x: int, f0: int, ib: int, fb: int, rounding: str):
    x = int(x)
    s = 1 << (f0 - fb)
    q, r = divmod(x, s)
    if rounding == "rne" and (2 * r > s or (2 * r == s and (q & 1) == 1)):
        q += 1
    elif rounding not in ("rne", "floor"):
        raise ValueError(rounding)
    m = (1 << (ib + fb)) - 1
    sat = q > m
    if sat:
        q = m
    return q, q * s, sat


def parse_config(row: dict) -> dict:
    site = row["site"]
    cfg = {
        "config": row["config"],
        "site": site,
        "int_bits": int(row["int_bits"]),
        "frac_bits": row["frac_bits"],
        "rounding": row["rounding"],
    }
    if site == "MIX":
        digits = row["frac_bits"].strip()
        assert len(digits) == 3 and digits.isdigit(), row
        cfg["mix"] = {"Q": int(digits[0]), "K": int(digits[1]), "V": int(digits[2])}
        cfg["frac_bits"] = int(digits)
    else:
        cfg["frac_bits"] = int(row["frac_bits"])
    return cfg


def exp_detail(d_raw, mode: str, roms: dict):
    d = np.asarray(d_raw, dtype=np.int64)
    if d.size and int(d.min()) < 0:
        raise ValueError("negative d_raw")
    if mode == "lut":
        oor = d > LUT_THRESH
        ds = np.where(oor, 0, d)
        idx = rne_np(255 * ds, LUT_THRESH)
        val = roms["lut"][idx]
        out = np.where(oor, 0, val).astype(np.int64)
        rounded_zero = (~oor) & (out == 0)
    elif mode == "base2":
        oor = d >= BASE2_THRESH
        ds = np.where(oor, 0, d)
        t = rne_np(ds * BASE2_LOG2E_Q16, 1 << 24)
        j = t & 255
        k = t >> 8
        out = rne_np(roms["base2"][j], np.left_shift(np.int64(1), k))
        out = np.where(oor, 0, out).astype(np.int64)
        rounded_zero = (~oor) & (out == 0)
    else:
        raise ValueError(mode)
    return out, {
        "out_of_range_zero": int(oor.sum()),
        "rounded_zero": int(rounded_zero.sum()),
        "input_zero": int((d == 0).sum()),
        "max_d": int(d.max()) if d.size else 0,
    }


def exp_np(d_raw, mode: str, roms: dict):
    return exp_detail(d_raw, mode, roms)[0]


def exp_int(d: int, mode: str, roms_lists: dict) -> int:
    d = int(d)
    if d < 0:
        raise ValueError("negative d_raw")
    if mode == "lut":
        if d > LUT_THRESH:
            return 0
        idx = rne_int(255 * d, LUT_THRESH)
        return int(roms_lists["lut"][idx])
    if d >= BASE2_THRESH:
        return 0
    t = rne_int(d * BASE2_LOG2E_Q16, 1 << 24)
    j = t & 255
    k = t >> 8
    return rne_int(int(roms_lists["base2"][j]), 1 << k)


def load_roms(root: Path | None = None) -> dict:
    d = Path(root or ROOT) / "rtl" / "phase2"
    out = {}
    for key in ("lut", "base2"):
        vals = [int(x, 16) for x in (d / f"rom_{key}.hex").read_text().split()]
        if len(vals) != 256:
            raise ValueError(f"rom_{key}.hex has {len(vals)} entries")
        out[key] = np.asarray(vals, dtype=np.int64)
    return out


def roms_lists(roms: dict) -> dict:
    return {k: [int(x) for x in roms[k]] for k in ("lut", "base2")}


def load_cases(qdir: Path | None = None):
    qdir = Path(qdir or ROOT / "qa4a")
    with (qdir / "cases.csv").open(encoding="utf-8-sig", newline="") as f:
        cs = list(csv.DictReader(f))
    a = np.load(qdir / "qkv.npy", allow_pickle=False)
    return cs, a


def load_configs(qdir: Path | None = None):
    qdir = Path(qdir or ROOT / "qa4a")
    with (qdir / "configs.csv").open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    cfgs = [parse_config(r) for r in rows]
    return rows, cfgs


def sha_matrix(a) -> str:
    return hashlib.sha256(np.asarray(a, dtype=">u2").tobytes()).hexdigest()


def _input_target(cfg: dict, name: str):
    site = cfg["site"]
    if site == "MIX":
        return cfg["mix"][name]
    if site == "QKV":
        return cfg["frac_bits"]
    if site in ("Q", "K", "V"):
        return cfg["frac_bits"] if site == name else None
    return None


def attention4a(q, k, v, cfg: dict, mode: str, roms: dict, detail: bool = False):
    q = np.asarray(q, dtype=np.int64)
    k = np.asarray(k, dtype=np.int64)
    v = np.asarray(v, dtype=np.int64)
    if q.shape != (16, 32) or k.shape != (16, 32) or v.shape != (16, 32):
        raise ValueError("expected 16x32 matrices")
    if min(int(q.min()), int(k.min()), int(v.min())) < 0 or max(int(q.max()), int(k.max()), int(v.max())) > 65535:
        raise ValueError("raw out of UQ8.8 range")
    site = cfg["site"]
    rounding = cfg["rounding"]
    ib = cfg["int_bits"]
    fb = cfg["frac_bits"]
    input_sats = {"Q": 0, "K": 0, "V": 0}
    q_used, k_used, v_used = q.copy(), k.copy(), v.copy()
    for name, arr in (("Q", q_used), ("K", k_used), ("V", v_used)):
        tgt = _input_target(cfg, name)
        if tgt is not None:
            _, bf, sat = quantize_np(arr, 8, ib, tgt, rounding)
            arr[...] = bf
            input_sats[name] = int(sat.sum())
    s_before = q_used @ k_used.T
    s_used = s_before.copy()
    s_sat = 0
    if site == "S":
        _, bf, sat = quantize_np(s_before, 16, ib, fb, rounding)
        s_used[...] = bf
        s_sat = int(sat.sum())
    s0 = s_used[:, :8]
    s1 = s_used[:, 8:]
    m0 = s0.max(axis=1)
    mf = np.maximum(m0, s1.max(axis=1))
    p0_raw, p0_exp = exp_detail(m0[:, None] - s0, mode, roms)
    p1_raw, p1_exp = exp_detail(mf[:, None] - s1, mode, roms)
    a_raw, a_exp = exp_detail(mf - m0, mode, roms)
    p0_used, p1_used, a_used = p0_raw.copy(), p1_raw.copy(), a_raw.copy()
    p_sat = 0
    a_sat = 0
    if site == "P":
        _, bf0, sat0 = quantize_np(p0_raw, 15, ib, fb, rounding)
        _, bf1, sat1 = quantize_np(p1_raw, 15, ib, fb, rounding)
        p0_used[...] = bf0
        p1_used[...] = bf1
        p_sat = int(sat0.sum()) + int(sat1.sum())
    if site == "A":
        _, bf, sat = quantize_np(a_raw, 15, ib, fb, rounding)
        a_used[...] = bf
        a_sat = int(sat.sum())
    d1 = p0_used.sum(axis=1)
    d2 = p1_used.sum(axis=1)
    u1 = p0_used @ v_used[:8]
    u2 = p1_used @ v_used[8:]
    d_pre = (d2 << 1) + rne_np(d1 * a_used, 1 << D_SHIFT)
    if np.any(d_pre <= 0):
        raise ValueError("D is not positive; wrap/zero denominator")
    u_pre = u2 + rne_np(u1 * a_used[:, None], 1 << U_SHIFT)
    d_used = d_pre.copy()
    u_used = u_pre.copy()
    d_sat = 0
    u_sat = 0
    if site == "D":
        _, bf, sat = quantize_np(d_pre, 16, ib, fb, rounding)
        d_used[...] = bf
        d_sat = int(sat.sum())
    if site == "U":
        _, bf, sat = quantize_np(u_pre, 23, ib, fb, rounding)
        u_used[...] = bf
        u_sat = int(sat.sum())
    if np.any(d_used <= 0):
        raise ValueError("quantized D is not positive")
    yraw = rne_np(u_used << 1, d_used[:, None])
    out_sat = int((yraw > 65535).sum())
    out = np.clip(yraw, 0, 65535).astype(np.int64)
    site_sat = int(sum(input_sats.values()) + s_sat + p_sat + a_sat + u_sat + d_sat)
    res = {
        "output": out,
        "site_sat": site_sat,
        "output_sat": out_sat,
        "sat_breakdown": {"Q": input_sats["Q"], "K": input_sats["K"], "V": input_sats["V"],
                          "S": s_sat, "P": p_sat, "A": a_sat, "U": u_sat, "D": d_sat},
    }
    if detail:
        res.update({
            "Q_used": q_used, "K_used": k_used, "V_used": v_used,
            "S_before": s_before, "S": s_used,
            "m0": m0, "mf": mf,
            "P0_raw": p0_raw, "P1_raw": p1_raw, "P0": p0_used, "P1": p1_used,
            "P0_exp": p0_exp, "P1_exp": p1_exp,
            "A_raw": a_raw, "A": a_used, "A_exp": a_exp,
            "D1": d1, "D2": d2, "U1": u1, "U2": u2,
            "D_pre": d_pre, "D": d_used, "U_pre": u_pre, "U": u_used,
            "Yraw": yraw,
        })
    return res


def attention4a_scalar(q, k, v, cfg: dict, mode: str, roms_lists: dict, detail: bool = False):
    """Pure-Python arbitrary-precision mirror for independent scalar checks."""
    q = [[int(x) for x in row] for row in q]
    k = [[int(x) for x in row] for row in k]
    v = [[int(x) for x in row] for row in v]
    site, ib, fb, rounding = cfg["site"], cfg["int_bits"], cfg["frac_bits"], cfg["rounding"]
    input_sats = {"Q": 0, "K": 0, "V": 0}

    def qmat(mat, name, f0):
        tgt = _input_target(cfg, name)
        if tgt is None:
            return [row[:] for row in mat]
        out = [[0] * 32 for _ in range(16)]
        for r in range(16):
            for c in range(32):
                _, bf, sat = quantize_int(mat[r][c], f0, ib, tgt, rounding)
                out[r][c] = bf
                input_sats[name] += int(sat)
        return out

    qu = qmat(q, "Q", 8)
    ku = qmat(k, "K", 8)
    vu = qmat(v, "V", 8)
    s_before = [[sum(qu[r][h] * ku[c][h] for h in range(32)) for c in range(16)] for r in range(16)]
    s_used = [row[:] for row in s_before]
    s_sat = 0
    if site == "S":
        for r in range(16):
            for c in range(16):
                _, bf, sat = quantize_int(s_before[r][c], 16, ib, fb, rounding)
                s_used[r][c] = bf
                s_sat += int(sat)
    out_mat = [[0] * 32 for _ in range(16)]
    p_sat = a_sat = u_sat = d_sat = out_sat = 0
    st = {key: [] for key in ("S_before", "S", "m0", "mf", "P0_raw", "P1_raw", "P0", "P1",
                              "A_raw", "A", "D1", "D2", "U1", "U2", "D_pre", "D", "U_pre", "U", "Yraw")} if detail else None
    for qb in range(2):
        for r in range(8):
            gi = qb * 8 + r
            s0 = s_used[gi][:8]
            s1 = s_used[gi][8:]
            m0 = max(s0)
            mf = max(m0, max(s1))
            p0_raw = [exp_int(m0 - x, mode, roms_lists) for x in s0]
            p1_raw = [exp_int(mf - x, mode, roms_lists) for x in s1]
            a_raw = exp_int(mf - m0, mode, roms_lists)
            p0 = p0_raw[:]
            p1 = p1_raw[:]
            a = a_raw
            if site == "P":
                for j in range(8):
                    _, p0[j], sat = quantize_int(p0[j], 15, ib, fb, rounding)
                    p_sat += int(sat)
                    _, p1[j], sat = quantize_int(p1[j], 15, ib, fb, rounding)
                    p_sat += int(sat)
            if site == "A":
                _, a, sat = quantize_int(a_raw, 15, ib, fb, rounding)
                a_sat += int(sat)
            d1 = sum(p0)
            d2 = sum(p1)
            u1 = [sum(p0[j] * vu[j][c] for j in range(8)) for c in range(32)]
            u2 = [sum(p1[j] * vu[8 + j][c] for j in range(8)) for c in range(32)]
            d_pre = 2 * d2 + rne_int(d1 * a, 1 << D_SHIFT)
            if d_pre <= 0:
                raise ValueError("D is not positive; wrap/zero denominator")
            u_pre = [u2[c] + rne_int(u1[c] * a, 1 << U_SHIFT) for c in range(32)]
            d = d_pre
            u = u_pre[:]
            if site == "D":
                _, d, sat = quantize_int(d_pre, 16, ib, fb, rounding)
                d_sat += int(sat)
            if site == "U":
                for c in range(32):
                    _, u[c], sat = quantize_int(u_pre[c], 23, ib, fb, rounding)
                    u_sat += int(sat)
            if d <= 0:
                raise ValueError("quantized D is not positive")
            yraw = [rne_int(u[c] << 1, d) for c in range(32)]
            for c in range(32):
                if yraw[c] > 65535:
                    out_sat += 1
                out_mat[gi][c] = min(65535, yraw[c])
            if detail:
                st["S_before"].extend([s_before[gi][0:8], s_before[gi][8:16]])
                st["S"].extend([s_used[gi][0:8], s_used[gi][8:16]])
                st["m0"].append(m0)
                st["mf"].append(mf)
                st["P0_raw"].append(p0_raw)
                st["P1_raw"].append(p1_raw)
                st["P0"].append(p0)
                st["P1"].append(p1)
                st["A_raw"].append(a_raw)
                st["A"].append(a)
                st["D1"].append(d1)
                st["D2"].append(d2)
                st["U1"].append(u1)
                st["U2"].append(u2)
                st["D_pre"].append(d_pre)
                st["D"].append(d)
                st["U_pre"].append(u_pre)
                st["U"].append(u)
                st["Yraw"].append(yraw)
    site_sat = int(sum(input_sats.values()) + s_sat + p_sat + a_sat + u_sat + d_sat)
    res = {"output": np.asarray(out_mat, dtype=np.int64), "site_sat": site_sat,
           "output_sat": out_sat,
           "sat_breakdown": {"Q": input_sats["Q"], "K": input_sats["K"], "V": input_sats["V"],
                             "S": s_sat, "P": p_sat, "A": a_sat, "U": u_sat, "D": d_sat}}
    if detail:
        res["detail"] = st
    return res


def reciprocal_check(q, k, v, cfg: dict, mode: str, roms: dict):
    """Check golden hardware reciprocal/estimate/correction path against direct RNE for a case."""
    det = attention4a(q, k, v, cfg, mode, roms, detail=True)
    U, D = det["U"], det["D"]
    n = U << 1
    rcp = np.left_shift(np.int64(1), 36) // D[:, None]
    q0 = (U * rcp) >> 35
    r0 = n - q0 * D[:, None]
    ok_r0 = bool(np.all((r0 >= 0) & (r0 < 2 * D[:, None])))
    corr = r0 >= D[:, None]
    qq = q0 + corr
    rr = r0 - np.where(corr, D[:, None], 0)
    y_est = qq + (2 * rr > D[:, None]).astype(np.int64) + ((2 * rr == D[:, None]) & ((qq & 1) == 1)).astype(np.int64)
    y_direct = rne_np(n, D[:, None])
    return bool(ok_r0 and np.array_equal(y_est, y_direct)), int(np.count_nonzero(y_est != y_direct)), int((~((r0 >= 0) & (r0 < 2 * D[:, None]))).sum())
