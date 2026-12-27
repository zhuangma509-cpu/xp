"""Executable edge model. c=1 accepts start. Read responses land on the next edge.
No wrapping or modulo-time arithmetic. All addresses are measured in vectors.
"""
import csv,json
from pathlib import Path
from collections import defaultdict
ROOT=Path(__file__).resolve().parent
def compute(first_issue=19,backend=7,p1_delay=0):
    now=defaultdict(dict)
    def mark(c,what,v):
        assert what not in now[c],(c,what)
        now[c][what]=v
    writes={}
    for i in range(192):
        if i<128:
            typ=('Q','K','K','Q')[i//16%4]
            group=i//16%4//2
            line=i//64*16+i%16
        else:
            typ='V'
            group=i//8%2
            line=i%8*4+(i-128)//16
        assert (typ,group,line) not in writes
        writes[typ,group,line]=i+3
        mark(i+2,'read',f'{typ}{group}.{line}')
    cap={}
    lifetime=defaultdict(list)
    for i in range(128):
        c=i+first_issue; g=i//32%2; k=i//16%2; d=i//64*16+i%16
        mark(c,'issue',f'QK{g}{k}.{d}')
        for t,b in [('Q',g),('K',k)]:
            assert writes[t,b,d]<=c,(c,t,b,d)
            lifetime[t,b,d].append(c)
            if t=='Q' and not g: assert writes[t,1,d]>c
            if t=='K': assert writes['V',k,d]>c
        if i%16==15:
            for r in range(8):
                mark(c+9+r,'raw',f'{g}{k}.{r}.{i//64}')
                if d==31:
                    cap[g,k,r]=c+10+r
                    mark(c+10+r,'score',f'{g}{k}.{r}')
    ready={}; gaps=[]; m_gaps=[]
    for b,start in enumerate([111,130+p1_delay,148+p1_delay,164+p1_delay]):
        g,k=divmod(b,2); c=start
        for r in range(8):
            if k and r%4==0:
                mark(c,'prefetch',f'A{g}.{r}')
                for u in range(r,r+4):
                    assert c+1>cap[g,k,u]+3
                    if not g:assert c+1<cap[1,0,u]+3
                c+=1
            for j in range(2):
                assert cap[g,k,r]<c
                if not g:assert c<cap[1,k,r]
                assert c+1>cap[g,k,r]+3
                if b<3:
                    over=cap[(b+1)//2,(b+1)%2,r]+3
                    m_gaps.append(over-(c+1))
                    assert c+1<over,(c,b,r)
                mark(c,'prefetch',f'P{g}{k}.{r}.{j}')
                if j:
                    ready[g,k]=c+7
                    mark(c+7,'sm_out',f'{g}{k}.{r}')
                c+=1
    pair={}
    for i in range(128):
        c=first_issue+128+i; g=i//64; k=i//8%2; s=i//16%4
        mark(c,'issue',f'PV{g}{k}.{s}.{i%8}')
        if i%8==0: gaps.append(c-ready[g,k])
        assert ready[g,k]<c,(c,g,k)
        for sub in ([s] if not g else [2*(s%2),2*(s%2)+1]):
            assert writes['V',k,i%8*4+sub]<c,(c,g,k,s)
        if i%8==7:
            for r in range(8):
                mark(c+9+r,'raw',f'PV{g}{k}.{s}.{r}')
                y=8*g+(4*(s//2)+2*(r//4)+r%2 if g else r)
                x=(2*(s%2)+r//2%2 if g else s)
                pair[4*y+x,k]=c+9+r
    order=[]
    t=0
    for g in range(2):
        for s in range(4):
            for r in range(8):
                z=(32+16*(s//2)+2*(s%2)+4*(r//2)+r%2) if g else 4*r+s
                t=max(t+2,pair[z,1],pair[z,0]+1)
                mark(t,'take',z);mark(t+1,'take_hi',z)
                mark(t+backend,'offer',z);order.append(z)
    assert sorted(order)==list(range(64))
    wait=set();peak=0; w=[];bypass=0
    for c in range(1,t+backend+65):
        a=now[c].get('offer')
        h=len(w)
        forward=c>193 and a==h
        if a is not None and not forward:
            assert (a^32) not in wait and a not in wait
            wait.add(a)
        if c>193 and (h in wait or forward):
            if forward:bypass+=1
            else:wait.remove(h)
            mark(c,'write',h);w.append(c)
        peak=max(peak,len(wait))
        mark(c,'rob',len(wait))
        if len(w)==64:break
    assert len(w)==64 and not wait
    out=dict(first_issue=first_issue,first_scores=[cap[g,k,0] for g in range(2) for k in range(2)],
      first_offer=t+backend-126,first_write=w[0],cycles=w[-1],peak=peak,bypass=bypass,
      p_last=list(ready.values()),p_slack=min(gaps)-1,max_reuse_slack=min(m_gaps)-1,
      k_to_v=min(writes['V',k,d]-max(lifetime['K',k,d]) for d in range(32) for k in range(2)),
      order=order,writes=w)
    return out,now
if __name__=='__main__':
    for variant,delay in [('rapid',7),('guard6',10)]:
        o,tr=compute(backend=delay)
        print(variant,o)
        (ROOT/f'{variant}.json').write_text(json.dumps(o,indent=2)+'\n')
        with (ROOT/f'{variant}.csv').open('w') as f:
            w=csv.DictWriter(f,['cycle','read','issue','raw','score','prefetch','sm_out','take','take_hi','offer','write','rob'])
            w.writeheader()
            for c,v in sorted(tr.items()):w.writerow(dict(cycle=c,**v))
