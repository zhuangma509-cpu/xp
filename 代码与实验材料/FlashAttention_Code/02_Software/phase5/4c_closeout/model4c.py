"""Independent Phase 4C software model.

Everything here is newly written for 4C and does not import the Phase 4B model
or the handoff checker.  Inputs are raw UQ8.8 integer codes (real = raw / 256).
All accumulation is exact integer for encoded values, and attention is Float64.
"""
from __future__ import annotations

import numpy as np

MAIN_CONFIGS = [
    "E4-direct", "E4-mid", "E4-first", "U8",
    "Switch-direct", "Switch-mid",
]
VREF_CONFIGS = ["E4-direct-Vref", "E4-mid-Vref"]
SWITCH_THRESHOLD_RAW = 4096
SWITCH_MIN_COUNT = 256
MASK42 = (1 << 42) - 1


def _build_positive_grid():
    vals = []
    for code in range(127):
        e = (code >> 3) & 0xF
        f = code & 7
        vals.append(f if e == 0 else (8 + f) << (e - 1))
    return np.asarray(vals, dtype=np.int64)


E4_POS_GRID = _build_positive_grid()
E4_MAX_MAG512 = int(E4_POS_GRID[-1])


def encode_pos_mag512(mag):
    """Nearest positive E4M3FN code for magnitude expressed in 1/512 units (RNE)."""
    m = np.asarray(mag, dtype=np.int64)
    if np.any(m < 0):
        raise ValueError("magnitude must be nonnegative")
    if np.any(m > E4_MAX_MAG512):
        raise ValueError("magnitude beyond finite E4M3FN range")
    r = np.searchsorted(E4_POS_GRID, m, side="left")
    l = np.clip(r - 1, 0, len(E4_POS_GRID) - 1)
    rr = np.clip(r, 0, len(E4_POS_GRID) - 1)
    gl = E4_POS_GRID[l]
    gr = E4_POS_GRID[rr]
    choose_r = (2 * m > gl + gr) | ((2 * m == gl + gr) & ((rr & 1) == 0))
    code = np.where(choose_r, rr, l)
    return code.astype(np.uint8)


def decode_e4_scaled512(codes):
    """Decode signed E4M3FN codes to integer values scaled by 512; reject NaN."""
    c = np.asarray(codes, dtype=np.uint8)
    mag_code = (c & 0x7F).astype(np.int64)
    if np.any(mag_code == 127):
        raise ValueError("NaN E4M3FN code present")
    mag = E4_POS_GRID[mag_code]
    neg = (c & 0x80) != 0
    return np.where(neg & (mag != 0), -mag, mag).astype(np.int64)


def decode_e4_real(codes):
    return decode_e4_scaled512(codes).astype(np.float64) / 512.0


def encode_direct_codes(raw):
    """UQ8.8 raw UQ8.8 integers -> positive E4M3FN codes in units 1/512."""
    raw = np.asarray(raw, dtype=np.int64)
    return encode_pos_mag512(raw * 2)


def encode_signed_num512(num):
    """Signed real value num/512 -> E4M3FN code; canonical +0 for zero."""
    num = np.asarray(num, dtype=np.int64)
    sign = (num < 0).astype(np.uint8) << 7
    pos = encode_pos_mag512(np.abs(num))
    out = (sign | pos).astype(np.uint8)
    return np.where(num == 0, np.uint8(0), out).astype(np.uint8)


def encode_mid_codes(k_raw):
    k = np.asarray(k_raw, dtype=np.int64)
    mn = k.min(axis=-2, keepdims=True)
    mx = k.max(axis=-2, keepdims=True)
    return encode_signed_num512(2 * k - mx - mn)


def encode_first_codes(k_raw):
    k = np.asarray(k_raw, dtype=np.int64)
    return encode_signed_num512(2 * (k - k[..., 0:1, :]))


def u8_real(raw):
    """RNE to integer grid then saturate to [0,255] as real values."""
    raw = np.asarray(raw, dtype=np.int64)
    q = raw // 256
    rem = raw % 256
    up = (rem > 128) | ((rem == 128) & ((q & 1) == 1))
    q = q + up.astype(np.int64)
    over = int(np.sum(q > 255))
    q = np.clip(q, 0, 255)
    return q.astype(np.float64), over


def switch_trigger(raw_q):
    q = np.asarray(raw_q, dtype=np.int64)
    cnt = (q >= SWITCH_THRESHOLD_RAW).sum(axis=(-2, -1))
    return cnt, cnt >= SWITCH_MIN_COUNT


def _attention(q, k, v):
    s = q @ np.swapaxes(k, -1, -2)
    m = np.max(s, axis=-1, keepdims=True)
    e = np.exp(s - m)
    p = e / np.sum(e, axis=-1, keepdims=True)
    out = p @ v
    maxset = s == m
    return out, s, maxset


