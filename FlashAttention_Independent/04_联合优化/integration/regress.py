"""Standalone wrapper regression. Verify outputs using independent wide_eq integer spec."""
from pathlib import Path
import argparse,hashlib,json,subprocess,sys,datetime,re
import numpy as np
B=Path(__file__).resolve().parent
sys.path.insert(0,str(B.parent/'numeric'))
import model
def sha(data):
    return hashlib.sha256(data).hexdigest()
def vectors(base=False):
    x,meta=model.ref.public()
    assert meta[0]['name']=='sample' and meta[147]['name']=='edge_tie_even'
    f=B.parents[1]/'02_数值计算/audit/unequal/base2'
    unequal=np.stack([np.frombuffer(bytes.fromhex((f/(s+'.mem')).read_text()),'>u2').reshape(16,32) for s in 'qkv'])
    x=np.concatenate([x,model.stress(),unequal[None]])
    return x,model.ref.integer(x) if base else model.integer(x,'wide_eq',11)
def plan(tool):
    directed=[0,1,2,3,5,6,7,146,147,148,149,150,568,938,1072,1078,*range(1200,1233)]
    ids=range(1233) if tool!='iv' else directed
    repeat=[0,147,1078,1201,1232]
    rows=[(i,0,0,int(i in repeat)) for i in ids]
    cuts=[1,2,32,33,65,97,129,160,161,192,193,196,197,198,256,300,321,322]
    if tool=='basevl':cuts=[{196:209,197:210,198:211,321:348,322:349}.get(c,c) for c in cuts]
    for j,c in enumerate(cuts):
        for ph in (0,1):
            rows.append((directed[(j*2+ph+7)%len(directed)],c,ph,0))
    return rows
def execute(tool,verify):
    dest=B/tool
    base=tool=='basevl'
    bench=dest/'host.sv' if base else B/'host.sv'
    if base:assert bench.read_text()==(B/'host.sv').read_text().replace('323','350').replace('197','210')
    cyc,w0=(350,210) if base else (323,197)
    x,y=vectors(base)
    rows=plan(tool)
    trace=''.join('%d %d %d %d\n'%r for r in rows)
    ids=np.array([r[0] for r in rows])
    raw=np.concatenate((x[ids],y[ids,None]),axis=1).astype('>u2').tobytes()
    exe=['vvp','-N','host.vvp'] if tool=='iv' else ['./obj/Vhost']
    cmd=['/usr/bin/time','-v','-o','simulate.usage',*exe,'+N='+str(len(ids))]
    d=dest if base else B/'impl'
    subprocess.run(['sha256sum','--quiet','-c','frozen.sha256' if base else 'inputs.sha256'],cwd=d,check=True)
    subprocess.run(['sha256sum','--quiet','-c',dest/'sources.sha256'],cwd=d,check=True)
    if not verify:
        (dest/'plan.txt').write_text(trace)
        (dest/'vectors.bin').write_bytes(raw)
        with (dest/'simulate.log').open('x') as log:
            print('START',tool,len(rows),datetime.datetime.now().isoformat(),flush=True)
            subprocess.run(cmd,cwd=dest,stdout=log,stderr=subprocess.STDOUT,check=True)
        print('END',tool,datetime.datetime.now().isoformat(),flush=True)
    assert trace==(dest/'plan.txt').read_text()
    report=(dest/'simulate.log').read_text()
    assert not re.search('fatal|error|fail',report,re.I), report[-1000:]
    ok=[tuple(map(int,r.split()[1:])) for r in report.splitlines() if r.startswith('CHECKED ')]
    assert ok==[(j,*r) for j,r in enumerate(rows)]
    it=iter([tuple(map(int,r.split()[1:])) for r in report.splitlines() if r.startswith('RUN ')])
    for j,(i,c,ph,again) in enumerate(rows):
        if c:
            a,b,t,l,d,nr,nw,first,last=next(it)
            assert (a,b,l,d,nr)==(j,i,c,0,min(c-1,192))
            assert (nw,first,last)==(0,0,0) if c<w0 else (nw>=1 and first==w0 and last<=c)
        for rep in range(again+1):
            a,b,t,l,d,nr,nw,first,last=next(it)
            assert (a,b,l,d,nr,nw,first,last)==(j,i,cyc,rep,192,64,w0,cyc)
            if rep:assert t-prev==cyc
            prev=t
    assert next(it,None) is None
    adj=sum(t[3] for t in rows);abort=sum(t[1]>0 for t in rows)
    assert report.splitlines().count(f'PASS rows={len(rows)} complete={len(rows)+adj} aborted={abort} adjacent={adj}')==1
    actual=(dest/'actual.u16be').read_bytes() if verify else bytes.fromhex((dest/'actual.mem').read_text())
    assert actual==y[ids].astype('>u2').tobytes()
    result=dict(command=cmd,compiler=(dest/'version.log').read_text().splitlines()[0],
                total=len(ids),public=len(set(ids[ids<1200])),stress=len(set(ids[(ids>=1200)&(ids<1232)])),
                unequal=int(1232 in ids),repeated_starts=adj,aborts=abort,completed=len(ids)+adj,
                output_words=len(actual)//2,input_expected_sha256=sha(raw),actual_sha256=sha(actual),
                reference_sha256=sha(Path(model.ref.__file__ if base else model.__file__).read_bytes()),bench_sha256=sha(bench.read_bytes()))
    if not verify:
        (dest/'actual.u16be').write_bytes(actual)
        (dest/'result.json').write_text(json.dumps(result,indent=2))
        for name in ('actual.mem','vectors.bin'):(dest/name).unlink()
    assert result==json.loads((dest/'result.json').read_text())
    print('PASS',tool,result,flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('tool',choices=['iv','vl','basevl'])
    p.add_argument('--verify',action='store_true')
    a=p.parse_args();execute(a.tool,a.verify)
