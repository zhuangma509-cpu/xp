"""只改指定算术节点的误差分解及缩位组合。"""
import numpy as np
from model import evaluate, H, L, rne, exponent


def steps(g, name):
    if name=='gain':
        return np.rint(H*np.exp2(-g*94548./2**32)).astype(np.int64)
    if name=='address':
        t=rne(np.minimum(g,2**20)*94548,2**24)
        return np.rint(H*np.exp2(-t/256.)).astype(np.int64)
    if name.startswith('curve_'):
        j,r=np.divmod(np.minimum(g,2**20-1),4096)
        c=H*np.exp(-np.arange(257)/16.)
        # 用原始 r 或校正 F 做两端插值，独立考察节点舍入与系数近似。
        if name=='curve_real_nodes':
            f=r/4096
        elif name=='curve_linear':
            c=np.rint(c)
            f=r/4096
        elif name=='curve_floor':
            c=np.rint(c)
            f=(r//4)/1024
        elif name=='curve_corrected':
            s=64*np.arange(64)+31.5
            k=np.rint(1024*np.expm1(-s/65536)/np.expm1(-1/16) - s/4 + .375)
            k[[0,-1]]=0
            f=(r//4+k[r//64])/1024
        else:
            raise KeyError(name)
        return np.where(g>=2**20,0,np.rint((1-f)*c[j]+f*c[j+1]).astype(np.int64))
    if name=='ideal_lut_clip':
        return np.where(g>524288,0,exponent(g,'ideal'))
    return exponent(g,name)


def ratio(n,d,rounding='rne'):
    pre=n/d
    if rounding=='rne':
        q=rne(n,d)
    elif rounding=='truncate':
        q=n//d
    elif rounding=='half_up':
        q=(2*n+d)//(2*d)
    else:
        raise KeyError(rounding)
    return np.minimum(q,L), pre/256


def stages(x,z):
    """保持相同输入。未舍入合并用整数乘积和做等尺度有理数。"""
    v=x[:,2]
    s=z['S']
    for m in ('ideal','base2','lut','curve10'):
        w=exponent(s.max(-1,keepdims=True)-s,m)
        yield 'row_'+m,ratio(w@v,w.sum(-1,keepdims=True))
    for m in ('ideal','ideal_lut_clip','gain','address','base2','lut','curve_real_nodes',
              'curve_linear','curve_floor','curve_corrected','curve10'):
        p,a=steps(z['gp'],m),steps(z['ga'],m)
        l,r=p[...,:8],p[...,8:]
        d=a*l.sum(-1,keepdims=True)
        n=a*(l@v[:,:8])
        d2=H*r.sum(-1,keepdims=True)
        n2=H*(r@v[:,8:])
        yield m+'_exact',ratio(n+n2,d+d2)
        # 先放大至 U 的 H 倍与 D 的 H/2 倍，在同一整尺度上配对。
        dr=(H//2)*rne(d,H//2)
        nr=H*rne(n,H)
        if m in ('base2','lut','curve10','ideal'):
            yield m+'_onlyD',ratio(n+n2,dr+d2)
            yield m+'_onlyU',ratio(nr+n2,d+d2)
            yield m+'_truncate',ratio(nr+n2,dr+d2,'truncate')
            yield m+'_half_up',ratio(nr+n2,dr+d2,'half_up')
        yield m+'_merge',ratio(nr+n2,dr+d2)


def scans():
    for field in ('q','k','v','score','p','a','den','num','block'):
        limit={'score':16,'num':16,'block':15,'den':12}.get(field,8)
        for d in range(1,limit+1):
            yield f'{field}{d}', {field:d}
    for d in [1,2,4,8]:
        for fields in (('q','k'),('q','k','v'),('p','a'),('score','p','a'),
                       ('den','num'),('v','score','p','a','den','num')):
            yield '_'.join(fields)+str(d), dict.fromkeys(fields,d)
    for i,cfg in enumerate([
        dict(score=4,den=1,block=10),dict(den=1,block=10),
        dict(den=2,block=10),dict(score=4,block=10),
        dict(score=4,den=1,num=10,p=1,a=1),dict(score=4,v=1,den=1,block=10),
        dict(q=1,k=1,v=1,score=4,p=1,a=1,den=1,num=10),
        dict(pmode='curve10',block=10),dict(pmode='curve10',score=4,den=1,block=10),
        dict(pmode='curve10',score=4),dict(pmode='curve10',p=1,a=1),
        dict(pmode='curve10',den=1),dict(pmode='curve10',block=5),
        dict(pmode='curve10',block=14)]):
        yield f'mix{i:02}',cfg


def paired(y,y0,t):
    errs=np.abs(y-t)
    old=np.abs(y0-t)
    delta=errs-old
    sums=delta.sum((1,2))
    return dict(changed=np.count_nonzero(y!=y0),
                improved=(delta<0).sum(),regressed=(delta>0).sum(),
                improved_frames=(sums<0).sum(),regressed_frames=(sums>0).sum(),
                gain=(old-errs).mean(),largest_penalty=delta.max(),
                largest_gain=-delta.min(),max_output_move=np.abs(y-y0).max())
