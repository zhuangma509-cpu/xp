"""Read-only checks of direct cold outputs, original all-cut logs, deadline bounds and public math metrics."""
from teacher import R,U,CANDIDATES,dataset,sha,sources
from check_physical import table
import gzip,itertools,numpy as np,json,sys
def verify():
    x,yb,yw=dataset()
    import model
    result={}
    for key,(folder,c) in CANDIDATES.items():
        y=yb if key=='exact' else yw
        actual=R/'direct'/f'{key}.u16be'
        assert actual.read_bytes()==y.astype('>u2').tobytes()==(folder/'teacher/actual.u16be').read_bytes()
        meta=json.loads((R/'direct'/f'{key}.json').read_text())
        assert meta['actual']==sha(actual) and meta['rtl']=={p.name:sha(p) for p in sources(key)}
        cold=gzip.decompress((R/'direct'/f'{key}.log.gz').read_bytes()).decode()
        assert cold.count(f'PASS: all 512 output words match golden ({c} compute cycles)')==1233
        command=(R/'direct'/f'{key}.compile').read_text()
        assert all(o not in command for o in ['-P','-D','course_watch'])
        assert (R/'probe'/f'{key}.log').read_text().count('PASS complete=25 interrupted=17')==1
        assert 'prod PE=53 c=111 actual=00000000 expected=fffe0001' in (R/'probe'/f'{key}.fault').read_text()
        d=folder/'sweep'
        expected=np.fromfile(d/'expected.u16be','>u2').reshape(-1,512)
        cuts=[];success=0;maps=set()
        for z in sorted(d.glob('s[0-9][0-9]')):
            plan=[list(map(int,t.split())) for t in (z/'plan.txt').read_text().splitlines()]
            log=(z/'sim.log').read_text()
            frames=[list(map(int,t.split()[1:])) for t in log.splitlines() if t.startswith('FRAME ')]
            ids=[]
            for i,(a,b) in enumerate(zip(plan,frames,strict=True)):
                assert a[0]==b[1] and a[5]==b[10] and i==b[0] and b[11]==0
                maps.add(tuple(a[1:5]))
                if a[5]:
                    cuts.append((a[5],a[6]))
                    assert b[3]==a[5] and frames[i+1][2]==b[2]+b[3]+1+2*a[6] and frames[i+1][10]==0
                else:
                    assert b[3:10]==[c,64,64,64,64,194,c]
                    ids.append(a[0])
            assert (z/'actual.u16be').read_bytes()==expected[ids].astype('>u2').tobytes()
            success+=len(ids)
        assert sorted(cuts)==list(itertools.product(range(1,c),range(2)))
        assert maps==set(itertools.permutations([0,512,1024,1536]))
        result[key]=dict(direct=meta['frames'],probe_complete=25,sweep_complete=success,cuts=len(cuts),maps=len(maps))
    real,target=model.ref.mathematical(x)
    for name,ix in [('public',slice(0,1200)),('stress',slice(1200,1232)),('teacher',slice(0,1))]:
        a,b=np.abs(yw[ix]-target[ix]),np.abs(yb[ix]-target[ix])
        diff=a-b;w=diff.sum(axis=(1,2))
        result[name]=dict(better=int((w<0).sum()),same=int((w==0).sum()),worse=int((w>0).sum()),worse_words=int((diff>0).sum()),
            worst_regression=int(diff.max()),wide=model.ref.metrics(yw[ix],real[ix],target[ix]),base2=model.ref.metrics(yb[ix],real[ix],target[ix]))
    # Absolute edge bound. T = issue of last feature for Q0K1 in the final segment.
    bounds=[]
    for m in range(1,33):
        T=130-m
        J=max(T+2*m+9,T+41)
        bounds.append(dict(m=m,min_T=T,min_J=J,min_C=J+16+127+6))
    assert [r['m'] for r in bounds if r['min_C']<=304]==[16]
    result['lower_bound']=bounds
    deadlines=table(R.parent/'overlap/check/deadlines.csv')
    host={}
    for k,c in [('guard6',323),('guard',307),('fast',304),('B8',350)]:
        p=513-c
        wr=[int(r['replaced']) for r in deadlines if r['key']==k]
        assert len(wr)==64 and wr[-1]==c and all(a<b for a,b in zip(wr,wr[1:]))
        gaps=[]
        for extra in range(0,c):
            for j,edge in enumerate(wr):
                tail=8*j+8-p-extra
                deadline=tail+extra if tail>0 else 0
                assert deadline<edge
                gaps.append(edge-deadline)
        assert min(gaps)==1 and wr[-1]==(512-p)+1
        host[k]=dict(prefix=p,budgets=c,packets_checked=len(gaps),minimum_gap=min(gaps))
    result['host']=host
    print(json.dumps(result,ensure_ascii=False,indent=2))
if __name__=='__main__':verify()
