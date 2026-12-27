"""Scalar reference derived from 04/recheck/review/pe.py, extended to Curve10.
No calls to DUT ROMs, development output or published array reference models.
"""
from functools import lru_cache
from decimal import Decimal as D, localcontext
from struct import pack, unpack

MODES = ("base2", "wide_eq", "curve10")


def rne(num, den):
    q, r = divmod(num, den)
    return q + (2*r > den or (2*r == den and q % 2 == 1))


@lru_cache(None)
def knots(mode):
    with localcontext() as ctx:
        ctx.prec = 96
        if mode == "base2":
            return tuple(round(32768 * D(2)**(-D(i)/256)) for i in range(256))
        gain, groups, width = (65535*16,128,4096) if mode == "wide_eq" else (32768,64,1024)
        endpoints = [round(gain * (-D(i)/16).exp()) for i in range(257)]
        correction = [0] * groups
        for i in range(1,groups-1):
            r = (D(i)+D("0.5"))*(4096//groups)-D("0.5")
            exact = width * (1-(-r/65536).exp()) / (1-(-D(1)/16).exp())
            midpoint = (D(i)+D("0.5"))*(width//groups)-D("0.5")
            correction[i] = round(exact-midpoint)
        return endpoints, correction, width


def weight(d, mode):
    if d >= 1 << 20:
        return 0
    if mode == "base2":
        i, r = divmod(rne(94548*d, 1 << 24), 256)
        return rne(knots(mode)[r], 1 << i)
    j, r = divmod(d,4096)
    a, corrections, w = knots(mode)
    phase = r * w // 4096 + corrections[r * len(corrections) // 4096]
    return rne(a[j]*w-(a[j]-a[j+1])*phase, 65536 if mode=="wide_eq" else 1024)


def compute(raw, mode):
    """Return y[512], p[256], QK(low, high, full), PV(first block, second block), alpha[16]."""
    if mode not in MODES:
        raise ValueError(mode)
    x = unpack(">1536H", raw)
    q, k, v = [tuple(x[b+i:b+i+32] for i in range(0,512,32)) for b in (0,512,1024)]
    wide = mode == "wide_eq"
    ad, scale = (65536,1) if wide else (32768,2)
    div = {"wide_eq":2048, "curve10":1024, "base2":1}[mode]
    out, p_all, low, high, full, pv0, pv1, alphas = ([] for _ in range(8))
    for qi in q:
        lo = [sum(a*b for a,b in zip(qi[:16],kj[:16])) for kj in k]
        hi = [sum(a*b for a,b in zip(qi[16:],kj[16:])) for kj in k]
        scores = [a+b for a,b in zip(lo,hi)]
        low.extend(lo)
        high.extend(hi)
        full.extend(scores)
        m0, m = max(scores[:8]), max(scores)
        p = [weight((m0 if j<8 else m)-s, mode) for j,s in enumerate(scores)]
        p_all.extend(p)
        alpha = weight(m-m0,mode)
        if wide:
            alpha = rne(alpha*65536,65535)
        alphas.append(alpha)
        den = scale*sum(p[8:])+rne(scale*alpha*sum(p[:8]),ad)
        equal = min(scores)==m
        if wide and (den==1048560)!=equal:
            raise ValueError("equality flag")
        for c in range(32):
            u,w = (sum(p[j]*v[j][c] for j in range(b,b+8)) for b in (0,8))
            pv0.append(u)
            pv1.append(w)
            packed = rne(w,div) + rne(rne(u,div)*alpha,ad)
            y = rne(sum(r[c] for r in v),16) if wide and equal else rne(scale*div*packed,den)
            out.append(min(65535,y))
    return pack(">512H",*out), pack(">256H",*p_all), low+high+full+pv0+pv1+alphas
