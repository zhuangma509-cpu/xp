"""Integer specification. Pure arithmetic, no file I/O or project model."""
from decimal import Decimal, localcontext, ROUND_HALF_EVEN
import numpy as np

MODES = ('lut', 'base2')
H = 1 << 15


def tables(digits=100):
    with localcontext() as ctx:
        ctx.prec = digits
        log2 = Decimal(2).ln()
        def nearest(x):
            return int(x.to_integral_value(rounding=ROUND_HALF_EVEN))
        tab = {name: np.array([nearest(H * (-j * step).exp()) for j in range(256)],
                               dtype=np.int64)
               for name, step in zip(MODES, (Decimal(8) / 255, log2 / 256))}
        return tab, nearest(Decimal(65536) / log2)


TABLES, LOG2E = tables()
assert LOG2E == 94548


def even(num, den):
    """Nearest-even for non-negative operands using bias and truncated parity."""
    return (2 * num + den - 1 + ((num // den) & 1)) // (2 * den)


def exponent(mode, delta):
    """Quantized exp for raw, unsigned Q16 score differences."""
    assert delta.min() >= 0
    if mode == 'lut':
        d = np.minimum(delta, 2**19)
        a = even(d * 255, 2**19)
        return np.where(delta <= 2**19, TABLES[mode][a], 0)
    assert mode == 'base2'
    t = even(np.minimum(delta, 2**20) * LOG2E, 2**24)
    value = even(TABLES[mode][t % 256], 1 << (t // 256))
    return np.where(delta < 2**20, value, 0)


def evaluate(x, mode):
    """Accepts (frames,3,16,32). 2U/D is divided directly with no reciprocal."""
    assert x.shape[1:] == (3, 16, 32) and 0 <= x.min() <= x.max() < 2**16
    q, k, v = np.moveaxis(x.astype(np.int64, copy=False), 1, 0)
    s = q @ k.swapaxes(1, 2)
    left = s[:, :, :8].max(axis=2, keepdims=True)
    peak = s.max(axis=2, keepdims=True)
    delta = np.concatenate((left - s[:, :, :8], peak - s[:, :, 8:], peak - left), axis=2)
    weights = exponent(mode, delta)
    p, t, a = weights[:, :, :8], weights[:, :, 8:16], weights[:, :, -1:]
    d1, d2 = p.sum(2, keepdims=True), t.sum(2, keepdims=True)
    u1, u2 = p @ v[:, :8], t @ v[:, 8:]
    d = 2 * d2 + even(2 * d1 * a, H)
    u = u2 + even(u1 * a, H)
    assert 2**16 <= d.min() <= d.max() <= 2**20 and 0 <= u.min() <= u.max() < 2**35
    y = even(2 * u, d)
    out = np.minimum(y, 65535)
    # Last fields are diagnostic only, independent of the output path.
    quotient, rem = np.divmod(2 * u, d)
    inv = (1 << 36) // d
    est = (u * inv) // (1 << 35)
    return dict(S0=s[:, :, :8], S1=s[:, :, 8:], P0=p, P1=t, A=a, m0=left,
                m_final=peak, bypass=(left == peak), D1=d1, D2=d2, D=d, R=inv,
                U1=u1, U2=u2, U=u, q0=est, r0=2 * u - est * d,
                q=quotient, r=rem, y=y, sat=y > 65535, out=out)
