"""Independently regenerate full enhanced bus records for all completed runs."""
import numpy as np,hashlib,gzip,json,csv,sys,itertools,functools
from audit import T,P,save,mark,sha
from bench import data
@functools.lru_cache(None)
def targets(mode):
    x,y=data(mode)
    # Value lookup by logical channel and index, packed lane 7 down to lane 0.
    rows=transaction_indices()
    data4=np.concatenate((x,y[:,None]),axis=1).reshape(len(x),2048)
    values=np.ascontiguousarray(data4[:,rows[:,::-1]],dtype='>u2')
    return y,values
def transaction_indices():
    m=np.arange(2048,dtype=int).reshape(4,16,32)
    a=[m[0,:8].T,m[1,:8].T,m[1,8:].T,m[0,8:].T,m[2,:8].reshape(-1,8),
       m[2,8:].reshape(8,4,8).transpose(1,0,2).reshape(-1,8),m[3].reshape(-1,8)]
    out=np.concatenate(a)
    assert sorted(out.ravel().tolist())==list(range(2048))
    return out
@functools.lru_cache(None)
def addresses(bases):
    idx=transaction_indices()
    v=np.array(bases)[idx//512]+idx%512
    return [('%022x'%sum(int(a)<<(11*i) for i,a in enumerate(row))).encode() for row in v]
def check(f):
    info=json.loads(f.read_text())
    key=f.parent.parent.name;folder=f.parent
    assert info['sha256']==mark(folder.parent/'design')
    y,words=targets(info['mode'])
    assert info['name']==key
    writes=info['writes']
    arr={z:info['first']+2*n for n,z in enumerate(info['order'])}
    assert writes==[max(194+i,max(arr[z]+i-z for z in range(i+1))) for i in range(64)]
    times=[*range(2,194),*writes]; assert times==sorted(set(times))
    pref=[('%d 0 %d '%(t,int(j>=192))).encode() for j,t in enumerate(times)]
    total=finished=aborted=adjacent=0; mp=set();actual=bytearray(); bus=hashlib.sha256()
    input_ids=[]
    for j,meta in enumerate(info['shards']):
        sd=folder/f's{j:02}'; plans=[list(map(int,s.split())) for s in (sd/'plan.txt').read_text().splitlines()]
        result=(sd/'actual.u16be').read_bytes(); ids=[r[0] for r in plans if not r[5]]
        input_ids+=ids
        assert result==y[ids].astype('>u2').tobytes() and meta['actual']==hashlib.sha256(result).hexdigest()
        actual+=result
        log=(sd/'sim.log').read_text()
        assert not any(s in log.lower() for s in ['fatal:','error:','fail:'])
        frames=[list(map(int,l.split()[1:])) for l in log.splitlines() if l.startswith('FRAME ')]
        lines=gzip.decompress((sd/'bus.log.gz').read_bytes());bus.update(lines);it=iter(lines.splitlines())
        for i,(r,state) in enumerate(zip(plans,frames,strict=True)):
            idx,*base,cut,phase,flags=r
            assert 0<=idx<len(y) and sorted(base)==[0,512,1024,1536] and state[:2]==[i,idx] and state[-2:]==[cut,0]
            ipref=str(i).encode()+b' '
            mm=tuple(base);mp.add(mm);addrs=addresses(mm)
            if cut:
                aborted+=1;assert 1<=cut<writes[-1]
            else:
                finished+=1;assert state[3:10]==[writes[-1],64,64,64,64,writes[0],writes[-1]]
            if i and flags==plans[i-1][-1]==7:
                adjacent+=1;assert state[2]-frames[i-1][2]==writes[-1]
            hexdata=words[idx].tobytes().hex().encode()
            for k,t in enumerate(times):
                if cut and t>cut:break
                want=ipref+pref[k]+addrs[k]+b' '+hexdata[32*k:32*(k+1)]
                got=next(it)
                assert want==got,(key,j,i,k,want,got)
                total+=1
        assert next(it,None) is None
    assert (finished,aborted,adjacent)==tuple(info[v] for v in ('complete','cut','adjacent'))
    assert input_ids[:1233]==list(range(1233)) and len(mp)==24
    raw=bytes(actual[:1233*1024]); cold=folder.parent/'teacher/pass.json'; n=0
    if cold.exists():
        cp=json.loads(cold.read_text());assert cp['cold']==1233 and cp['sha256']==info['sha256']
        n=cp['cold']; assert (cold.parent/'actual.u16be').read_bytes()==raw
        orig=gzip.decompress((cold.parent/'cold.log.gz').read_bytes())
        assert orig.count(b'PASS: all 512 output words match golden')==1233 and orig.count(b'order=strict')==1233
    return dict(name=key,mode=info['mode'],cycles=writes[-1],first=writes[0],last=writes[-1],finished=finished,aborted=aborted,
                adjacent=adjacent,base_permutations=len(mp),fullcold=n,beats=total,bus_sha=bus.hexdigest(),public_sha=hashlib.sha256(raw[:1200*1024]).hexdigest(),
                stress_sha=hashlib.sha256(raw[1200*1024:-1024]).hexdigest(),unequal_sha=hashlib.sha256(raw[-1024:]).hexdigest(),
                words=len(actual)//2)
if __name__=='__main__':
    rows=[]
    for f in sorted(T.glob('*/full/pass.json')):
        if sys.argv[1:] and f.parent.parent.name not in sys.argv[1:]:continue
        z=check(f);print('PASS',z['name'],z['beats'],z['finished'],z['fullcold'],flush=True)
        rows.append(z)
    if not sys.argv[1:]:save('traffic.csv',rows)
