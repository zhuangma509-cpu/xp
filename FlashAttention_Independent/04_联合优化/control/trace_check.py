"""Follow each teacher output through PV merge, six divider groups, packing and ordered commit."""
from pathlib import Path
from audit import P,T,txt,sha,save
import json,csv,collections,sys,re
ends=[1,4,7,10,13,15]
def parse(f):
    rows={};d=f/'pipeline.txt'
    for l in txt(d).splitlines():
        name,t,*a=l.lower().split()
        rows[name,int(t)]=a
    assert len(rows)==323*17
    return rows
def rne(n,d):
    q,r=divmod(n,d)
    return q+int(2*r>d or 2*r==d and q%2)
def col(row,i):return row[-4*(i+1):len(row)-4*i]
def path(S,z,i,F,w):
    n=str(i%4); t=F-2+i//4; begin=t-6
    m=S['m'+n,begin-2];u=S['m'+n,begin]
    taps=[(begin-2,k,v) for k,v in zip(['B0','B1','alpha'],m[:3])]
    taps+= [(begin,k,v) for k,v in zip(['C','U_hi','D'],u[3:6])]
    for j,end in enumerate(ends):
        for step in range(ends[j-1]+1 if j else 1,end+1):
            taps.append((begin+j,'trial%d'%step,S['a'+n,begin+j][step-1]))
        for tag in ('r','d'):taps.append((begin+j+1,tag+str(end),S[tag+n,begin+j+1][j]))
    taps.append((t,'norm',S['m'+n,t][6]))
    q=S['q',F];a=S['q',w]
    taps.extend([(F,k,q[j]) for k,j in [('produce',0),('index',1),('store',2)]])
    taps.append((F,'pack',col(q[4],i)))
    if F!=w:
        taps.extend([(w,'load',a[3]),(w,'saved',col(a[5],i))])
    taps.append((w,'external',col(a[7],i)))
    return taps
def verify(taps,z,F,w):
    v={k:int(x,16) for _,k,x in taps}
    assert v['C']==v['B1']+rne(v['B0']*v['alpha'],65536)==v['U_hi']
    N=v['C']*2048;D=v['D']
    assert D>=65535 and D<16*65535 and N>>16<D
    r=N>>16;b=N&65535
    for j in range(16):
        r=(r*2+(b>>15)+(-D if r>=0 else D));b=((b<<1)&65535)+(r>=0)
        if j: assert v['trial'+str(j)]==r%(1<<22)
        if j in ends:assert v['r'+str(j)]==r%(1<<22) and v['d'+str(j)]==D
    assert v['pack']==v['norm']==v['external']==min(65535,rne(N,D))
    assert v['index']==z and v['produce']==1 and v['store']==int(F!=w)
    if F!=w:assert v['load']==z%32 and v['saved']==v['pack']
def analyze(dest,rtlonly):
    meta=json.loads(txt(T/'guard6/full/pass.json'))
    S=parse(dest/'rtl');ref=P/'physical/gate_g6_slow-paired'
    G=S if rtlonly else parse(dest/'slow-paired')
    if not rtlonly:
        for m in ['rtl','slow-paired']:
            for f in ('bus.txt','output.mem'):
                assert sha(dest/m/f)==sha(ref/m/f)
    reports=[];detail=[]
    for h,z in enumerate(meta['order']):
        F=meta['first']+2*h;w=meta['writes'][z]
        for i in range(8):
            rhs=path(S,z,i,F,w);lhs=path(G,z,i,F,w)
            verify(rhs,z,F,w)
            diff=[]
            for (t,k,x),(t0,k0,y) in zip(lhs,rhs,strict=True):
                assert (t,k)==(t0,k0)
                if x!=y:diff.append(k)
                if not rtlonly and (x!=y or lhs[-1]!=rhs[-1]):
                    detail.append(dict(row=z//4,col=z%4*8+i,physical_lane=i%4,cycle=t,signal=k,rtl=y,delayed=x,
                            xor=f'{int(x,16)^int(y,16):x}' if not re.search('[xz]',x) else 'unknown'))
            reports.append(dict(row=z//4,col=z%4*8+i,physical_lane=i%4,produced=F,commit=w,first_diff=diff[0] if diff else '',diff=' '.join(diff),
                          rtl=rhs[-1][-1],delayed=lhs[-1][-1],wrong=int(lhs[-1]!=rhs[-1])))
    print('verified all',len(reports),'RTL datapaths at sampled edges')
    if not rtlonly:
        print('first differing signals:',collections.Counter(a['first_diff'] for a in reports))
        for q in reports:
            if q['wrong']:print(q)
        save('observed_words.csv',reports);save('observed_stages.csv',detail)
if __name__=='__main__':analyze(P/'physical/paired_monitor','--rtl' in sys.argv)
