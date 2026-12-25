#!/usr/bin/env python3
"""Generate RTL test vectors for Exp single lane, 8-lane wrapper and Softmax frontend."""
from __future__ import annotations

from pathlib import Path

import numpy as np

from .golden import (BASE2_THRESH, H, LUT_THRESH, attention_golden, exp_array,
                     exp_scalar, load_roms, rne_int)


def _find_d_for_index(mode, idx):
    if mode == "lut":
        if idx == 0:
            return 0
        if idx == 255:
            return LUT_THRESH
        d0 = (idx * LUT_THRESH + 127) // 255
    else:
        if idx == 0:
            return 0
        d0 = (idx * (1 << 24) + 94548 // 2) // 94548
    for dd in range(max(0, d0 - 4), d0 + 5):
        if mode == "lut":
            got = rne_int(255 * dd, LUT_THRESH) if dd <= LUT_THRESH else -1
        else:
            got = rne_int(dd * 94548, 1 << 24) & 255 if dd < BASE2_THRESH else -1
        if got == idx:
            return dd
    raise RuntimeError(f"no d for {mode} idx {idx}")


def single_vectors(mode, roms, rl):
    vs = []
    # one vector selecting each of the 256 ROM entries (k=0 for base2)
    covered = set()
    for i in range(256):
        d = _find_d_for_index(mode, i)
        e = exp_scalar(d, mode, rl)
        vs.append((d, e))
        if mode == "lut":
            assert e == int(roms["lut"][i])
            covered.add(i)
        else:
            t = rne_int(d * 94548, 1 << 24)
            assert (t & 255) == i and e == int(roms["base2"][i])
            covered.add(i)
    assert len(covered) == 256
    # explicit boundary / extreme values
    thresh = LUT_THRESH if mode == "lut" else BASE2_THRESH
    boundary = [0, 1, 2, thresh - 2, thresh - 1, thresh, thresh + 1, thresh + 2,
                (1 << 37) - 1, (1 << 36), (1 << 35)]
    for d in boundary:
        vs.append((int(d), exp_scalar(int(d), mode, rl)))
    # RNE midpoint and odd/even quotient cases
    if mode == "lut":
        # solve 255*d mod 2^19 == 2^18 for midpoint; 255 inverse mod 2^19
        inv = pow(255, -1, 1 << 19)
        base = ((1 << 18) * inv) % (1 << 19)
        for off in (0, -3, -2, -1):
            d = base + off
            if 0 <= d <= LUT_THRESH:
                vs.append((d, exp_scalar(d, mode, rl)))
        # also midpoint with odd/even q by using d + k*524288 not legal; use quotient parity via numerator:
        # direct RNE midpoint occurs whenever d ≡ base mod 2^19; only one in [0,524288]
        # index boundary transitions for every i
        for i in range(1, 256):
            d_edge = (i * LUT_THRESH) // 255
            for dd in (d_edge - 1, d_edge, d_edge + 1):
                if 0 <= dd <= LUT_THRESH:
                    vs.append((dd, exp_scalar(dd, mode, rl)))
    else:
        # t rounding midpoint cases: solve d*94548 ≡ 2^23 mod 2^24 (divide by 4)
        # 94548 = 4*23637; d*23637 ≡ 2^21 mod 2^22; find solutions near range
        try:
            inv = pow(23637, -1, 1 << 22)
            d_base = ((1 << 21) * inv) % (1 << 22)
            for k in range(0, 20):
                d = d_base + k * (1 << 22)
                if d < BASE2_THRESH:
                    vs.append((d, exp_scalar(d, mode, rl)))
        except ValueError:
            pass
        # t segment boundaries for k=0..23 (j transitions), and final divide k=1..16
        for kk in range(0, 24):
            for j in (0, 1, 255):
                t_target = kk * 256 + j
                if t_target == 0:
                    d = 0
                else:
                    d = (t_target * (1 << 24)) // 94548
                for dd in (d - 1, d, d + 1):
                    if 0 <= dd < BASE2_THRESH:
                        vs.append((dd, exp_scalar(dd, mode, rl)))
        # make k segments 1..16 explicitly present via some d
        for kk in range(1, 17):
            d = (kk * 256 * (1 << 24)) // 94548
            for dd in (d - 2, d, d + 2):
                if 0 <= dd < BASE2_THRESH:
                    vs.append((dd, exp_scalar(dd, mode, rl)))
    # fixed random set (4096) spanning thresholds and full 37-bit range
    rng = np.random.default_rng(20261220 + (0 if mode == "lut" else 1))
    for k in range(4096):
        if k % 4 == 0:
            d = int(rng.integers(0, thresh + 2))
        elif k % 4 == 1:
            d = int(rng.integers(0, thresh + 1))
        elif k % 4 == 2:
            d = int(rng.integers(0, 1 << 37))
        else:
            d = int(rng.integers(max(0, thresh - 1000000), min(1 << 37, thresh + 1000000)))
        vs.append((d, exp_scalar(d, mode, rl)))
    # deduplicate preserving order
    seen = set()
    out = []
    for d, e in vs:
        if d not in seen:
            seen.add(d)
            out.append((d, e))
    assert len(out) <= 6000
    return out


def exp8_batches(mode, roms):
    rng = np.random.default_rng(20261220 + (100 if mode == "lut" else 101))
    thresh = LUT_THRESH if mode == "lut" else BASE2_THRESH
    batches = []
    # batch 0: arbitrary distinct
    batches.append(np.array([0, 1, thresh - 1, thresh, thresh + 1, 12345, 345678, 3000000], dtype=np.int64))
    # batch 1: broadcast
    batches.append(np.full(8, 12345, dtype=np.int64))
    # batches 2..15: threshold mixes
    for b in range(14):
        z = rng.integers(0, thresh + 2, 8, dtype=np.int64)
        z[0] = 0; z[1] = thresh - 1 if b % 2 == 0 else thresh
        if b % 3 == 0:
            z[2] = (1 << 37) - 1
        batches.append(z)
    # batches 16..19: broadcasts of distinct values
    for v in (0, 1, thresh, (1 << 37) - 1):
        batches.append(np.full(8, v, dtype=np.int64))
    # remaining arbitrary
    while len(batches) < 64:
        if len(batches) % 7 == 0:
            v = int(rng.integers(0, thresh + 1))
            batches.append(np.full(8, v, dtype=np.int64))
        else:
            batches.append(rng.integers(0, thresh + 2, 8, dtype=np.int64))
    outs = [exp_array(b, mode, roms) for b in batches]
    return batches, outs


def _pack_lanes(vals, width):
    v = 0
    for i, x in enumerate(vals):
        v |= (int(x) & ((1 << width) - 1)) << (i * width)
    return v


def _softmax_expected(seq, mode, roms):
    """seq: list of (reset_before, q, kv, row, S[8]); maintain old_m with validity per row."""
    m_store = np.zeros(8, dtype=np.int64)
    m_valid = np.zeros(8, dtype=bool)
    out = []
    for reset_before, q, kv, row, S in seq:
        if reset_before:
            m_store = np.zeros(8, dtype=np.int64)
            m_valid = np.zeros(8, dtype=bool)
        S = np.asarray(S, dtype=np.int64)
        assert S.min() >= 0 and S.max() < (1 << 37)
        bmax = int(S.max())
        old = int(m_store[row]) if (kv == 1 and m_valid[row]) else 0
        m_new = max(old, bmax) if kv == 1 else bmax
        bypass = bool(kv == 1 and m_new == old)
        if kv == 1:
            diff_a = m_new - old
            alpha = int(exp_array(np.asarray([diff_a], dtype=np.int64), mode, roms)[0])
            if bypass:
                assert alpha == H
        else:
            alpha = 0
        P = exp_array(m_new - S, mode, roms)
        D = int(P.sum())
        assert D <= 262144
        m0 = old if kv == 1 else m_new
        out.append({"q": q, "kv": kv, "row": row, "bypass": bypass, "alpha": alpha,
                    "D": D, "m0": m0, "mnew": m_new, "P": P})
        m_store[row] = m_new
        m_valid[row] = True
    return out


def softmax_rows(mode, roms):
    q, k, v = None, None, None
    from .golden import qkv_from_hex
    q, k, v = qkv_from_hex()
    g = attention_golden(q, k, v, mode, roms, full=True)
    seq = []
    # Scenario A: official scores for both query blocks (block0 then block1 per block)
    for qb in range(2):
        for r in range(8):
            seq.append((0, qb, 0, r, g["S0"][qb, r]))
        for r in range(8):
            seq.append((0, qb, 1, r, g["S1"][qb, r]))
    # Scenario B: all 16 scores equal per row -> P=32768, D1=D2=262144
    for r in range(8):
        val = 1000 + 37 * r
        seq.append((1 if r == 0 else 0, 0, 0, r, np.full(8, val, dtype=np.int64)))
    for r in range(8):
        val = 1000 + 37 * r
        seq.append((0, 0, 1, r, np.full(8, val, dtype=np.int64)))
    # Scenario C: update directions (up/equal/down), max at first/last col, second block all zero
    for r in range(8):
        S0 = np.full(8, 5000 + 100 * r, dtype=np.int64)
        S0[r] = 9000 + 10 * r
        if r == 4:
            S0[r] = 2200000  # large gap so block-1 weights all become zero
        seq.append((1 if r == 0 else 0, 1, 0, r, S0))
    for r in range(8):
        if r == 0:  # max rises, max at first column
            S1 = np.full(8, 4000, dtype=np.int64); S1[0] = 12000
        elif r == 1:  # max rises, max at last column
            S1 = np.full(8, 4000, dtype=np.int64); S1[7] = 13000
        elif r == 2:  # equal max (bypass)
            S1 = np.full(8, 4000, dtype=np.int64); S1[3] = 9000 + 10 * r
        elif r == 3:  # lower max (bypass)
            S1 = np.full(8, 4000 + r, dtype=np.int64)
        elif r == 4:  # second block all zero weights, huge gap (> both Exp thresholds)
            S1 = np.zeros(8, dtype=np.int64)
        elif r == 5:  # rising by 1
            S1 = np.full(8, 9500, dtype=np.int64)
        elif r == 6:  # equal max but internal spread
            S1 = np.full(8, 1000, dtype=np.int64); S1[5] = 9000 + 10 * r
        else:  # mixed high/lows
            S1 = np.array([4300, 9000 + 10 * r, 500, 7000, 200, 300, 400, 600], dtype=np.int64)
        seq.append((0, 1, 1, r, S1))
    # For r=4, block0 score used r=4: S0 max = 9000+40 = 9040; S1 all 0 => diff huge >= thresholds
    # Scenario D: reset leak check: block0 high m for row 0, reset, then block1 low S
    seq.append((1, 0, 0, 0, np.array([2000000, 100, 100, 100, 100, 100, 100, 100], dtype=np.int64)))
    seq.append((1, 0, 1, 0, np.array([100, 200, 300, 400, 500, 600, 700, 800], dtype=np.int64)))
    expected = _softmax_expected(seq, mode, roms)
    # sanity cross-checks against golden official rows
    for idx, (reset_before, qid, kv, row, S) in enumerate(seq[:32]):
        qb = qid
        if kv == 0:
            assert expected[idx]["m0"] == int(g["m0"][qb * 8 + row])
            assert expected[idx]["D"] == int(g["D1"][qb * 8 + row])
            assert np.array_equal(expected[idx]["P"], g["P0"][qb, row])
        else:
            assert expected[idx]["mnew"] == int(g["m_final"][qb * 8 + row])
            assert expected[idx]["alpha"] == int(g["A"][qb, row])
            assert expected[idx]["D"] == int(g["D2"][qb * 8 + row])
            assert np.array_equal(expected[idx]["P"], g["P1"][qb, row])
            assert expected[idx]["bypass"] == bool(g["bypass"][qb * 8 + row])
    # check all-equal scenario rows
    for idx in range(32, 48):
        assert expected[idx]["P"].tolist() == [H] * 8
        assert expected[idx]["D"] == 262144
        if expected[idx]["kv"] == 1:
            assert expected[idx]["bypass"] and expected[idx]["alpha"] == H
    # check second-block all-zero row r=4 (index 48 + 8 + 4 = 60)
    assert expected[60]["P"].tolist() == [0] * 8 and expected[60]["D"] == 0
    return seq, expected


def generate(dirpath: Path):
    dirpath = Path(dirpath)
    roms = load_roms()
    rl = {"lut": [int(x) for x in roms["lut"]], "base2": [int(x) for x in roms["base2"]]}
    summary = {}
    for mode in ("lut", "base2"):
        d = dirpath / mode
        d.mkdir(parents=True, exist_ok=True)
        sv = single_vectors(mode, roms, rl)
        (d / "single_d.hex").write_text("".join(f"{x:010x}\n" for x, _ in sv), encoding="ascii")
        (d / "single_e.hex").write_text("".join(f"{e:04x}\n" for _, e in sv), encoding="ascii")
        (d / "single_count.hex").write_text(f"{len(sv):08x}\n", encoding="ascii")
        batches, outs = exp8_batches(mode, roms)
        (d / "e8_in.hex").write_text("".join(f"{_pack_lanes(b, 37):074x}\n" for b in batches), encoding="ascii")
        (d / "e8_out.hex").write_text("".join(f"{_pack_lanes(o, 16):032x}\n" for o in outs), encoding="ascii")
        (d / "e8_count.hex").write_text(f"{len(batches):08x}\n", encoding="ascii")
        seq, exp = softmax_rows(mode, roms)
        s_lines, p_lines, meta_lines = [], [], []
        for (reset_before, qid, kv, row, S), e in zip(seq, exp):
            s_lines.append(f"{_pack_lanes(S, 37):074x}")
            p_lines.append(f"{_pack_lanes(e['P'], 16):032x}")
            # pack meta 128 bits: reset(1) q(1) kv(1) row(3) bypass(1) alpha(16) D(19) m0(37) mnew(37) = 116
            meta = (reset_before & 1)
            meta = (meta << 1) | (qid & 1)
            meta = (meta << 1) | (kv & 1)
            meta = (meta << 3) | (row & 7)
            meta = (meta << 1) | (int(e["bypass"]) & 1)
            meta = (meta << 16) | (e["alpha"] & 0xFFFF)
            meta = (meta << 19) | (e["D"] & 0x7FFFF)
            meta = (meta << 37) | (e["m0"] & ((1 << 37) - 1))
            meta = (meta << 37) | (e["mnew"] & ((1 << 37) - 1))
            meta_lines.append(f"{meta:032x}")
        (d / "sm_s.hex").write_text("\n".join(s_lines) + "\n", encoding="ascii")
        (d / "sm_p.hex").write_text("\n".join(p_lines) + "\n", encoding="ascii")
        (d / "sm_meta.hex").write_text("\n".join(meta_lines) + "\n", encoding="ascii")
        (d / "sm_count.hex").write_text(f"{len(seq):08x}\n", encoding="ascii")
        summary[mode] = {"single_vectors": len(sv), "e8_batches": len(batches), "sm_rows": len(seq)}
    return summary


if __name__ == "__main__":
    import sys
    print(generate(Path(sys.argv[1] if len(sys.argv) > 1 else "runs/_dev_exp")))
