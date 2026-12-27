"""Audit the guarded fast word, comparisons and stable primitive truth, without modifying the traces."""
import csv,sys,hashlib,re,json
from collections import defaultdict, Counter
from pathlib import Path
P=Path(__file__).resolve().parent
OLD=P.parents[2]/'04_联合优化'
MODE='fast-paired'
HISTORY=OLD/'physical/gate_g6_fast-paired'
MODELS=OLD/'results/guard6/probe'
def digest(f):return hashlib.sha256(f.read_bytes()).hexdigest()
def dump(path,items):
    with path.open('x') as f:json.dump(items,f,indent=2);f.write('\n')
def table(path,cols,items):
    with path.open('x') as fd:
        w=csv.writer(fd,lineterminator='\n')
        w.writerow(cols.split())
        w.writerows(items)
def readpipe(file):
    return {(t,int(c)):vals for t,c,*vals in [l.lower().split() for l in file.open()]}
def edge(c):return 539000+c*14000
def load(root):
    taps=json.loads((root/'nodes.json').read_text())
    q={};ev=defaultdict(list)
    with (root/MODE/'nodes.txt').open() as f:
        for l in f:
            a,t,i,*args=l.lower().split();t=int(t)
            assert len(args)==len(taps[i]['pins'])
            if a=='q':
                c=(t-539000)//14000
                assert edge(c)==t and (i,c) not in q
                q[i,c]=args
            else:
                assert a=='e'
                ev[i].append((t,*args))
    return taps,q,ev
def golden(data):
    ci,cy,di,s=[int(x,2) for x in data[:4]]
    c=ci|cy
    out=co=fb=0
    for i in range(4):
        ss=(s>>i)&1
        fb|=c<<i
        out|=(ss^c)<<i
        c=c if ss else (di>>i)&1
        co|=c<<i
    return [format(i,'04b') for i in (fb,out,co)]
def window(q,ev,i,c):
    return [(edge(c-1),*q[i,c-1])]+[row for row in ev[i] if edge(c-1)<row[0]<edge(c)]
def compressed(events,cols):
    out=[]
    for event in events:
        pins=tuple(event[j] for j in cols)
        if not out or out[-1][1:]!=pins:out.append((event[0],*pins))
    return out
def sdfblocks(file):
    chunks=file.read_text().split('\n(CELL ')
    parse=lambda b:b.split('(INSTANCE ')[1].split(')')[0].replace(chr(92),'')
    return chunks[0],{parse(b):b for b in chunks[1:-1]},chunks[-1]
def analyze(root,out):
    gate=root/MODE;rtl=root/'rtl'
    taps,q,ev=load(root)
    out.mkdir()
    assert json.loads((root/'reproduction.json').read_text())['reproduced']
    ff={};kinds=Counter();bad=[];incomplete=[]
    for (i,c),v in q.items():
        kind=taps[i]['kind'];kinds[kind]+=1
        if kind!='CARRY4':continue
        cell=taps[i]['cell']
        if any(re.search('[xz]',a) for a in v):
            incomplete.append([i,c,cell,*v]);continue
        fb,o,co=golden(v)
        if [fb,o,co]!=v[-3:] or v[:4]!=v[4:8]:
            e=window(q,ev,i,c) if (i,c-1) in q else []
            last=edge(c)-e[-1][0] if e else None
            bad.append([i,c,cell,*v,fb,o,co,last])
    table(out/'carry.csv','id cycle cell CI CYINIT DI S CI_in CYINIT_in DI_in S_in CO_fb O CO ideal_fb ideal_O ideal_CO stable_ps',bad)
    table(out/'unknown.csv','id cycle cell CI CYINIT DI S CI_in CYINIT_in DI_in S_in CO_fb O CO',incomplete)
    rt=readpipe(rtl/'pipeline.txt');gt=readpipe(gate/'pipeline.txt')
    assert set(rt)==set(gt)
    mismatches=[]
    for item,v in gt.items():
        tag,c=item
        if c<192:continue
        for j,(a,b) in enumerate(zip(rt[item],v)):
            if not (re.search('[xz]',a+b) or int(a,16)==int(b,16)):mismatches.append([c,tag,j,a,b])
    table(out/'pipeline_known_diff.csv','cycle tag field_0based rtl fast',mismatches)
    bus0=(root/'expected_bus.txt').read_text().lower().splitlines()
    bus1=(gate/'bus.txt').read_text().lower().splitlines()
    assert len(bus0)==len(bus1)==1150
    badbus=[[i,a,b] for i,(a,b) in enumerate(zip(bus0,bus1)) if a!=b]
    assert len(badbus)==1 and badbus[0][0]==223
    ref=(root/'expected.mem').read_text().lower().split()
    got=(gate/'output.mem').read_text().lower().split()
    assert len(ref)==len(got)==2048
    badwords=[[i,x,y] for i,(x,y) in enumerate(zip(ref,got)) if x!=y]
    assert badwords==[[254,'0164','015f']]
    def sample(file):
        rows=[]
        for no,line in enumerate(file.open()):
            tag,ps,rst,start,busy,done,wr,en,addr,wd,rd=line.lower().split()
            assert tag==('e' if no%2 else 'b') and int(ps)==481000+14000*(no//2)+2000*(no%2)
            assert en in ('00','ff') and not (wr=='1' and en!='ff')
            visible='' if en=='00' else addr+(wd if wr=='1' else rd)
            v=(rst,start,busy,done,wr,en,visible)
            assert not re.search('[xz]',''.join(v))
            if no%2:assert v==rows[-1][2:]
            rows.append((tag,ps,*v))
        return rows
    s=sample(gate/'samples.txt');t=sample(rtl/'samples.txt')
    assert len(s)==2890 and len(t)//2==len(s)//2
    badsamples=[(a,b) for a,b in zip(t,s) if a!=b]
    assert [a[1] for a,b in badsamples]==[str(edge(273)-2000),str(edge(273))]
    result=dict(qualification=False,reference_sha=digest(root/'expected.mem'),readback_sha=digest(gate/'output.mem'),monitor_types=kinds,badcarry=len(bad),unknown=len(incomplete),pipeline_mismatches=len(mismatches),badbus=badbus,badwords=badwords,badboundaries=badsamples)
    dump(out/'audit.json',result)
    print(result)
    print('carry',bad[:3])
    print('first diff',[v for v in mismatches if (v[1]=='q' or v[1].endswith('2')) and 246<=v[0]<=273][:25])
if __name__=='__main__':analyze(P/sys.argv[1],P/sys.argv[2])
