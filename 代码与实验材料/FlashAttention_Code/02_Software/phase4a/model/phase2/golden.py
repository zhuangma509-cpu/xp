#!/usr/bin/env python3
"""Bit-exact integer golden model for Phase-2 FlashAttention (unscaled, no mask).

Two independent code paths share the same ROM contents:
  * vectorised NumPy int64 path (proved range: every intermediate < 2^63)
  * pure-Python arbitrary-precision scalar path for cross-checking

All quantisation uses round-to-nearest-even (RNE); reciprocal estimate and
quotient estimate are floor. No float arithmetic is used in the model except
offline ROM generation (separate script).
"""
from __future__ import annotations

import hashlib
from decimal import Decimal, getcontext
from pathlib import Path

import numpy as np

H = 32768
L = 1 << 35
D_SHIFT = 14          # D1*A / 2^14
U_SHIFT = 15          # U1*A / 2^15
LUT_THRESH = 524288
BASE2_THRESH = 1048576
BASE2_LOG2E_Q16 = 94548

ROOT = Path(__file__).resolve().parents[2]
ROM_DIR = ROOT / "rtl" / "phase2"


def rne(n, d):
    """RNE for non-negative ints or integer NumPy arrays; d > 0."""
    q = n // d
    r = n % d
    return q + ((2 * r > d) | ((2 * r == d) & ((q & 1) == 1)))


def rne_int(n: int, d: int) -> int:
    q, r = divmod(n, d)
    return q + (1 if (2 * r > d or (2 * r == d and (q & 1) == 1)) else 0)


def _rom_lut_decimal() -> list[int]:
    getcontext().prec = 80
    out = []
    for i in range(256):
        val = Decimal(H) * (-Decimal(8) * Decimal(i) / Decimal(255)).exp()
        out.append(rne_int(int(val * (10 ** 50)), 10 ** 50))
    return out


def _rom_base2_decimal() -> list[int]:
    getcontext().prec = 80
    ln2 = Decimal(2).ln()
    out = []
    for j in range(256):
        val = Decimal(H) * (-Decimal(j) * ln2 / Decimal(256)).exp()
        out.append(rne_int(int(val * (10 ** 50)), 10 ** 50))
    return out


def _rom_float(kind: str) -> list[int]:
    import math
    out = []
    for i in range(256):
        if kind == "lut":
            v = H * math.exp(-i * 8.0 / 255.0)
        else:
            v = H * math.exp2(-i / 256.0)
        out.append(int(round(v)))
    return out


def gen_roms() -> dict:
    """Generate both ROMs with two independent paths and verify equality."""
    lut_d = _rom_lut_decimal()
    lut_f = _rom_float("lut")
    tab_d = _rom_base2_decimal()
    tab_f = _rom_float("base2")
    if lut_d != lut_f:
        bad = [(i, lut_d[i], lut_f[i]) for i in range(256) if lut_d[i] != lut_f[i]]
        raise AssertionError(f"dec vs float LUT mismatch: {bad[:5]}")
    if tab_d != tab_f:
        bad = [(i, tab_d[i], tab_f[i]) for i in range(256) if tab_d[i] != tab_f[i]]
        raise AssertionError(f"dec vs float base2 mismatch: {bad[:5]}")
    if lut_d[0] != H or tab_d[0] != H:
        raise AssertionError("ROM[0] must be exactly H=32768")
    return {"lut": np.asarray(lut_d, dtype=np.int64), "base2": np.asarray(tab_d, dtype=np.int64),
            "lut_float": lut_f, "base2_float": tab_f}


def rom_sha256(arr) -> str:
    return hashlib.sha256(np.asarray(arr, dtype=">u2").reshape(-1).tobytes()).hexdigest()


