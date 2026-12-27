"""Independent arithmetic experiments. All API values in decoded real units."""
from decimal import Decimal, localcontext
from functools import lru_cache
import numpy as np
from public_qk import quantize, ref


def scaled(x, policy):
    """Last axis = 32 for MX. Return broadcastable scale, byte codes, decoded, sat."""
    x = np.asarray(x, dtype=np.float64)
    if x.shape[-1] != 32:
        raise ValueError("MX experiments require 32 stored elements per block")
    axis = (-2, -1) if policy.startswith("tensor") else -1
    a = np.max(np.abs(x), axis=axis, keepdims=True)
    finite = np.isfinite(a)
    ok = finite & (a > 0)
    nz = np.where(ok, a, 1)
    if policy in ("mx0", "mx1", "tensor0"):
        e = np.frexp(nz)[1] - 1 - 8
        if policy == "mx1":  # optional expAdj, 464 ties downward to 448
            e += np.ldexp(nz, -e) > 464
        s = np.ldexp(np.ones_like(a), np.clip(e, -127, 127))
    elif policy in ("tensor64", "row64"):
        # Nonstandard scalar FP8 scale in units of 1/64, not UE8M0.
        s = np.ceil(nz / 7) / 64
    else:
        raise ValueError(policy)
    s = np.where(ok, s, 1.)
    code, y, sat = quantize(np.where(finite, x, 0.) / s)
    s = np.where(finite, s, np.nan)
    return s, code, y * s, sat


def ue8(s):
    f, e = np.frexp(np.where(np.isnan(s), 1., s))
    assert (f == 0.5).all() and (e >= -126).all() and (e <= 128).all()
    return np.where(np.isnan(s), 255, e + 126).astype(np.uint8)


def score(q, k):
    # Q15 covers the native, MX and self-chosen dyadic course formats in this sweep.
    # Combined max < 2^52 codes in Q30. Verify exact decoding for each input.
    a, b = q * 32768, k * 32768
    assert (a == np.rint(a)).all() and (b == np.rint(b)).all()
    s = a.astype(np.int64) @ b.astype(np.int64).swapaxes(-1, -2)
    assert 0 <= s.min() <= s.max() < 2**52
    return s / (1 << 30)


def limited_dot(q, k, product, accum):
    """Round product before addition, no FMA. Saturate overflows, count separately."""
    shape = q.shape[:-1] + (k.shape[1],)
    total = np.zeros(shape, dtype=np.float64)
    bad = np.zeros(shape, dtype=bool)
    counts = dict(prod_overflow=0, add_overflow=0, prod_rounded=0, add_rounded=0)
    def cast(v, fmt, key):
        with np.errstate(over="ignore", under="ignore"):
            u = v.astype(fmt)
        over = ~np.isfinite(u)
        bad[over] = True
        counts[key+"_overflow"] += int(over.sum())
        counts[key+"_rounded"] += int(np.count_nonzero(~over & (u != v)))
        return np.minimum(u, np.finfo(fmt).max).astype(np.float64)
    for i in range(32):
        prod = cast(q[:, :, i, None] * k[:, None, :, i], product, "prod")
        total = cast(total + prod, accum, "add")
    counts.update(scores_overflow=int(bad.sum()), queries_overflow=int(bad.any(-1).sum()),
                  frames_overflow=int(bad.any((1, 2)).sum()))
    return total, counts


@lru_cache(maxsize=131072)
def exp_neg(n, prec):
    # Q30 exact nonnegative score gap. Compute exp after removing cancelled leaders.
    with localcontext() as ctx:
        ctx.prec = prec
        return (-Decimal(int(n)) / (1 << 30)).exp()


def side(terms, floor, prec):
    nonzero = {k: a for k, a in terms.items() if a}
    if not nonzero:
        return floor + (floor & 1)
    leader = max(nonzero)
    with localcontext() as ctx:
        ctx.prec = prec
        s = sum(a * exp_neg(leader - k, prec) for k, a in nonzero.items())
        if abs(s) < Decimal(10) ** (16 - prec):
            raise ArithmeticError("ambiguous half-code side")
    return floor + int(s > 0)


def high(s, v):
    """Float64 unrounded plus independently checked RNE for dyadic scores and V."""
    w = np.exp(s - s.max(axis=-1, keepdims=True))
    y = (w @ v) / w.sum(axis=-1, keepdims=True)
    raw = y * 256
    out = np.rint(raw).astype(np.int64)
    near = np.argwhere(np.abs(raw % 1 - .5) <= 1e-8)
    s30, v15 = s * (1 << 30), v * 32768
    assert (s30 == np.rint(s30)).all() and (v15 == np.rint(v15)).all()
    s30, v15 = s30.astype(np.int64), v15.astype(np.int64)
    counters = dict(near=len(near), exact=0, changed=0)
    for f, i, j in near:
        a = int(raw[f, i, j])
        # Compare with (a + 0.5) / 256. Coefficients use the exact 2^-15 V lattice.
        terms = {}
        for t, value in zip(s30[f, i], v15[f, :, j]):
            terms[t] = terms.get(t, 0) + int(value) - (2*a + 1)*64
        lo, hi = (side(terms, a, p) for p in (80, 112))
        if lo != hi:
            raise ArithmeticError(f"RNE disagreement at {(f,i,j)}")
        counters["exact"] += int(not any(terms.values()))
        counters["changed"] += int(hi != out[f, i, j])
        out[f, i, j] = hi
    counters["clamped"] = int((out > 65535).sum())
    return y, out.clip(0, 65535), counters


