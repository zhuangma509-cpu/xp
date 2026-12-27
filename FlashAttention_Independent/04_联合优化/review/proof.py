"""Independent proof of wide output error. Read the DUT constants, no project models."""
import hashlib, json, re, struct
from fractions import Fraction as F
from math import factorial
from pathlib import Path
from functools import lru_cache

R = Path(__file__).resolve().parents[1] / 'results'
G,H,S = 65535,65536,1 << 112

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def rne(n,d):
    q,r=divmod(n,d)
    return q+int(2*r>d or (2*r==d and q%2))

def rom():
    path = R/'eco/design/rtl/opt_exp_lane.v'
    text=path.read_text()
    seg=[(0,0)]*256
    raw=re.findall(r"8'd(\d+): segment=\{20'd(\d+),16'd(\d+)\};",text)
    assert len(raw)==233
    for j,(idx,c,b) in enumerate(raw):
        assert int(idx)==j
        seg[j]=(int(c),int(b))
    corr=[int(v) for _,v in re.findall(r"7'd(\d+): correction=6'd(\d+);", text)]
    assert len(corr)==128
    assert all(seg[j][0]-seg[j+1][0]==seg[j][1] for j in range(255))
    assert max(i+corr[i>>5] for i in range(4096))==4095
    assert '(|d[36:20]) ? 36\'d0 : segment(d[19:12])' in text
    return seg,corr

SEG,CORR = rom()

def wide(d):
    if d>=1<<20:return 0
    c,b=SEG[d>>12]
    f=(d&4095)+CORR[(d>>5)&127]
    num=(c<<12)-b*f
    assert 0<=num<1<<32 and 0<=b*f<1<<28
    return rne(num,H)

def mul(x,y):
    return (x[0]*y[0]//S, (x[1]*y[1]+S-1)//S)

# Positive Taylor series for exp(+1/H). Bound its tail by a geometric series.
# Reciprocal, then repeated interval squaring, independent of the numeric-agent recurrence.
L=sum(F(1,H**j*factorial(j)) for j in range(7))
U=L+F(1,H**7*factorial(7))/(1-F(1,8*H))
powers=[(S//U, -(-S//L))]
for j in range(20): powers.append(mul(powers[-1],powers[-1]))

@lru_cache(None)
def interval(d):
    s=(S,S)
    for j in range(d.bit_length()):
        if (d>>j)&1:s=mul(s,powers[j])
    return s

def full():
    low=[interval(i) for i in range(1024)]
    high=[interval(i<<10) for i in range(1025)]
    data=bytearray()
    minmargin=[(10**50,-1),(10**56,-1)]
    for d in range((1<<20)+1):
        p=wide(d);a=p+(p>>15)
        assert 0<=p<=G and 0<=a<=H and (p==G)==(d==0)
        data+=struct.pack('>H',p)
        # |P-Gt| <= c + b*t; |G*(A/H-t)| <= c + ba*t .
        # The absolute value minus an affine term is convex.
        for t in mul(low[d&1023],high[d>>10]):
            mp=532*S+1100*t-1000*abs(p*S-G*t)
            ma=H*(532*S+2101*t)-1000*G*abs(a*S-H*t)
            assert mp>=0 and ma>=0
            minmargin[0]=min(minmargin[0],(mp,d));minmargin[1]=min(minmargin[1],(ma,d))
    assert p==a==0 and wide(0)==G
    # d>2^20 follows from monotonic exp and the zero code.
    c,b,ba=F(532,1000),F(11,10),F(2101,1000)
    k=7*c+b+ba+7*ba*(c+b)/G
    assert k<15*c and b<15*c
    pre=15*c+F(1,2)+F(3072,G)
    assert pre<9
    assert G*G*32<1<<37 and G*G*8<1<<35 and G*8<1<<19
    assert G*8*H<1<<35 and G*16<1<<21 and rne(G*G*8,2048)<1<<24
    # Uniform-score detector and exact sum reconstruction. C lies within ±1
    # of G*S/2048, so testing integer interval endpoints covers all splits.
    max_c=2*rne(G*G*8,2048)
    low_delta=32;high_delta=0
    for ssum in range(16*G+1):
        lo=max(0,(ssum*G+2047)//2048-1)
        hi=min(max_c,ssum*G//2048+1)
        for C in (lo,hi):
            tmp=C+(C>>16)+16
            assert 0<=tmp<1<<25 and tmp>>5==ssum and ssum<<15<1<<35
            low_delta=min(low_delta,tmp-32*ssum)
            high_delta=max(high_delta,tmp-32*ssum)
    # Gap inputs of the two extreme signed witnesses lie below 2^20.
    witnesses=[]
    source=R.parent/'numeric/results/witness/qkv.u16be'
    records=source.read_bytes()
    assert len(records)==10*3072
    for i in range(10):
        vals=list(struct.unpack_from('>1536H',records,3072*i))
        q,k_,v=[vals[j:j+512] for j in range(0,1536,512)]
        assert q==q[:32]*16
        scores=[sum(a*b for a,b in zip(q[:32],k_[j:j+32])) for j in range(0,512,32)]
        g=[max(scores)-s for s in scores]
        p=[wide((max(scores[:8]) if j<8 else max(scores))-s) for j,s in enumerate(scores)]
        x=wide(min(g[:8]));x+=x>>15
        d=sum(p[8:])+rne(sum(p[:8])*x,H)
        u=[sum(p[j]*v[32*j] for j in range(m,m+8)) for m in (0,8)]
        n=2048*(rne(u[1],2048)+rne(rne(u[0],2048)*x,H))
        y=min(G,rne(n,d))
        t=[interval(h) for h in g]
        bounds=[F(sum(m[j]*v[32*l] for l,m in enumerate(t)),sum(m[1-j] for m in t)) for j in (0,1)]
        assert round(bounds[0])==round(bounds[1])
        target=round(bounds[0])
        witnesses.append(dict(id=i,lo=str(bounds[0]),hi=str(bounds[1]),target=target,y=y,error=y-target))
    assert {r['error'] for r in witnesses}>={-9,9}
    return dict(lane=sha(R/'eco/design/rtl/opt_exp_lane.v'),steps=len(data)//2,precision_bits=S.bit_length()-1,
        equal_scores=dict(peak_d=16*G, distinct_sums=16*G+1,max_C=max_c,correction_residual=[low_delta,high_delta]),
        table=hashlib.sha256(data).hexdigest(),minmargin_x1000_P_A_scaled_by_S_SH=minmargin,
        old_coefficient=float(k),pre_round=str(pre),pre_round_value=float(pre),max_integer_error=9,
        witnesses_sha256=sha(source),witnesses=witnesses)

if __name__=='__main__':print(json.dumps(full(),indent=2))