def load_roms(rom_dir: Path | None = None) -> dict:
    d = Path(rom_dir) if rom_dir else ROM_DIR
    out = {}
    for key in ("lut", "base2"):
        vals = [int(x, 16) for x in (d / f"rom_{key}.hex").read_text().split()]
        if len(vals) != 256:
            raise ValueError(f"rom_{key}.hex has {len(vals)} entries")
        out[key] = np.asarray(vals, dtype=np.int64)
    return out


def exp_array(d_raw: np.ndarray, mode: str, roms: dict) -> np.ndarray:
    """Vectorised exact Exp for 37-bit non-negative d_raw (int64 safe)."""
    d = np.asarray(d_raw, dtype=np.int64)
    if d.size and int(d.min()) < 0:
        raise ValueError("d_raw must be non-negative")
    if mode == "lut":
        zero = d > LUT_THRESH
        ds = np.where(zero, 0, d)
        idx = rne(255 * ds, LUT_THRESH)
        return np.where(zero, 0, roms["lut"][idx]).astype(np.int64)
    if mode != "base2":
        raise ValueError(mode)
    zero = d >= BASE2_THRESH
    ds = np.where(zero, 0, d)
    prod = ds * BASE2_LOG2E_Q16          # max < 1e11
    t = rne(prod, 1 << 24)
    j = t & 255
    k = t >> 8
    base = roms["base2"][j]
    den = np.left_shift(np.ones_like(k, dtype=np.int64), k)
    res = rne(base, den)
    return np.where(zero, 0, res).astype(np.int64)


def exp_scalar(d: int, mode: str, roms_lists: dict) -> int:
    """Arbitrary-precision reference for one d_raw."""
    if d < 0:
        raise ValueError("negative d_raw")
    if mode == "lut":
        if d > LUT_THRESH:
            return 0
        i = rne_int(255 * d, LUT_THRESH)
        return int(roms_lists["lut"][i])
    if d >= BASE2_THRESH:
        return 0
    t = rne_int(d * BASE2_LOG2E_Q16, 1 << 24)
    j = t & 255
    k = t >> 8
    return rne_int(int(roms_lists["base2"][j]), 1 << k)


def _load_qkv(q, k, v):
    q = np.asarray(q, dtype=np.int64)
    k = np.asarray(k, dtype=np.int64)
    v = np.asarray(v, dtype=np.int64)
    for name, arr in (("Q", q), ("K", k), ("V", v)):
        if arr.shape != (16, 32):
            raise ValueError(f"{name} must be 16x32")
        if arr.min() < 0 or arr.max() > 65535:
            raise ValueError(f"{name} out of UQ8.8 raw range")
    return q, k, v