def pack(y):
    assert np.isfinite(y).all()
    u = np.rint(256*y).astype(np.int64)
    return y, u.clip(0, 65535), {"clamped": int(((u > 65535) | (u < 0)).sum())}


def base2(s, v):
    """Adapt BASE2 equations to possible 256.0 QKV, using int64 throughout."""
    u, t = s * 65536, v * 256
    assert (u == np.rint(u)).all() and (t == np.rint(t)).all()
    u, t = u.astype(np.int64), t.astype(np.int64)
    m0, m = u[:, :, :8].max(-1, keepdims=True), u.max(-1, keepdims=True)
    # Reuse the verified common integer exponent function and nearest division.
    ex, even = ref._spec.exponent, ref._spec.even
    p, r, a = (ex("base2", d) for d in (m0-u[:, :, :8], m-u[:, :, 8:], m-m0))
    den = 2*r.sum(-1, keepdims=True) + even(p.sum(-1, keepdims=True)*a, 16384)
    num = r @ t[:, 8:] + even((p @ t[:, :8])*a, 32768)
    assert den.min() >= 65536 and num.max() <= 1 << 35
    z = even(2*num, den)
    return 2*num / den / 256, z.clip(0, 65535), dict(
        clamped=int((z > 65535).sum()), s37_overflow=int((u >= 1 << 37).sum()),
        u35_overflow=int((num >= 1 << 35).sum()))


def probability_e4(s, v, mx=False):
    """Post-softmax quantization. Keep the rounded P as is, no renormalization."""
    w = np.exp(s - s.max(-1, keepdims=True))
    prob = w / w.sum(-1, keepdims=True)
    if mx:
        # One 32-lane dot per (query, feature), with 16 zero-padded keys.
        def padded(a):
            return scaled(np.pad(a, ((0, 0), (0, 0), (0, 16))), "mx0")[2][:, :, :16]
        p, v = padded(prob), padded(v.swapaxes(-1, -2)).swapaxes(-1, -2)
    else:
        p = quantize(prob)[1]
    y = p[:, :, :8] @ v[:, :8] + p[:, :, 8:] @ v[:, 8:]
    result = pack(y)
    result[2].update(p_zero_from_nonzero=int(((p == 0) & (prob > 0)).sum()),
                     p_sum_min=float(p.sum(-1).min()), p_sum_max=float(p.sum(-1).max()))
    return result


def online(s, v, fmt):
    """Mixed precision, preserve scores in float64 through subtraction.
    Round exp to fmt via float64. Sum both blocks in order, merge in fmt.
    """
    def summation(a):
        return np.add.accumulate(a, axis=-1, dtype=fmt)[..., -1:]
    def weighted(p, u):
        z = np.zeros_like(u[:, :1].repeat(16, axis=1))
        for j in range(8):
            z += p[:, :, j, None] * u[:, None, j]
        return z
    m0, m = s[:, :, :8].max(-1, keepdims=True), s.max(-1, keepdims=True)
    p, r, a = (np.exp(d).astype(fmt) for d in (s[:, :, :8]-m0, s[:, :, 8:]-m, m0-m))
    t = v.astype(fmt)
    den = summation(p)*a + summation(r)
    num = weighted(p, t[:, :8])*a + weighted(r, t[:, 8:])
    assert den.dtype == num.dtype == fmt
    return pack((num / den).astype(np.float64))


def block_pv(s, v, renorm):
    """QK decoded E4; two unnormalized E4 weights blocks. Exact 8+8 subtotals."""
    m0, m = s[:, :, :8].max(-1, keepdims=True), s.max(-1, keepdims=True)
    z0, z1, a = (np.exp(d) for d in (s[:, :, :8]-m0, s[:, :, 8:]-m, m0-m))
    c0, p0, _ = quantize(z0)
    c1, p1, _ = quantize(z1)
    left, right = (p0,p1) if renorm else (z0,z1)
    d0, d1 = left.sum(-1,keepdims=True), right.sum(-1,keepdims=True)
    u0, u1 = p0 @ v[:, :8], p1 @ v[:, 8:]
    assert (np.rint(u0*2**18)==u0*2**18).all() and (np.rint(u1*2**18)==u1*2**18).all()
    y = (a*u0+u1)/(a*d0+d1)
    result = pack(y)
    result[2].update(p_zero_from_nonzero=int(((p0 == 0) & (z0 > 0)).sum()
                                             + ((p1 == 0) & (z1 > 0)).sum()))
    return result, dict(p0_code=c0,p1_code=c1,alpha=a,d0=d0,d1=d1,
                        u0_q18=(u0*2**18).astype(np.int64),u1_q18=(u1*2**18).astype(np.int64))
