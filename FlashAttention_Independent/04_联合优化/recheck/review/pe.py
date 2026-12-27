"""Scalar golden independent of project models. QK halves, routing, multiplier and accumulator checked in watch.sv."""
from teacher import CANDIDATES,R,sha,sources,run,words
import tempfile,json,sys,subprocess,numpy as np,concurrent.futures as cf
from decimal import Decimal as D,getcontext
from functools import lru_cache
getcontext().prec=86
def rne(n,d):
    q,r=divmod(int(n),int(d))
    return q+int((2*r>int(d)) or (2*r==int(d) and q%2))
@lru_cache(None)
def weight(d,base):
    d=int(d)
    if d>=1<<20:return 0
    if base:
        t=rne(94548*d,1<<24)
        return rne(round(32768*D(2)**(-D(t%256)/256)),1<<(t//256))
    j,r=divmod(d,4096)
    c=round(65535*16*(-D(j)/16).exp())
    b=round(65535*16*(-D(j+1)/16).exp())
    s=D(32*(r//32))+D('15.5')
    k=round(4096*(1-(-s/65536).exp())/(1-(-D(1)/16).exp())-s) if 32<=r<4064 else 0
    return rne(c*4096-(c-b)*(r+k),65536)
def spec(x,base):
    q,k,v=x.tolist()
    y,pv=[],[]
    for qr in q:
        score=[sum(a*b for a,b in zip(qr,kr)) for kr in k]
        m0,m=max(score[:8]),max(score)
        p=[weight((m0 if i<8 else m)-s,base) for i,s in enumerate(score)]
        pv.append(p)
        beta=weight(m-m0,base)
        alpha=beta if base else rne(beta*65536,65535)
        z=[]
        for col in range(32):
            u,w=(sum(p[j]*v[j][col] for j in range(b,b+8)) for b in (0,8))
            if base:
                den=2*sum(p[8:])+rne(sum(p[:8])*alpha,16384)
                num=2*(w+rne(u*alpha,32768))
            elif len(set(score))==1:
                den=16
                num=sum(row[col] for row in v)
            else:
                den=sum(p[8:])+rne(sum(p[:8])*alpha,65536)
                num=2048*(rne(w,2048)+rne(rne(u,2048)*alpha,65536))
            z.append(min(65535,rne(num,den)))
        y.append(z)
    return np.array(y),np.array(pv)
def cases():
    rng=np.random.default_rng(2026122621)
    a=rng.integers(0,65536,(8,3,16,32),dtype=np.int64)
    a[0]=65535                     # full-scale u37 adder, full-scale PV
    a[1,:2]%=88                    # non-degenerate P in both blocks
    a[2,1]=0;a[2,2]=0
    a[2,2,0]=np.arange(32)*16+8    # equal scores, even and odd lower neighbor
    a[3,0]=65535;a[3,1]=65535
    a[3,0,:,31]=1;a[3,1,14,31]-=1 # almost equal with large 37-bit common offset
    # Reconstruct prior published ±9 score patterns, placing the two factors in opposite halves.
    report=[]
    for i,(d,h,f,z) in enumerate([(478114,101,594920,65426),(528783,233,561152,65371)],4):
        a[i]=0
        m=max(d+h,f)
        score=[m-d]+[m-d-h]*7+[m]+[m-f]*7
        a[i,0,:,0]=65535;a[i,0,:,31]=1
        for j,s in enumerate(score):a[i,1,j,0],a[i,1,j,31]=divmod(s,65535)
        a[i,2,8]=z
        exact=D(z)/sum((D(s-m)/65536).exp() for s in score)
        report.append(dict(index=i,mathematical=str(exact),rne=round(exact),base2=int(spec(a[i],True)[0][0,0]),
                           wide_eq=int(spec(a[i],False)[0][0,0])))
    # Cross-half cancellation with position signatures in Q and K. All V are distinct on frame 6.
    a[6,0,:,:16]%=64
    a[6,0,:,16:]=a[6,0,:,:16]
    a[6,1,:,16:]=65535-a[6,1,:,:16]
    a[6,2]=rng.choice(65536,(16,32),replace=False)
    # Frame 7 has fully independent high-range Q/K/V.
    return a,report
def main():
    dst=R/sys.argv[1]
    assert dst.parent==R
    dst.mkdir()
    x,report=cases()
    (dst/'tail.json').write_text(json.dumps(report,indent=2)+'\n')
    refs={base:''.join(words(a)+words(y)+words(p) for a in x for y,p in [spec(a,base)]) for base in [False,True]}
    def test(key):
        c=CANDIDATES[key][1]
        with tempfile.TemporaryDirectory(dir=dst) as tmp:
            work=R/tmp
            (work/'cases.mem').write_text(refs[key=='exact'])
            cmd=['iverilog','-g2012','-DSYNTHESIS','-s','watch',f'-Pwatch.C={c}','-o','observe.vvp',*sources(key),R/'watch.sv']
            (dst/f'{key}.compile').write_text(' '.join(map(str,cmd))+'\n'+run(cmd,work))
            ok=run(['vvp','-N','observe.vvp'],work,120)
            assert 'PASS complete=25 interrupted=17' in ok
            (dst/f'{key}.log').write_text(ok)
            bad=subprocess.run(['vvp','-N','observe.vvp','+force_wrong_product'],cwd=work,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
            assert bad.returncode!=0 and 'prod PE=53 c=111 actual=00000000 expected=fffe0001' in bad.stdout,bad.stdout[:400]
            (dst/f'{key}.fault').write_text(bad.stdout)
            print('PASS',key,c,sha(work/'cases.mem'))
    with cf.ThreadPoolExecutor(2) as pool:list(pool.map(test,CANDIDATES))
if __name__=='__main__':main()
