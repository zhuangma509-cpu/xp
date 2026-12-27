"""Independent integer model, using only analytic coefficients. Inputs are (B,3,16,32)."""
from pathlib import Path
from decimal import Decimal as D, localcontext
from functools import lru_cache
import sys
import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
GOLD = ROOT/"02_数值计算/numeric/results"
sys.path.insert(0, str(ROOT/"common/golden"))
import reference as ref


def even(num, den):
    q, r = np.divmod(num, den)
    return q + ((2*r > den) | ((2*r == den) & (q % 2 == 1)))


@lru_cache(None)
def tables(gain, extra, coord, groups):
    with localcontext() as ctx:
        ctx.prec = 96
        j = [round((gain << extra)*(-D(i)/16).exp()) for i in range(257)]
        # Midpoint of each group; expected loss when truncating the phase to coord bits.
        step = 4096//groups
        skip = 4096 >> coord
        k = []
        for i in range(groups):
            r = D(i*step)+D(step-1)/2
            exact = (1 << coord)*(1-(-r/65536).exp())/(1-(-D(1)/16).exp())
            k.append(round(exact - (r-D(skip-1)/2)/skip))
        k[0] = k[-1] = 0
        return np.array(j, dtype=np.int64), np.array(k, dtype=np.int64)


def interpolate(d, gain, extra=4, coord=12, groups=128):
    j, k = tables(gain, extra, coord, groups)
    i, r = np.divmod(np.minimum(d,1048575),4096)
    f = (r >> (12-coord)) + k[r//(4096//groups)]
    value = even(j[i]*((1 << coord)-f) + j[i+1]*f, 1 << (coord+extra))
    return np.where(d >= 1048576, 0, value)


def exponent(d, exp="base2"):
    d = np.asarray(d, dtype=np.int64)
    assert d.min() >= 0 and d.max() < 1<<37
    if exp == "base2":
        t = even(np.minimum(d, 1048576)*94548,1<<24)
        table = np.rint(32768*np.exp2(-np.arange(256)/256)).astype(np.int64)
        return np.where(d >= 1048576, 0, even(table[t%256], 1 << (t//256)))
    if exp == "curve10":
        return interpolate(d, 32768, extra=0,coord=10,groups=64)
    if exp == "fine":
        return interpolate(d,32768)
    if exp == "wide":
        return interpolate(d,65535)
    raise ValueError(exp)


def evaluate(x, exp="base2", drop=0, *, func=None, gain=None, convert="nearest", ideal_alpha=False):
    q,k,v = ref.codes(x).transpose(1,0,2,3)
    score = q @ k.swapaxes(-1,-2)
    m0 = score[:,:,:8].max(axis=-1,keepdims=True)
    m = score.max(axis=-1,keepdims=True)
    gap = np.concatenate([m0-score[:,:,:8],m-score[:,:,8:],m-m0], axis=-1)
    all_e = exponent(gap,exp) if func is None else func(gap)
    if gain is None:
        gain = 65535 if exp == "wide" else 32768
    wide = gain > 32768
    a_den = 65536 if wide else 32768
    dscale = 1 if wide else 2
    p = np.minimum(65535,all_e[:,:,:16])
    a = all_e[:,:,16:]
    if wide and convert == "nearest":
        a = even(a*65536, gain)
    elif wide and convert == "ceil":
        a = 2*((a+1)//2)
    elif wide and convert == "exactone":
        a = np.where(m==m0,65536,a)
    elif wide and convert != "same":
        raise ValueError(convert)
    if ideal_alpha:
        a = np.rint(a_den*np.exp((m0-m)/65536)).astype(np.int64)
    p0,p1 = np.split(p,2,axis=-1)
    d0,d1 = [z.sum(axis=-1, keepdims=True) for z in (p0,p1)]
    u0,u1 = p0 @ v[:,:8],p1 @ v[:,8:]
    d = dscale*d1 + even(dscale*a*d0, a_den)
    b0,b1 = even(u0,1<<drop),even(u1,1<<drop)
    c = b1 + even(b0*a,a_den)
    n = c*dscale*(1<<drop)
    assert np.all((d>0) & (d<=1048576)) and n.max() < 1<<36
    y_unclipped = even(n,d)
    out = np.minimum(y_unclipped,65535)
    return dict(out=out, score=score,m0=m0,m=m,p=p,a=a,d0=d0,d1=d1,u0=u0,u1=u1,
                d=d,b0=b0,b1=b1,c=c,n=n,preclamp=y_unclipped)


def integer(x, exp="base2", drop=0):
    if exp in ("wide_eq","wideeq") and drop == 11:
        # Independent oracle: branch on exact QK equality, not on the encoded denominator.
        state = evaluate(x,"wide",11)
        exact = state["score"].min(axis=2,keepdims=True) == state["m"]
        assert np.array_equal(exact,state["d"]==1048560)
        v_sum = ref.codes(x)[:,2].sum(axis=1,keepdims=True)
        return np.where(exact,even(v_sum,16),state["out"])
    if (exp=="wide" and drop!=11) or (exp!="wide" and drop not in (0,10)):
        raise ValueError((exp,drop))
    return evaluate(x,exp,drop)["out"]


def stress():
    x = np.fromfile(GOLD/"stress.qkv.u16be",">u2").reshape(32,3,16,32)
    import csv
    with (GOLD/"stress_inputs.csv").open() as f:
        rows = list(csv.DictReader(f))
    assert [row["sha256"] for row in rows] == [ref.sha(row.tobytes()) for row in x]
    return ref.codes(x)