def _case_metrics(out, ref_out, maxset, ref_maxset, ref_s):
    diff = out - ref_out
    ref_unique = ref_maxset.sum(axis=1) == 1
    ref_arg = np.argmax(ref_s, axis=1)
    rows = np.arange(ref_s.shape[0])
    orig_kept = maxset[rows, ref_arg]
    displaced = int(np.sum(ref_unique & ~orig_kept))
    retained_tie = int(np.sum(ref_unique & orig_kept & (maxset.sum(axis=1) > 1)))
    changed = int(np.sum(np.any(maxset != ref_maxset, axis=1)))
    return {
        "mae": float(np.mean(np.abs(diff))),
        "rmse": float(np.sqrt(np.mean(diff * diff))),
        "max_abs": float(np.max(np.abs(diff))),
        "bias": float(np.mean(diff)),
        "maxset_changed_rows": changed,
        "unique_max_displaced_rows": displaced,
        "unique_max_retained_tie_rows": retained_tie,
        "quant_tie_rows": int(np.sum(maxset.sum(axis=1) > 1)),
    }


def evaluate_dataset(raw, meta_rows, configs):
    """Evaluate configs on raw [n,3,16,32] integer codes.

    meta_rows supplies case/group/split metadata in the same order.
    Returns (per_case_rows, auxiliary dict).
    """
    raw = np.asarray(raw, dtype=np.int64)
    assert raw.ndim == 4 and raw.shape[1:] == (3, 16, 32)
    n = raw.shape[0]
    assert len(meta_rows) == n

    direct_codes = encode_direct_codes(raw)
    direct_vals = decode_e4_real(direct_codes)
    mid_codes = encode_mid_codes(raw[:, 1])
    mid_vals = decode_e4_real(mid_codes)
    first_codes = encode_first_codes(raw[:, 1])
    first_vals = decode_e4_real(first_codes)
    u8_vals, u8_over = u8_real(raw)
    qcount, trigger = switch_trigger(raw[:, 0])

    ref_vals = raw.astype(np.float64) / 256.0
    rows = []
    max_abs_total = {c: 0.0 for c in configs}
    for i in range(n):
        ref_out, ref_s, ref_set = _attention(ref_vals[i, 0], ref_vals[i, 1], ref_vals[i, 2])
        for cfg in configs:
            selected = cfg
            if cfg == "E4-direct":
                q, k, v = direct_vals[i, 0], direct_vals[i, 1], direct_vals[i, 2]
            elif cfg == "E4-mid":
                q, k, v = direct_vals[i, 0], mid_vals[i], direct_vals[i, 2]
            elif cfg == "E4-first":
                q, k, v = direct_vals[i, 0], first_vals[i], direct_vals[i, 2]
            elif cfg == "U8":
                q, k, v = u8_vals[i, 0], u8_vals[i, 1], u8_vals[i, 2]
            elif cfg == "Switch-direct":
                if trigger[i]:
                    q, k, v = u8_vals[i, 0], u8_vals[i, 1], u8_vals[i, 2]
                    selected = "U8"
                else:
                    q, k, v = direct_vals[i, 0], direct_vals[i, 1], direct_vals[i, 2]
                    selected = "E4-direct"
            elif cfg == "Switch-mid":
                if trigger[i]:
                    q, k, v = u8_vals[i, 0], u8_vals[i, 1], u8_vals[i, 2]
                    selected = "U8"
                else:
                    q, k, v = direct_vals[i, 0], mid_vals[i], direct_vals[i, 2]
                    selected = "E4-mid"
            elif cfg == "E4-direct-Vref":
                q, k, v = direct_vals[i, 0], direct_vals[i, 1], ref_vals[i, 2]
                selected = "E4-direct-Vref"
            elif cfg == "E4-mid-Vref":
                q, k, v = direct_vals[i, 0], mid_vals[i], ref_vals[i, 2]
                selected = "E4-mid-Vref"
            else:
                raise ValueError(cfg)
            out, s, maxset = _attention(q, k, v)
            m = _case_metrics(out, ref_out, maxset, ref_set, ref_s)
            max_abs_total[cfg] = max(max_abs_total[cfg], m["max_abs"])
            md = dict(meta_rows[i])
            md.update({
                "config": cfg,
                "selected_mode": selected,
                "q_ge4096_count": int(qcount[i]),
                "switch_trigger": int(bool(trigger[i])),
            })
            md.update(m)
            rows.append(md)
    aux = {
        "direct_codes": direct_codes,
        "mid_codes": mid_codes,
        "first_codes": first_codes,
        "direct_vals": direct_vals,
        "mid_vals": mid_vals,
        "first_vals": first_vals,
        "u8_vals": u8_vals,
        "ref_vals": ref_vals,
        "q_ge4096_count": qcount,
        "switch_trigger": trigger,
        "u8_high_clamps": u8_over,
    }
    return rows, aux


def score_matrix(q_codes, k_codes):
    """Exact signed score matrix using decoded scaled512 integers."""
    qv = decode_e4_scaled512(q_codes).astype(np.int64)
    kv = decode_e4_scaled512(k_codes).astype(np.int64)
    return qv @ np.swapaxes(kv, -1, -2)


def tile4_expected(q_codes_all, k_codes_all):
    """Expected [200,16,16] int64 scores for tile4 using actual E4 codes."""
    q = np.asarray(q_codes_all, dtype=np.uint8)
    k = np.asarray(k_codes_all, dtype=np.uint8)
    qv = decode_e4_scaled512(q)
    kv = decode_e4_scaled512(k)
    return qv @ np.swapaxes(kv, -1, -2)