def attention_golden(q, k, v, mode: str = "lut", roms: dict | None = None, full: bool = True) -> dict:
    """Bit-exact fixed-point attention, two 8-token blocks per query block."""
    if roms is None:
        roms = load_roms()
    q, k, v = _load_qkv(q, k, v)
    out = np.zeros((16, 32), dtype=np.int64)
    rows = []
    saturations = 0
    peak = 0
    max_r0_over_d = 0.0
    store = {
        "S0": np.zeros((2, 8, 8), dtype=np.int64),
        "S1": np.zeros((2, 8, 8), dtype=np.int64),
        "P0": np.zeros((2, 8, 8), dtype=np.int64),
        "P1": np.zeros((2, 8, 8), dtype=np.int64),
        "A": np.zeros((2, 8), dtype=np.int64),
        "m0": np.zeros((16,), dtype=np.int64),
        "m_final": np.zeros((16,), dtype=np.int64),
        "U1": np.zeros((2, 8, 32), dtype=np.int64),
        "U2": np.zeros((2, 8, 32), dtype=np.int64),
        "U": np.zeros((16, 32), dtype=np.int64),
        "D1": np.zeros((16,), dtype=np.int64),
        "D2": np.zeros((16,), dtype=np.int64),
        "D": np.zeros((16,), dtype=np.int64),
        "R": np.zeros((16,), dtype=np.int64),
        "q0": np.zeros((16, 32), dtype=np.int64),
        "r0": np.zeros((16, 32), dtype=np.int64),
        "r": np.zeros((16, 32), dtype=np.int64),
        "y": np.zeros((16, 32), dtype=np.int64),
        "bypass": np.zeros((16,), dtype=bool),
        "alpha": np.zeros((16,), dtype=np.int64),
    }
    for qb in range(2):
        qs = q[qb * 8: qb * 8 + 8]
        s0 = qs @ k[:8].T
        s1 = qs @ k[8:].T
        assert int(s0.max()) < (1 << 37) and int(s1.max()) < (1 << 37)
        m0 = s0.max(axis=1)
        p0 = exp_array(m0[:, None] - s0, mode, roms)
        d1 = p0.sum(axis=1)
        u1 = p0 @ v[:8]
        m1 = np.maximum(m0, s1.max(axis=1))
        alpha = exp_array(m1 - m0, mode, roms)
        bypass = (m1 == m0)
        if not np.all(alpha[bypass] == H):
            raise AssertionError("Exp(0) must equal H")
        p1 = exp_array(m1[:, None] - s1, mode, roms)
        d2 = p1.sum(axis=1)
        u2 = p1 @ v[8:]
        for arr in (p0, p1, alpha):
            assert int(arr.min()) >= 0 and int(arr.max()) <= H
        assert int(d1.max()) <= 262144 and int(d2.max()) <= 262144
        assert int(u1.max()) < L and int(u2.max()) < L
        d = (d2 << 1) + rne(d1 * alpha, 1 << D_SHIFT)
        u = u2 + rne(u1 * alpha[:, None], 1 << U_SHIFT)
        assert np.all(d >= 65536) and np.all(d <= 1048576)
        assert np.all(u >= 0) and np.all(u < L), (int(u.max()), "U out of 35 bits")
        n = u << 1
        assert np.all(n < (1 << 36))
        rcp = (1 << 36) // d
        q0 = (u * rcp[:, None]) >> 35
        r0 = n - q0 * d[:, None]
        assert np.all(r0 >= 0) and np.all(r0 < 2 * d[:, None]), "r0 range"
        if full:
            max_r0_over_d = max(max_r0_over_d, float((r0 / d[:, None]).max()))
        corr = r0 >= d[:, None]
        qq = q0 + corr
        rr = r0 - np.where(corr, d[:, None], 0)
        assert np.all(rr >= 0) and np.all(rr < d[:, None]), "r range"
        y = qq + (2 * rr > d[:, None]).astype(np.int64) + ((2 * rr == d[:, None]) & ((qq & 1) == 1)).astype(np.int64)
        direct = rne(n, d[:, None])
        assert np.array_equal(y, direct), "R/U correction disagrees with direct division"
        saturations += int((y > 65535).sum())
        peak = max(peak, int(y.max()))
        yclip = np.clip(y, 0, 65535)
        out[qb * 8: qb * 8 + 8] = yclip
        store["S0"][qb] = s0
        store["S1"][qb] = s1
        store["P0"][qb] = p0
        store["P1"][qb] = p1
        store["A"][qb] = alpha
        store["m0"][qb * 8: qb * 8 + 8] = m0
        store["m_final"][qb * 8: qb * 8 + 8] = m1
        store["U1"][qb] = u1
        store["U2"][qb] = u2
        store["U"][qb * 8: qb * 8 + 8] = u
        store["D1"][qb * 8: qb * 8 + 8] = d1
        store["D2"][qb * 8: qb * 8 + 8] = d2
        store["D"][qb * 8: qb * 8 + 8] = d
        store["R"][qb * 8: qb * 8 + 8] = rcp
        store["q0"][qb * 8: qb * 8 + 8] = q0
        store["r0"][qb * 8: qb * 8 + 8] = r0
        store["r"][qb * 8: qb * 8 + 8] = rr
        store["y"][qb * 8: qb * 8 + 8] = y
        store["bypass"][qb * 8: qb * 8 + 8] = bypass
        store["alpha"][qb * 8: qb * 8 + 8] = alpha
        for r in range(8):
            gi = qb * 8 + r
            p_comb = np.concatenate([p0[r], p1[r]]).astype(np.int64)
            rows.append({
                "row": gi,
                "m0": int(m0[r]),
                "m_final": int(m1[r]),
                "alpha": int(alpha[r]),
                "bypass": bool(bypass[r]),
                "D1": int(d1[r]),
                "D2": int(d2[r]),
                "D": int(d[r]),
                "p_hash": hashlib.sha256(p_comb.astype(">u2").tobytes()).hexdigest(),
                "o_hash": hashlib.sha256(out[gi].astype(">u2").tobytes()).hexdigest(),
            })
    flat = out.reshape(-1)
    res = {
        "mode": mode,
        "output": out,
        "out_sha256": hashlib.sha256(out.astype(">u2").tobytes()).hexdigest(),
        "first8": [int(x) for x in flat[:8]],
        "rows": rows,
        "saturations": saturations,
        "peak_y": peak,
        "max_r0_over_d": max_r0_over_d,
    }
    if full:
        res.update(store)
    return res


