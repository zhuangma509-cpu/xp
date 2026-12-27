"""逐阶段边界证据、理论位宽和独立标量抽查。"""
from decimal import Decimal, localcontext
from fractions import Fraction
from functools import lru_cache
import numpy as np
from model import exponent, rne, H, L


def width_table():
    rows=[]
    def line(name,high,impl,unit,low=0):
        bits=high.bit_length()
        assert bits<=impl
        rows.append(dict(stage=name,lower_bound=low,upper_bound=high,min_unsigned=bits,
                         allocated=impl,scale=unit))
    line('Q,K,V,O',L,16,8)
    line('qk',L**2,32,16)
    line('score,max,difference',32*L**2,37,16)
    line('LUT_valid_address_product',255*2**19,28,19)
    line('base2_valid_address_product',(2**20-1)*94548,37,24)
    line('base2_valid_t',5909,13,8)
    line('P,A',H,16,15)
    line('D1',8*H,19,15,H)
    line('D2',8*H,19,15)
    line('D1*A',8*H**2,35,30)
    line('RNE(D1*A/2^14)',16*H,21,16)
    line('D',32*H,21,16,2*H)
    line('P*V',H*L,32,23)
    line('U1,U2_at_array',8*H*L,37,23)
    line('U1_low_bits_for_history',8*H*L,35,23)
    line('U1*A',8*H**2*L,51,38)
    line('U',16*H*L,35,23)
    line('2U',32*H*L,37,23)
    line('65535D',32*H*L,37,23)
    line('remainder',32*H-1,21,23)
    line('twice_remainder',64*H-2,22,23)
    line('floor_after_preclip',L,16,8)
    for t in (5,10,14):
        bound=8*H*L >> t
        line(f'u{t}_B',bound,34-t,23-t)
        line(f'u{t}_B*A',bound*H,50-t,38-t)
        line(f'u{t}_C',2*bound,35-t,23-t)
    return rows


