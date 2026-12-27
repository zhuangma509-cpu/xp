"""Regenerate bus beats directly from logical matrices and compare every byte.
Check raw teacher images against the archived non-split cores, and recompute
accuracy against both high-precision decisions and unrounded real outputs.
"""
from run import R,bench,compute
from reset import directed,spec
import numpy as np,csv,hashlib,gzip,json,itertools,functools
def sha(b):return hashlib.sha256(b).hexdigest()
def j(p):return json.loads(p.read_text())
def save(name,rows):
    with (R/name).open('w') as f:
        w=csv.DictWriter(f,list(rows[0]))
        w.writeheader();w.writerows(rows)
def indices():
    q,k,v,o=np.arange(2048).reshape(4,16,32)
    vbeats=[v[:,8*s:8*s+8] for s in range(4)]
    qk=[m[:,16*d:16*d+16].T for d in range(2) for m in (q[:8],k[:8],k[8:],q[8:])]
    idx=np.concatenate([*qk,*vbeats,o.reshape(64,8)])
    assert sorted(idx.ravel().tolist())==list(range(2048))
    return idx
idx=indices()
@functools.lru_cache(None)
def addrs(bases):
    assert sorted(bases)==[0,512,1024,1536]
    values=np.array(bases)[idx//512]+idx%512
    return [('%022x'%sum(int(v)<<(11*i) for i,v in enumerate(row))).encode() for row in values]
@functools.lru_cache(None)
def matrices(mode,sweep):
    if not sweep:x,y=bench.data(mode)
    else:
        x,_=directed()
        y=spec.integer(x,mode,11 if mode=='wide_eq' else 0)
    data=np.concatenate([x,y[:,None]],axis=1).reshape(len(x),-1)
    vals=np.ascontiguousarray(data[:,idx[:,::-1]],dtype='>u2')
    return x,y,vals
def bus(name,kind,m,cfg):
    dst=R/name/kind; summary=j(dst/'pass.json')
    assert summary['sha256']==cfg['sha256']
    x,y,data=matrices(cfg['mode'],kind=='sweep')
    w=m['writes']
    times=list(range(2,194))+w
    states=[f'{c} 0 {int(n>=192)} '.encode() for n,c in enumerate(times)]
    count=completed=aborted=restart=adjacent=0
    maps=set();effective=[];cuts=set()
    digest=hashlib.sha256()
    for sd in sorted(dst.glob('s[0-9][0-9]')):
        assert sd.is_dir()
        raw=gzip.decompress((sd/'bus.log.gz').read_bytes())
        digest.update(raw);it=iter(raw.splitlines())
        plan=[list(map(int,l.split())) for l in (sd/'plan.txt').read_text().splitlines()]
        log=(sd/'sim.log').read_text()
        assert not any(z in log.lower() for z in ['fail:','fatal:','error:','reset_access'])
        frames=[list(map(int,l.split()[1:])) for l in log.splitlines() if l.startswith('FRAME ')]
        wins=[l for l in log.splitlines() if l.startswith('WINDOW ')]
        buf=[l.split() for l in log.splitlines() if l.startswith('BUFFER ')]
        ok=[r[0] for r in plan if not r[5]]
        assert len(wins)==len(ok)==len(buf)
        assert all(l.endswith(' 128 128 64 128 32 32 4 128 32 64 3') for l in wins)
        assert all(list(map(int,l[2:]))==[64,m['bypass'],64-m['bypass'],21 if name=='guard' else 22,21] for l in buf)
        assert log.splitlines().count(f'END {len(ok)} {len(plan)-len(ok)}')==1
        assert (sd/'actual.u16be').read_bytes()==y[ok].astype('>u2').tobytes()
        effective+=ok
        for i,(p,fr) in enumerate(zip(plan,frames,strict=True)):
            fid,q,k,v,o,cut,phase,flags=p
            bases=(q,k,v,o)
            maps.add(bases);addresses=addrs(bases)
            assert fr[:2]==[i,fid] and fr[-2:]==[cut,0]
            if i and (flags&4) and (plan[i-1][-1]&4):
                delta=fr[2]-frames[i-1][2]
                if plan[i-1][5]:
                    assert delta==plan[i-1][5]+1+plan[i-1][6]*2 and cut==0
                    restart+=1
                else:
                    adjacent+=1
                    assert delta==w[-1]
            if cut:
                assert 1<=cut<w[-1]
                cuts.add((cut,phase));aborted+=1
            else:
                assert fr[3:10]==[w[-1],64,64,64,64,w[0],w[-1]]
                completed+=1
            packed=data[fid].tobytes().hex().encode()
            prefix=str(i).encode()+b' '
            for n,t in enumerate(times):
                if cut and t>cut:break
                want=prefix+states[n]+addresses[n]+b' '+packed[32*n:32*(n+1)]
                assert want==next(it),(name,kind,sd,i,t)
                count+=1
        assert next(it,None) is None
    assert len(maps)==24 and effective[:len(x)]==list(range(len(x)))
    if kind=='sweep':
        assert cuts==set(itertools.product(range(1,w[-1]),range(2)))
        assert restart==aborted==summary['immediate'] and summary['completed']==completed
    else:
        assert completed==summary['complete'] and aborted==summary['cut']
        assert w==summary['writes']
    return dict(name=name,test=kind,cycles=w[-1],first=w[0],completed=completed,aborted=aborted,adjacent=adjacent,
        first_edge_restart=restart,base_maps=len(maps),beats=count,words=completed*512,sha256=digest.hexdigest())
def compare(name,old):
    d=R/name;cfg=j(d/'config.json')
    assert bench.mark(d/'design')==cfg['sha256']
    o,_=compute(backend=10 if name=='guard' else 7)
    assert (cfg['cycles'],cfg['order'],cfg['first'])==(o['cycles'],o['order'],o['first_offer'])
    cold=d/'teacher'; stats=j(cold/'pass.json')
    prev=R.parents[1]/'results'/old
    assert stats['sha256']==cfg['sha256'] and stats['writes']==o['writes']
    assert stats['cold']==1233 and j(prev/'teacher/pass.json')['sha256']==bench.mark(prev/'design')
    x,y,_=matrices(cfg['mode'],False)
    raw=(cold/'actual.u16be').read_bytes()
    assert raw==y.astype('>u2').tobytes()==(prev/'teacher/actual.u16be').read_bytes()
    assert sha(raw)==stats['actual']
    if name=='exact':
        assert '-DFA_EXP_MODE' not in (cold/'teacher.compile').read_text()
        assert bytes.fromhex((bench.ref.ARCHIVE/'base2.mem').read_text())==raw[:1200*1024]
    log=gzip.decompress((cold/'cold.log.gz').read_bytes()).decode()
    assert log.count(f"PASS: all 512 output words match golden ({o['cycles']} compute cycles)")==1233
    assert log.count(f"COURSE cycles={o['cycles']} first=194 last={o['cycles']} read_beats=192 write_beats=64 read_words=1536 write_words=512 order=strict")==1233
    assert not any(z in log.lower() for z in ['fail:','error:','fatal:'])
    for i,f in enumerate(x):assert log.count(f'FRAME {i} INPUT {sha(f.astype(">u2").tobytes())}\n')==1
    return dict(name=name,old=old,cycles=o['cycles'],first_write=194,first_offer=o['first_offer'],old_cycles=j(prev/'teacher/pass.json')['last'],
        cold=1233,words=len(raw)//2,changed_vs_old=0,public_sha256=sha(raw[:1200*1024]),sha256=sha(raw)),[bus(name,k,o,cfg) for k in ['full','sweep']]
if __name__=='__main__':
    coverage=[];matches=[];metrics=[]
    for name,old in [('fast','rapid'),('guard','guard6'),('exact','exact320')]:
        result,runs=compare(name,old)
        print('PASS',name,result['cycles'],result['sha256'],runs,flush=True)
        coverage.extend(runs);matches.append(result)
    x,meta=bench.ref.public()
    groups={'public':np.arange(1200),'unique':sorted(np.unique([m['sha'] for m in meta],return_index=True)[1]),'teacher':[0]}
    for i,row in enumerate(meta):groups.setdefault('suite_'+row['suite'],[]).append(i)
    actual={n:np.fromfile(R/n/'teacher/actual.u16be','>u2').reshape(-1,16,32) for n in ['fast','guard','exact']}
    real,target=bench.ref.mathematical(matrices('wide_eq',False)[0])
    groups.update(stress=np.arange(1200,1232),unequal=[1232])
    for name,out in actual.items():
        for group,ids in groups.items():
            metrics.append(dict(name=name,group=group,**bench.ref.metrics(out[ids],real[ids],target[ids],ids)))
    save('comparison.csv',matches);save('coverage.csv',coverage);save('accuracy.csv',metrics)
