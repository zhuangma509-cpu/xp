#!/usr/bin/env python3
"""Phase-3 fixed-point math reference (Python arbitrary precision integers)."""
from __future__ import annotations

H = 32768


def rne_shift(value: int, shift: int) -> int:
    value = int(value)
    q = value >> shift
    rem = value & ((1 << shift) - 1)
    half = 1 << (shift - 1)
    if rem > half or (rem == half and (q & 1)):
        q += 1
    return q


def d_rescale_lane(d1: int, d2: int, alpha: int) -> int:
    if alpha == 0:
        contrib = 0
    elif alpha == H:
        contrib = d1 << 1
    else:
        contrib = rne_shift(d1 * alpha, 14)
    return (d2 << 1) + contrib


def u_rescale_lane(u1: int, alpha: int) -> int:
    if alpha == 0:
        return 0
    if alpha == H:
        return u1
    return rne_shift(u1 * alpha, 15)


def norm_estimate(u: int, r: int) -> int:
    return (u * r) >> 35


def norm_corr_lane(u: int, q0: int, d: int) -> dict:
    n = u << 1
    r0 = n - q0 * d
    fixup = 1 if r0 >= d else 0
    q = q0 + fixup
    r = r0 - (d if fixup else 0)
    twice = 2 * r
    inc = 1 if (twice > d or (twice == d and (q & 1))) else 0
    y = q + inc
    sat = 1 if y > 65535 else 0
    out = 65535 if sat else y
    return {
        "q0": q0, "r0": r0, "fixup": fixup, "q": q, "r": r,
        "y": y, "sat": sat, "o": out,
    }


def inverse_q(d: int) -> int:
    return (1 << 36) // d