def attention_scalar(q, k, v, mode: str = "lut", roms_lists: dict | None = None) -> np.ndarray:
    """Pure-Python arbitrary-precision scalar reference (no NumPy arithmetic)."""
    if roms_lists is None:
        roms = load_roms()
        roms_lists = {kk: [int(x) for x in roms[kk]] for kk in ("lut", "base2")}
    out = [[0] * 32 for _ in range(16)]
    for qb in range(2):
        rows = []
        for r in range(8):
            gi = qb * 8 + r
            qrow = [int(x) for x in q[gi]]
            s0 = [sum(qrow[h] * int(k[j][h]) for h in range(32)) for j in range(8)]
            s1 = [sum(qrow[h] * int(k[8 + j][h]) for h in range(32)) for j in range(8)]
            m0 = max(s0)
            p0 = [exp_scalar(m0 - s0[j], mode, roms_lists) for j in range(8)]
            d1 = sum(p0)
            u1 = [sum(p0[j] * int(v[j][c]) for j in range(8)) for c in range(32)]
            m1 = max(m0, max(s1))
            alpha = exp_scalar(m1 - m0, mode, roms_lists)
            p1 = [exp_scalar(m1 - s1[j], mode, roms_lists) for j in range(8)]
            d2 = sum(p1)
            u2 = [sum(p1[j] * int(v[8 + j][c]) for j in range(8)) for c in range(32)]
            d = (d2 << 1) + rne_int(d1 * alpha, 1 << D_SHIFT)
            u = [u2[c] + rne_int(u1[c] * alpha, 1 << U_SHIFT) for c in range(32)]
            rcp = (1 << 36) // d
            for c in range(32):
                n = u[c] << 1
                q0 = (u[c] * rcp) >> 35
                r0 = n - q0 * d
                if not (0 <= r0 < 2 * d):
                    raise AssertionError("scalar r0 range")
                if r0 >= d:
                    qq, rr = q0 + 1, r0 - d
                else:
                    qq, rr = q0, r0
                if not (0 <= rr < d):
                    raise AssertionError("scalar r range")
                y = qq + (1 if (2 * rr > d or (2 * rr == d and (qq & 1) == 1)) else 0)
                direct = rne_int(n, d)
                if y != direct:
                    raise AssertionError("scalar correction mismatch")
                out[gi][c] = min(65535, max(0, y))
    return np.asarray(out, dtype=np.int64)


def qkv_from_hex(root: Path | None = None):
    root = Path(root) if root else ROOT / "official" / "code"
    mats = {}
    for n in ("q", "k", "v"):
        words = [int(x, 16) for x in (root / "build" / f"{n}.mem").read_text().split()]
        mats[n] = np.asarray(words, dtype=np.int64).reshape(16, 32)
    return mats["q"], mats["k"], mats["v"]
