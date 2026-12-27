"""独立批量整数规格。所有运算用 int64，半格由余数和商的奇偶判定。"""
from pathlib import Path
import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
COURSE = ROOT.parent
H = 32768
L = 65535


def rne(n, d):
    q, r = np.divmod(n, d)
    return q + ((2*r > d) | ((2*r == d) & (q % 2 == 1)))


def quant(n, drop, ceiling=None):
    if not drop:
        return n
    unit = 1 << drop
    y = rne(n, unit) * unit
    if ceiling is not None:
        y = np.minimum(y, ceiling // unit * unit)
    return y


def exponent(g, mode):
    if mode == "ideal":
        return np.rint(H * np.exp(-g/65536.)).astype(np.int64)
    if mode == "base2":
        t = rne(np.minimum(g, 2**20) * 94548, 2**24)
        k, f = np.divmod(t, 256)
        table = np.rint(H * np.exp2(-np.arange(256)/256)).astype(np.int64)
        return np.where(g >= (1 << 20), 0, rne(table[f], 1 << k))
    if mode == "lut":
        j = rne(g*255, 2**19)
        table = np.rint(H * np.exp(-8*np.arange(256)/255)).astype(np.int64)
        return np.where(g > (1 << 19), 0, table[np.minimum(j, 255)])
    if mode == "curve10":
        j, r = np.divmod(np.minimum(g, 2**20-1), 4096)
        c = np.rint(H*np.exp(-np.arange(257)/16)).astype(np.int64)
        s = 64*np.arange(64) + 31.5
        k = np.rint(1024*np.expm1(-s/65536)/np.expm1(-1/16) - s/4 + .375).astype(np.int64)
        k[[0,-1]] = 0
        f = r//4 + k[r//64]
        return np.where(g >= 2**20, 0, rne((1024-f)*c[j]+f*c[j+1], 1024))
    raise KeyError(mode)


def diffs(s):
    local, global_ = s[..., :8].max(-1, keepdims=True), s.max(-1, keepdims=True)
    d = global_ - s
    d[..., :8] = local - s[..., :8]
    return d, global_ - local


def evaluate(x, pmode="base2", amode=None, q=0, k=0, v=0, score=0,
             p=0, a=0, den=0, num=0, block=0):
    x = np.asarray(x)
    assert x.dtype.kind in "iu" and x.shape[1:] == (3,16,32) and 0 <= x.min() <= x.max() <= L
    Q, K, V = (quant(z, drop, L) for z, drop in zip(x.astype(np.int64, copy=False).transpose(1,0,2,3), (q,k,v)))
    S = quant(Q @ K.swapaxes(1,2), score)
    gp, ga = diffs(S)
    P = quant(exponent(gp, pmode), p)
    A = quant(exponent(ga, amode or pmode), a)
    d1, d2 = P.reshape(len(x),16,2,8).sum(-1).transpose(2,0,1)
    d1, d2 = d1[...,None], d2[...,None]
    u1, u2 = P[...,:8] @ V[:,:8], P[...,8:] @ V[:,8:]
    D = quant(2*d2 + rne(d1*A,H//2), den)
    b1, b2 = rne(u1, 1 << block), rne(u2, 1 << block)
    C = b2 + rne(b1*A,H)
    U = quant(C << block, num, 2**35-1)
    assert 65536 <= D.min() <= D.max() <= 2**20 and 0 <= U.min() <= U.max() < 2**35
    out = np.minimum(rne(2*U,D),L)
    return dict(S=S, gp=gp, ga=ga, P=P, A=A, D1=d1, D2=d2, U1=u1, U2=u2, D=D, U=U, B1=b1, B2=b2, C=C, out=out)


DESIGNS = dict(base2={},lut={'pmode':'lut'},curve10={'pmode':'curve10'},
               u5={'block':5},u10={'block':10},u14={'block':14},
               curve10_u10={'pmode':'curve10','block':10})
