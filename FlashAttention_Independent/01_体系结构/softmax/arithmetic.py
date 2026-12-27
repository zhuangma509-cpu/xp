"""Independent datapath. Decode the actual BASE2 ROM; the reference regenerates it."""
from pathlib import Path
import re
import sys
import numpy as np
HERE = Path(__file__).resolve().parent
COMMON = HERE.parents[1]/"common"
B = COMMON/"baseline/fa350"
D2 = HERE/"rtl2"
sys.path.insert(1,str(COMMON/"golden"))
import reference as ref

def load_x():
    x,meta = ref.public()
    # All 16 rows have different maxima or gaps. Alternate key groups and V
    # values to expose stale alpha, swapped halves and near-ties. No random source.
    add = []
    for scale in [1,17,129,256,709,4096,65534,65535]:
        q,k,v = np.zeros((3,16,32),np.int64)
        r = np.arange(16)
        q[r,r] = scale
        k[:,r] = (np.arange(16)[:,None]*17+r*31)%161
        k[r,r] = 65535-(r%2)
        k[(r+8)%16,r] = 65534-(r%3)
        v[:] = np.where((np.arange(32)+r[:,None])%3==0,65535,0)
        v[:,1] = np.arange(16)*4369
        add.append([q,k,v])
    x = np.concatenate([x,np.asarray(add)])
    assert len({k.tobytes() for k in x}) == 1206
    return x,meta

def rne(a,d):
    q,r = np.divmod(a,d)
    return q+((r*2>d) | ((r*2==d) & ((q&1)==1)))

def exponent(diff):
    text = (B/'rtl/exp_rom_base2.v').read_text()
    pairs = re.findall(r"8'd(\d+): data = 16'd(\d+)",text)
    assert [int(x) for x,_ in pairs]==list(range(256))
    lut = np.array([int(y) for _,y in pairs],np.int64)
    assert diff.min()>=0 and diff.max()<2**37
    t = np.where(diff>>20,8191,rne((diff&0xfffff)*94548,1<<24))
    return rne(lut[t&255],1<<(t>>8))

def satdiv(u,d):
    assert 0<=u.min() and u.max()<1<<35 and d.min()>=1<<16 and d.max()<=1<<20
    rem = np.minimum(u*2,d*65535)
    out = np.zeros_like(u)
    for bit in range(15,-1,-1):
        trial = d<<bit
        ok = rem>=trial
        rem -= ok*trial
        out |= (ok.astype(np.int64)<<bit)
    return out+((2*rem>d) | ((2*rem==d) & (out%2==1)))

def calculate(x, rows, lanes):
    """Replay each valid token and each fired 8x8 outer product across the batch."""
    n = len(x)
    assert x.dtype==np.int64
    q,k,v = x.transpose(1,0,2,3)
    s = np.zeros((n,4,8,8),np.int64)
    for a in rows:
        if 'fire' in a and a['fire'][0]=='Q':
            _,b,_,j = a['fire']
            g = b//2*8
            i = b%2*8
            s[:,b] += q[:,g:g+8,j,None]*k[:,None,i:i+8,j]
    peak = s.max(-1)
    old = np.repeat(peak[:,::2],2,axis=1)
    peak = np.maximum(peak,old)
    dif = {}
    out = {}
    p = np.full_like(s,-1)
    alpha = np.zeros_like(peak)
    sums = np.zeros_like(peak)
    red = np.zeros_like(s)
    pv = np.zeros((n,4,8,32),np.int64)
    for a in rows:
        if 'dif' in a:
            tok = a['dif']
            kind,b,r,j = tok
            assert tok not in dif
            if kind=='P':
                diff = peak[:,b,r,None]-s[:,b,r,j:j+lanes]
            else:
                diff = peak[:,b,r:r+lanes]-old[:,b,r:r+lanes]
            dif[tok] = diff
        if 'exp' in a:
            tok = a['exp']
            out[tok] = exponent(dif[tok])
        if 'fold' in a:
            kind,b,r,j = a['fold']
            z = out[a['fold']]
            if kind=='A':
                alpha[:,b,r:r+lanes] = z
            else:
                p[:,b,r,j:j+lanes] = z
                sums[:,b,r] += z.sum(1)
        if 'fire' in a and a['fire'][0]!='Q':
            op,b,sl,j = a['fire']
            lhs = p[:,b,:,j,None]
            assert lhs.min()>=0
            if op=='R':
                # Wave result has eight columns. Discard seven zero columns.
                red[:,b] += lhs*np.eye(1,8,dtype=np.int64)
            else:
                target = slice(8*sl,8*sl+8)
                pv[:,b,:,target] += lhs*v[:,None,b%2*8+j,target]
    assert len(dif)==len(out)==272//lanes and p.min()>=0
    if red.any():
        assert (red[:,:,:,0]==sums).all() and not red[:,:,:,1:].any()
        sums = red[:,:,:,0]
    a = alpha[:,1::2]
    denominator = sums[:,1::2]*2+rne(sums[:,::2]*a,1<<14)
    numer = pv[:,1::2]+rne(pv[:,::2]*a[...,None],1<<15)
    y = satdiv(numer,denominator[...,None]).reshape(n,16,32)
    return dict(score=s,old=old,peak=peak,dif=dif,exp=out,p=p,alpha=alpha,sums=sums,
                pv=pv,d=denominator,u=numer,out=y)

def compare(z,reference):
    for name,key in [('score','S'),('p','P'),('pv','U')]:
        for j in range(2):
            val = z[name][:,j::2]
            x = reference[key+str(j+(key=='U'))]
            assert np.array_equal(val.reshape(x.shape),x), (name,j)
    for val,key in [(z['alpha'][:,1::2],'A'),(z['sums'][:,::2],'D1'),(z['sums'][:,1::2],'D2'),
                    (z['d'],'D'),(z['u'],'U'),(z['out'],'out')]:
        x = reference[key]
        assert np.array_equal(val.reshape(x.shape),x),key

def pack(seq,w):
    return sum(int(x)<<(w*i) for i,x in enumerate(seq))

def internal_check(path,plan,z,n,rows):
    # All completed frames, all token inputs (E), outputs (F) and block commits (S).
    total = 0
    def expected():
        for e,(idx,_,_,_,_,cut,*_) in enumerate(plan):
            if cut:
                continue
            for step in rows:
                t = step['t']
                for event,op,key,width in [('exp','E','dif',37),('fold','F','exp',16)]:
                    if event not in step:
                        continue
                    tok = step[event]
                    typ,b,r,j = tok
                    if n==8 and typ=='A':
                        r = 7  # unused underflow of baseline count-1
                    tag = ((typ=='A')<<7) | b<<5 | r<<2 | (1 if typ=='A' and n==2 else j//n)
                    yield op,e,t,tag,pack(z[key][tok][idx],width)
                if 'sm' in step:
                    b,r = step['sm']
                    yield ('S',e,t,b*8+r,pack(z['p'][idx,b,r],16),z['alpha'][idx,b,r],z['sums'][idx,b,r],
                           z['d'][idx,b//2,r] if b%2 else 0,z['old'][idx,b,r],z['peak'][idx,b,r])
    with path.open() as f:
        for target in expected():
            line = f.readline()
            try:
                op,e,t,*vals = line.split()
                got = op,int(e),int(t),*map(lambda a:int(a,16),vals)
            except ValueError as exc:
                raise AssertionError((total,line,target)) from exc
            assert got==target,(total,got,target)
            total += 1
        assert f.readline()==''
    return total
