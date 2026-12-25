#!/usr/bin/env python3
"""Generate file-driven test vectors for the shared systolic array testbench."""
from __future__ import annotations

from pathlib import Path

import numpy as np

from .golden import attention_golden, load_roms, qkv_from_hex

MAXMEM = 1024
MAXEXP = 4096


def pack_lanes(lanes):
    v = 0
    for i, x in enumerate(lanes):
        assert 0 <= int(x) <= 65535
        v |= (int(x) & 0xFFFF) << (16 * i)
    return v


def make_vecs(a_lanes, b_lanes):
    """a_lanes[i][h], b_lanes[j][h] for h=0..K-1 -> packed beats + expected 8x8."""
    K = len(a_lanes[0])
    a_beats = [pack_lanes([a_lanes[i][h] for i in range(8)]) for h in range(K)]
    b_beats = [pack_lanes([b_lanes[j][h] for j in range(8)]) for h in range(K)]
    exp = []
    for i in range(8):
        for j in range(8):
            s = sum(int(a_lanes[i][h]) * int(b_lanes[j][h]) for h in range(K))
            assert s < (1 << 37), s
            exp.append(s)
    return a_beats, b_beats, exp


def build_tests():
    tests = []
    rng = np.random.default_rng(20261220)
    # PV valid range helpers
    def add(name, op, a_lanes, b_lanes, flags=0, qb=0, kv=0, f=0):
        ab, bb, ex = make_vecs(a_lanes, b_lanes)
        tests.append({"name": name, "op": op, "flags": flags, "a": ab, "b": bb, "exp": ex,
                      "qb": qb, "kv": kv, "f": f})

    # 1) continuous 2*5, 6*7, 4*7 = 80 (PV K=8, all lanes same; zero padding beats)
    a = [[0] * 8 for _ in range(8)]
    b = [[0] * 8 for _ in range(8)]
    for i in range(8):
        a[i][0], a[i][1], a[i][2] = 2, 6, 4
    for j in range(8):
        b[j][0], b[j][1], b[j][2] = 5, 7, 7
    add("80_continuous", 1, a, b, flags=0, qb=0, kv=0, f=0)
    assert tests[-1]["exp"][0] == 80

    # 2) max32 QK
    a32 = [[65535] * 32 for _ in range(8)]
    b32 = [[65535] * 32 for _ in range(8)]
    add("max32_qk", 0, a32, b32, flags=0, qb=1, kv=1, f=2)
    assert tests[-1]["exp"][0] == 137434759200

    # 3) first-term dominant / last-term dominant (PV)
    af = [[0] * 8 for _ in range(8)]
    bf = [[0] * 8 for _ in range(8)]
    for i in range(8):
        af[i][0], af[i][1], af[i][7] = 300, 1, 1
    for j in range(8):
        bf[j][0], bf[j][1], bf[j][7] = 300, 1, 1
    add("first_dominant", 1, af, bf, flags=2, qb=0, kv=1, f=1)
    al = [[0] * 8 for _ in range(8)]
    bl = [[0] * 8 for _ in range(8)]
    for i in range(8):
        al[i][0], al[i][6], al[i][7] = 1, 1, 300
    for j in range(8):
        bl[j][0], bl[j][6], bl[j][7] = 1, 1, 300
    add("last_dominant", 1, al, bl, flags=4, qb=1, kv=0, f=3)

    # 4) single hotspot: only lane 5 A and lane 2 B nonzero
    ah = [[0] * 32 for _ in range(8)]
    bh = [[0] * 32 for _ in range(8)]
    for h in range(32):
        ah[5][h] = (h * 13 + 7) % 1000 + 1
        bh[2][h] = (h * 17 + 3) % 1000 + 1
    add("single_hotspot", 0, ah, bh, flags=0, qb=0, kv=1, f=0)

    # 5) identity/unit block PV: P matrix identity scaled, V distinct
    # P[i,h] = 4096 if i==h else 0; V[h,c] = 100*h + c (for f=0)
    ai = [[0] * 8 for _ in range(8)]
    for i in range(8):
        ai[i][i] = 4096
    bi = [[(100 * h + j) % 65536 for h in range(8)] for j in range(8)]
    add("unit_identity_pv", 1, ai, bi, flags=1, qb=1, kv=1, f=0)

    # 6) row/col distinct increment identifiers (QK)
    aid = [[(i * 1000 + h * 31 + 1) % 65536 for h in range(32)] for i in range(8)]
    bid = [[(j * 2000 + h * 17 + 2) % 65536 for h in range(32)] for j in range(8)]
    add("increment_ids", 0, aid, bid, flags=8, qb=1, kv=0, f=0)

    # 7) all zero QK
    add("all_zero", 0, [[0] * 32 for _ in range(8)], [[0] * 32 for _ in range(8)], flags=0, qb=0, kv=0, f=0)

    # 8) max valid P PV: P=32768, V=65535
    add("max_valid_pv", 1, [[32768] * 8 for _ in range(8)], [[65535] * 8 for _ in range(8)],
        flags=8 | 16, qb=1, kv=1, f=3)

    # 9) official QK0 (qb=0, kv=0) from 2A official inputs
    q, k, v = qkv_from_hex()
    aq = [[int(q[i, h]) for h in range(32)] for i in range(8)]
    bk = [[int(k[j, h]) for h in range(32)] for j in range(8)]
    add("official_qk0", 0, aq, bk, flags=0, qb=0, kv=0, f=0)

    # 10) official PV0 for qb=0, kv=0, f=0..3 using golden P0 and official V
    roms = load_roms()
    g = attention_golden(q, k, v, "lut", roms, full=True)
    p0 = g["P0"][0]  # 8x8
    for f in range(4):
        ap = [[int(p0[i, h]) for h in range(8)] for i in range(8)]
        bv = [[int(v[h, 8 * f + j]) for h in range(8)] for j in range(8)]
        add(f"official_pv0_f{f}", 1, ap, bv, flags=(32 if f == 3 else 0), qb=0, kv=0, f=f)
        # cross-check expected matches U1 slice
        ex = tests[-1]["exp"]
        for i in range(8):
            for j in range(8):
                assert ex[i * 8 + j] == int(g["U1"][0, i, 8 * f + j]), (f, i, j)

    # 11) fixed random PV/QK with all stress flags including mid-reset
    ar = rng.integers(0, 32769, (8, 8), dtype=np.int64)
    br = rng.integers(0, 65536, (8, 8), dtype=np.int64)
    add("random_pv_flags", 1, ar.tolist(), br.tolist(), flags=1 | 2 | 4 | 8 | 16 | 32,
        qb=0, kv=0, f=2)
    ar2 = rng.integers(0, 32769, (8, 8), dtype=np.int64)
    br2 = rng.integers(0, 65536, (8, 8), dtype=np.int64)
    add("random_pv_reset", 1, ar2.tolist(), br2.tolist(), flags=64, qb=1, kv=0, f=1)
    aq2 = rng.integers(0, 65536, (8, 32), dtype=np.int64)
    bk2 = rng.integers(0, 65536, (8, 32), dtype=np.int64)
    add("random_qk", 0, aq2.tolist(), bk2.tolist(), flags=0, qb=1, kv=1, f=0)
    return tests


