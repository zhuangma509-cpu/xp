"""Independent UQ8.8 model. Inputs are promoted before arithmetic. No HDL dump used."""
from decimal import Decimal as D, localcontext, ROUND_HALF_EVEN
from functools import lru_cache
from pathlib import Path
import numpy as np

HOME = Path(__file__).resolve().parent

def rne(x, den):
    n, r = np.divmod(x, den)
    return n + ((2*r > den) | ((2*r == den) & ((n & 1) != 0)))

@lru_cache(None)
def coefficients(digits=100):
    with localcontext() as ctx:
        ctx.prec = digits
        def nearest(x):
            return int(x.to_integral_value(rounding=ROUND_HALF_EVEN))
        def integers(series):
            return np.array([nearest(y) for y in series], dtype=np.int64)
        c = integers(32768 * (-D(j)/16).exp() for j in range(257))
        step = 1 - (-D(1)/16).exp()
        k = integers(1024*(1-(-(D(64*i)+D("31.5"))/65536).exp()) / step
                     - 16*i - D("7.5") for i in range(64))
        k[0] = k[63] = 0
        lut = integers(32768 * (-D(8*i)/255).exp() for i in range(256))
        b2 = integers(32768 * (-D(i)*D(2).ln()/256).exp() for i in range(256))
        return c, k, lut, b2, nearest(D(65536)/D(2).ln())

def exponent(d, mode="curve10"):
    d = np.asarray(d, dtype=np.int64)
    assert np.all((d >= 0) & (d < (1 << 37)))
    c, k, lut, b2, a = coefficients()
    if mode == "lut":
        return np.where(d > 524288, 0, lut[rne(np.minimum(d,524288)*255,524288)])
    if mode == "base2":
        t = rne(np.minimum(d,1048576)*a, 1 << 24)
        return np.where(d >= 1048576, 0, rne(b2[t%256], 1 << (t//256)))
    if mode not in ("curve10", "linear10"):
        raise ValueError(mode)
    j, r = np.divmod(np.minimum(d, 1048575), 4096)
    f = r//4 + (k[r//64] if mode == "curve10" else 0)
    return np.where(d >= 1048576, 0, rne(c[j]*(1024-f) + c[j+1]*f, 1024))

