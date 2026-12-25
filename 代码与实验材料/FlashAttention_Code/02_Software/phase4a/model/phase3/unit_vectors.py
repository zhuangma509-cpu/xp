#!/usr/bin/env python3
"""Generate deterministic Phase-3 unit test vectors (fixed seeds)."""
from __future__ import annotations

import argparse
from pathlib import Path
import random

from model.phase3 import mathref as mr


def gen_mul_vectors(out_dir: Path, count: int = 100000, seed: int = 20261230):
    out_dir.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    edges = [0, 1, 17, 34, (1 << 17) - 1, 1 << 17, (1 << 17) + 1,
             (1 << 34) - 1, (1 << 34), (1 << 35) - 1,
             0x555555555, 0x2AAAAAAAA]
    yedges = [0, 1, 17, 34, (1 << 20) - 1, 1 << 20, (1 << 21) - 1, 65536,
              65537, 32768, 1048576]
    rows = []
    for x in edges:
        for y in yedges:
            rows.append((x & ((1 << 35) - 1), y & ((1 << 21) - 1)))
    while len(rows) < count:
        if len(rows) % 7 == 0:
            x = rng.getrandbits(35)
            y = rng.choice([0, 1, 2, 65535, 65536, 1048575, 1048576,
                            (1 << 21) - 1])
        else:
            x = rng.getrandbits(35)
            y = rng.getrandbits(21)
        rows.append((x, y))
    with (out_dir / "mul_in.mem").open("w", encoding="ascii", newline="\n") as fi, \
         (out_dir / "mul_exp.mem").open("w", encoding="ascii", newline="\n") as fe:
        for x, y in rows:
            fi.write(f"{((y << 35) | x):015x}\n")
            fe.write(f"{x * y:014x}\n")
    return {"count": len(rows), "seed": seed}


def gen_inv_vectors(out_dir: Path, count: int = 10000, seed: int = 20261231):
    out_dir.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    ds = [65536, 65537, 65538, 65539, 1048575, 1048576, 1048574,
          131072, 131071, 131073, 262144, 262143, 262145, 524288,
          524289, 983040]
    for p in range(16, 21):
        base = 1 << p
        for off in (-255, -2, -1, 0, 1, 2, 255):
            d = base + off
            if 65536 <= d <= 1048576:
                ds.append(d)
    while len(ds) < count:
        if len(ds) % 11 == 0:
            # near a power-of-two neighborhood
            p = rng.randint(16, 20)
            off = rng.randint(-4096, 4096)
            d = max(65536, min(1048576, (1 << p) + off))
        else:
            d = rng.randint(65536, 1048576)
        ds.append(d)
    with (out_dir / "inv_in.mem").open("w", encoding="ascii", newline="\n") as fi, \
         (out_dir / "inv_exp.mem").open("w", encoding="ascii", newline="\n") as fe:
        for d in ds:
            fi.write(f"{d:06x}\n")
            fe.write(f"{mr.inverse_q(d):06x}\n")
    return {"count": len(ds), "seed": seed}


