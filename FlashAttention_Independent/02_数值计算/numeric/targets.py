"""整行、在线及仅尾部截断的真实指数参考。与 RTL 指数和量化无关。"""
from decimal import Decimal, localcontext
from functools import lru_cache
import numpy as np
from model import diffs


@lru_cache(maxsize=100000)
def residual_exponent(d, precision):
    with localcontext() as ctx:
        ctx.prec = precision
        return (Decimal(-d)/65536).exp()


def half_side(gaps, vals, active, lower):
    # 直接判断 Σ exp(-g/65536) [2v-(2m+1)] 的符号。
    # 按全局分差合并，恰好抵消的指数同类项要先删除。
    coef={}
    for j in range(16):
        if active[j]:
            g=int(gaps[j])
            coef[g] = coef.get(g,0) + 2*(int(vals[j])-lower)-1
    nz = sorted((g,c) for g,c in coef.items() if c)
    if not nz:
        return lower+(lower&1), True, 0
    offset = nz[0][0]
    sides=[]
    for precision in (96,144):
        with localcontext() as ctx:
            ctx.prec = precision
            value=sum(c*residual_exponent(g-offset,precision) for g,c in reversed(nz))
            if abs(value)<Decimal(10)**(14-precision):
                raise ArithmeticError(f'半格需提高精度 {nz}')
            sides.append(int(value>0))
    assert sides[0] == sides[1]
    return lower+sides[0], False, offset


def target(x, style, label, audit, evidence=None):
    q,k,v=x.astype(np.int64,copy=False).transpose(1,0,2,3)
    s=q@k.swapaxes(1,2)
    g=s.max(axis=2,keepdims=True)-s
    active=np.ones_like(g,bool)
    if style=='row':
        w=np.exp(-g/65536.)
        raw=(w@v)/w.sum(axis=2,keepdims=True)
    else:
        d,a=diffs(s)
        # 显式按原在线结构逐块生成未归一化权重和加权和。
        if style=='online':
            ok=np.ones_like(d,bool)
            keep=np.ones_like(a,bool)
        else:
            stop={'lut_clip':524289,'base2_clip':2**20,
                  'base2_firstzero':726733,'curve10_firstzero':727008}[style]
            ok=d<stop
            keep=a<stop
        active=ok.copy()
        active[...,:8]&=keep
        p=np.exp(-d/65536.)*ok
        alpha=np.exp(-a/65536.)*keep
        left,right=p[...,:8],p[...,8:]
        raw=((left@v[:,:8])*alpha+(right@v[:,8:]))/(
             left.sum(-1,keepdims=True)*alpha+right.sum(-1,keepdims=True))
    y=np.rint(raw).astype(np.int64)
    boundary=np.argwhere(np.abs(raw-np.floor(raw)-.5)<=1e-8)
    ties=adjusted=shifted=0
    for i,r,c in boundary:
        val=raw[i,r,c]
        high,tied,offset=half_side(g[i,r],v[i,:,c],active[i,r],int(val))
        before=y[i,r,c]
        adjusted+=int(high!=before)
        shifted+=int(offset>0)
        ties+=tied
        if evidence is not None:
            evidence.append(dict(dataset=label,id=i,row=r,col=c,float64=val,naive=before,
                                 audited=high,exact=int(tied),shift=offset))
        y[i,r,c]=high
    audit.append(dict(dataset=label,style=style,words=y.size,window='1e-8',precisions='96/144',
                      near=len(boundary),exact_halves=ties,shifted=shifted,corrected=adjusted))
    return raw/256,y