def coverage(z,group,mode,t):
    s,p,a=z['S'],z['P'],z['A']
    d,u,b=z['D'],z['U'],z['B1']
    n=2*u
    q,r=np.divmod(n,d)
    raw=rne(n,d)
    parity=(2*r==d)
    w=1<<t
    assert z['B1'].max()<=8*H*L//w and z['B2'].max()<=8*H*L//w
    assert z['C'].max()<=16*H*L//w
    return dict(dataset=group,mode=mode,S_max=s.max(),ties=((s==s.max(-1,keepdims=True)).sum(-1)>1).sum(),
                new_peak=(z['ga']>0).sum(),a_zero=(a==0).sum(),a_full=(a==H).sum(),
                p_zero=(p==0).sum(),D_min=d.min(),D_max=d.max(),U_min=u.min(),U_max=u.max(),
                d_half=((z['D1']*a%(H//2))==H//4).sum(),u_half=((b*a%H)==H//2).sum(),
                block_half=sum(((z['U'+str(i)]%w)*2==w).sum() for i in [1,2]),
                out_half_even=(parity & (q%2==0)).sum(),out_half_odd=(parity & (q%2==1)).sum(),
                exact_limit=(n==L*d).sum(),above_before_rne=(n>L*d).sum(),
                above_after_rne=(raw>L).sum(),full_scale=(z['out']==L).sum())


def crossing(x,z,t,mode):
    for a in range(1072,1200,8):
        b=a+6
        assert np.array_equal(x[a,0],x[b,0])
        assert np.array_equal(x[a,1:],np.roll(x[b,1:],8,axis=1))
        assert np.array_equal(t[a],t[b])
        diff=np.abs(z['out'][a]-z['out'][b])
        yield dict(mode=mode,original=a,exchanged=b,different=np.count_nonzero(diff),
                   max_diff=diff.max(),mae_orig=np.abs(z['out'][a]-t[a]).mean(),
                   mae_swap=np.abs(z['out'][b]-t[b]).mean())


def trace(group,mode,x,z,real,t,pos):
    i,r,c=pos
    v=x[i,2,:,c]
    s=z['S'][i,r]
    d=z['D'][i,r,0]
    u=z['U'][i,r,c]
    p=z['P'][i,r]
    a=z['A'][i,r,0]
    gd=s.max()-s
    ref=np.exp(-gd/65536.)
    ref/=ref.sum()
    imp=p.astype(float)
    imp[:8]*=a/H
    imp/=imp.sum()
    result=(imp@v)
    summary=dict(dataset=group,mode=mode,id=i,row=r,col=c,m0=s[:8].max(),m=s.max(),
                 rise=z['ga'][i,r,0],alpha=a,D1=z['D1'][i,r,0],D2=z['D2'][i,r,0],
                 U1=z['U1'][i,r,c],U2=z['U2'][i,r,c],B1=z['B1'][i,r,c],B2=z['B2'][i,r,c],
                 D=d,C=z['C'][i,r,c],U=u,reference_raw=real[i,r,c]*256,
                 target=t[i,r,c],before_merge_quant=result,before_output_rne=2*u/d,
                 quotient=2*u//d,remainder=2*u%d,rounded=rne(2*u,d),out=z['out'][i,r,c],
                 signed_error=z['out'][i,r,c]-t[i,r,c])
    details=[]
    for j in range(16):
        details.append(dict(dataset=group,mode=mode,id=i,row=r,col=c,key=j,V=v[j],
                            score=s[j],gap=gd[j],local_diff=z['gp'][i,r,j],P=p[j],
                            real_weight=ref[j],premerge_weight=imp[j],
                            contribution=(imp[j]-ref[j])*v[j]))
    assert abs(sum(e['contribution'] for e in details)-(result-real[i,r,c]*256))<1e-8
    return summary,details


@lru_cache(maxsize=100000)
def scalar_exp(mode,g):
    with localcontext() as ctx:
        ctx.prec=90
        def w(n):
            return round(H*(Decimal(-n)/65536).exp())
        if mode=='ideal':
            return w(g)
        if mode=='base2':
            if g>=2**20:
                return 0
            k,f=divmod(round(Fraction(94548*g,2**24)),256)
            m=round(H*Decimal(2)**(Decimal(-f)/256))
            return round(Fraction(m,2**k))
        if mode=='lut':
            if g>2**19:
                return 0
            j=round(Fraction(g*255,2**19))
            return round(H*(Decimal(-8*j)/255).exp())
        if mode=='curve10':
            if g>=2**20:
                return 0
            j,r=divmod(g,4096)
            i=r>>6
            if i in (0,63):
                k=0
            else:
                q=Decimal(64*i)+Decimal('31.5')
                k=round(1024*(1-(-q/65536).exp())/(1-Decimal('-0.0625').exp())-16*i-Decimal('7.5'))
            f=r//4+k
            c=w(j*4096)
            return round(c-Fraction((c-w((j+1)*4096))*f,1024))
        raise KeyError(mode)


def scalar_check(x,z,mode,t,indices):
    """Python 任意长整型、Decimal 系数与 Fraction 舍入，按嵌套循环复核。"""
    for i in indices:
        q,k,v=x[i].tolist()
        for r in range(16):
            s=[sum(a*b for a,b in zip(q[r],row)) for row in k]
            m0,m=max(s[:8]),max(s)
            p=[scalar_exp(mode,(m0 if j<8 else m)-val) for j,val in enumerate(s)]
            a=scalar_exp(mode,m-m0)
            d=2*sum(p[8:])+round(Fraction(a*sum(p[:8]),H//2))
            assert (s,p,a,d)==(z['S'][i,r].tolist(),z['P'][i,r].tolist(),z['A'][i,r,0],z['D'][i,r,0])
            for c in range(32):
                b1,b2=[round(Fraction(sum(p[j]*v[j][c] for j in js),2**t))
                       for js in (range(8),range(8,16))]
                y=min(L,round(Fraction((b2+round(Fraction(a*b1,H)))<<(t+1),d)))
                assert y==z['out'][i,r,c],(i,r,c,y)


def lane_summary():
    # 单元级独立数值检查，非 RTL 完成计数。
    g=np.arange(2**20+1)
    real=H*np.exp(-g/65536.)
    for mode in ('base2','lut','curve10','ideal'):
        e=exponent(g,mode)
        assert e[0]==H and e.min()==0 and np.all(np.diff(e)<=0)
        err=np.abs(e-real)
        # 统一按理想权重至少 1/256 统计相对误差。
        meaningful=real>=H/256
        idx=[0,1,88,89,1028,1029,262144,524288,524289,726732,726733,727007,727008,
             1048575,1048576,32*L**2,2**37-1]
        idx+=list(range(0,2**20,251))
        # 额外抽取最接近量化半格的 64 处。
        idx+=np.argsort(np.abs(real%1-.5))[:64].tolist()
        idx=sorted(set(idx))
        np.testing.assert_array_equal([scalar_exp(mode,i) for i in idx],exponent(np.array(idx),mode))
        yield dict(mode=mode,points=len(g),scalar_checked=len(idx),zero_at=np.where(e==0)[0][0],
                   E0=e[0],nonmonotonic=np.count_nonzero(np.diff(e)>0),
                   q15_mae=err.mean(),q15_max=err.max(),q15_max_d=err.argmax(),
                   max_relative_gt_eq_1_over_256=(err[meaningful]/real[meaningful]).max())