def generate(dirpath: Path):
    dirpath = Path(dirpath)
    dirpath.mkdir(parents=True, exist_ok=True)
    tests = build_tests()
    a_flat, b_flat, e_flat = [], [], []
    lines = []
    for t in tests:
        a_off, b_off, e_off = len(a_flat), len(b_flat), len(e_flat)
        assert len(t["a"]) == len(t["b"])
        a_flat.extend(t["a"]); b_flat.extend(t["b"]); e_flat.extend(t["exp"])
        lines.append(f"{t['op']} {t['flags']} {a_off} {b_off} {e_off} {t['qb']} {t['kv']} {t['f']}")
    assert len(a_flat) <= MAXMEM and len(b_flat) <= MAXMEM and len(e_flat) <= MAXEXP
    while len(a_flat) < MAXMEM:
        a_flat.append(0); b_flat.append(0)
    while len(e_flat) < MAXEXP:
        e_flat.append(0)
    (dirpath / "array_tests.txt").write_text("\n".join(lines) + "\n", encoding="ascii")
    (dirpath / "a_mem.hex").write_text("".join(f"{x:032x}\n" for x in a_flat), encoding="ascii")
    (dirpath / "b_mem.hex").write_text("".join(f"{x:032x}\n" for x in b_flat), encoding="ascii")
    (dirpath / "e_mem.hex").write_text("".join(f"{x:010x}\n" for x in e_flat), encoding="ascii")
    return {"tests": len(tests), "beats": len(a_flat), "exp_words": len(e_flat),
            "names": [t["name"] for t in tests]}