def _corr_rows():
    rows = []

    def add(u, q0, d):
        n = 2 * u
        if (0 <= u < (1 << 35) and 0 <= q0 < (1 << 21)
                and 65536 <= d <= 1048576
                and 0 <= n - q0 * d < 2 * d):
            rows.append((u, q0, d))

    # Basic no-correction, r0 == D correction, tie (even/odd q), saturation.
    add(0, 0, 65536)
    add(1, 0, 65536)
    add(1000, 0, 65536)
    add(32768, 0, 65536)         # r0 == D -> fixup, r=0
    add(32767, 0, 65536)         # r0 == D-1 (no fixup, 2r<D)
    add(98304, 2, 65536)         # r0 == D -> fixup
    add(98303, 2, 65536)         # r0 == D-1
    add(81920, 2, 65536)         # 2r == D, q even -> stays
    add(114688, 3, 65536)        # 2r == D, q odd -> rounds up
    add((1 << 35) - 1, 65535, 1048576)  # max U, y rounds to 65536 -> sat
    add(1 << 34, 32768, 1048576)        # r=0
    # Dense directed r = D/2 tie with q even/odd for various D.
    for d in (65536, 65538, 131072, 262144, 524288, 1048576):
        if d % 2:
            continue
        for q in (0, 1, 2, 3, 100, 101, 65534, 65535):
            n = q * d + d // 2
            if n % 2 == 0:
                add(n // 2, q, d)
    # Boundary y near saturation: valid estimate q0 with r0 in [0, 2D).
    for d in (65536, 65537, 131072, 1048576):
        for target_q in (65534, 65535, 65536):
            for du in (-1, 0, 1):
                u = (target_q * d) // 2 + du
                if u < 0 or u >= (1 << 35):
                    continue
                n = 2 * u
                qt = n // d
                for q0 in (qt, qt - 1):
                    add(u, q0, d)
    # r0 = 2D-1 maximum valid remainder (needs odd D and odd q).
    for d in (65537, 1048575):
        for q in (1, 3, 101, 65533, 65535):
            n = (q + 2) * d - 1
            if n % 2 == 0:
                add(n // 2, q, d)
    return rows


def gen_vpu_vectors(out_dir: Path, seed: int = 20261232, n_each: int = 1200):
    out_dir.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    d_lines = []
    u_lines = []
    est_lines = []
    corr_lines = []
    alphas = [0, 1, 2, 32767, 32768, 16384, 65535, 65536 % 9]
    for i in range(n_each):
        # D_RESCALE beat: 8 lanes mixed alpha classes
        d1s, d2s, a8s, exp = [], [], [], []
        for j in range(8):
            if (i + j) % 9 == 0:
                a = 32768
            elif (i + j) % 11 == 0:
                a = 0
            else:
                a = rng.choice(alphas[1:5]) if rng.random() < 0.25 else rng.randint(1, 32767)
            if i < 8:
                a = [0, 32768, 1, 32767, 2, 16384, 12345, 32768][(i + j) % 8]
            d1 = rng.getrandbits(18) if rng.random() < 0.5 else rng.choice([0, 1, 262143, 262144])
            d1 = min(d1, 262144)
            d2 = rng.choice([0, 1, 32768, 131072, 262144]) if (i + j) % 17 == 0 else rng.randint(0, 262144)
            val = mr.d_rescale_lane(d1, d2, a)
            d1s.append(d1); d2s.append(d2); a8s.append(a); exp.append(val & ((1 << 21) - 1))
        d_lines.append((d1s, d2s, a8s, exp))

        a16 = [0, 32768, 1, 32767, 2, 16384, 12345, 32768][i % 8] if i < 8 else (
            32768 if i % 13 == 0 else (0 if i % 17 == 0 else rng.randint(1, 32767)))
        us = [min((1 << 35) - 1, rng.getrandbits(35) if rng.random() < 0.7 else rng.choice([0, 1, (1 << 35) - 1, 1 << 34])) for _ in range(8)]
        expu = [mr.u_rescale_lane(u, a16) & ((1 << 35) - 1) for u in us]
        u_lines.append((a16, us, expu))

        r_est = rng.choice([65536, 65537, 1048575, 1048576, 32768 + 1]) if i < 12 else rng.randint(65536, 1048576)
        ue = [min((1 << 35) - 1, rng.getrandbits(35)) for _ in range(8)]
        expe = [mr.norm_estimate(u, r_est) for u in ue]
        est_lines.append((r_est, ue, expe))

    # CORR beats: the VPU receives one D per row beat, shared by 8 lanes.
    directed = _corr_rows()
    by_d = {}
    for u, q0, d in directed:
        by_d.setdefault(d, []).append((u, q0, d))
    corr_beats = []
    for dkey in sorted(by_d):
        rows_for_d = by_d[dkey]
        for start in range(0, len(rows_for_d), 8):
            chunk = list(rows_for_d[start:start + 8])
            while len(chunk) < 8:
                # pad with a valid lane for the same D
                u = rng.getrandbits(35)
                q0 = min((2 * u) // dkey, (1 << 21) - 1)
                chunk.append((u, q0, dkey))
            beat = []
            for u, q0, d in chunk:
                c = mr.norm_corr_lane(u, q0, d)
                beat.append((u, q0, d, c))
            corr_beats.append(beat)
    for i in range(n_each):
        beat = []
        d = rng.choice([65536, 65537, 131072, 1048576]) if i % 19 == 0 else rng.randint(65536, 1048576)
        for j in range(8):
            # pick u and valid-ish q0: floor(2u/d) or one less
            u = rng.choice([(1 << 35) - 1, 1 << 34, rng.getrandbits(34)]) if i % 23 == 0 else rng.getrandbits(35)
            u = min(u, (1 << 35) - 1)
            q0_true = (2 * u) // d
            q0 = max(0, q0_true - (1 if (i + j) % 5 == 0 else 0))
            q0 = min(q0, (1 << 21) - 1)
            c = mr.norm_corr_lane(u, q0, d)
            if not (0 <= c["r0"] < 2 * d):
                # force q0 to exact floor bound for valid protocol tests
                q0 = q0_true & ((1 << 21) - 1)
                c = mr.norm_corr_lane(u, q0, d)
            beat.append((u, q0, d, c))
        corr_beats.append(beat)

    def w_hex(f, vals, width):
        f.write("".join(f"{v:0{(width + 3)//4}x}" for v in vals) + "\n")

    # File formats (one beat per line, concatenated fields in fixed order):
    # d_in.hex: per lane d1[19], d2[19], a[16] -> pack 12 lanes? write simple
    # columns with spaces to simplify testbench parsing with $sscanf in SV.
    with (out_dir / "d_in.txt").open("w", encoding="ascii", newline="\n") as f:
        for d1s, d2s, a8s, exp in d_lines:
            f.write(" ".join(f"{v:05x}" for v in d1s + d2s + a8s) + "\n")
    with (out_dir / "d_exp.txt").open("w", encoding="ascii", newline="\n") as f:
        for d1s, d2s, a8s, exp in d_lines:
            f.write(" ".join(f"{v:06x}" for v in exp) + "\n")
    with (out_dir / "u_in.txt").open("w", encoding="ascii", newline="\n") as f:
        for a16, us, expu in u_lines:
            f.write(f"{a16:05x} " + " ".join(f"{v:09x}" for v in us) + "\n")
    with (out_dir / "u_exp.txt").open("w", encoding="ascii", newline="\n") as f:
        for a16, us, expu in u_lines:
            f.write(" ".join(f"{v:09x}" for v in expu) + "\n")
    with (out_dir / "est_in.txt").open("w", encoding="ascii", newline="\n") as f:
        for r_est, ue, expe in est_lines:
            f.write(f"{r_est:06x} " + " ".join(f"{v:09x}" for v in ue) + "\n")
    with (out_dir / "est_exp.txt").open("w", encoding="ascii", newline="\n") as f:
        for r_est, ue, expe in est_lines:
            f.write(" ".join(f"{v:06x}" for v in expe) + "\n")
    with (out_dir / "corr_in.txt").open("w", encoding="ascii", newline="\n") as f, \
         (out_dir / "corr_exp.txt").open("w", encoding="ascii", newline="\n") as fe:
        for beat in corr_beats:
            f.write(" ".join(f"{u:09x} {q0:06x} {d:06x}" for u, q0, d, c in beat) + "\n")
            fe.write(" ".join(
                f"{c['q0']:06x} {c['r0']:06x} {c['fixup']:x} {c['q']:06x} {c['r']:06x} {c['y']:06x} {c['sat']:x} {c['o']:04x}"
                for u, q0, d, c in beat) + "\n")
    with (out_dir / "corr_in.mem").open("w", encoding="ascii", newline="\n") as fi, \
         (out_dir / "corr_exp.mem").open("w", encoding="ascii", newline="\n") as fe:
        for beat in corr_beats:
            iv = 0
            ev = 0
            for n, (u, q0, d, c) in enumerate(beat):
                iv |= (u & ((1 << 35) - 1)) << (n * 77)
                iv |= (q0 & ((1 << 21) - 1)) << (n * 77 + 35)
                iv |= (d & ((1 << 21) - 1)) << (n * 77 + 56)
                ev |= (c["q0"] & ((1 << 21) - 1)) << (n * 21)
                ev |= (c["r0"] & ((1 << 22) - 1)) << (168 + n * 22)
                ev |= (c["fixup"] & 1) << (344 + n)
                ev |= (c["q"] & ((1 << 22) - 1)) << (352 + n * 22)
                ev |= (c["r"] & ((1 << 22) - 1)) << (528 + n * 22)
                ev |= (c["y"] & ((1 << 22) - 1)) << (704 + n * 22)
                ev |= (c["sat"] & 1) << (880 + n)
                ev |= (c["o"] & 0xFFFF) << (888 + n * 16)
            fi.write(f"{iv:0154x}\n")
            fe.write(f"{ev:0254x}\n")
    return {
        "d_beats": len(d_lines), "u_beats": len(u_lines),
        "est_beats": len(est_lines), "corr_beats": len(corr_beats),
        "corr_directed_rows": len(directed), "seed": seed,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out_dir")
    args = ap.parse_args()
    out = Path(args.out_dir)
    print(gen_mul_vectors(out))
    print(gen_inv_vectors(out))
    print(gen_vpu_vectors(out))


if __name__ == "__main__":
    main()
