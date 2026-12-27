"""Interrupt after every busy edge and audit how many output words remain committed."""
import sys,subprocess,gzip,json
import numpy as np
from compare import write_or_verify
from regress import B,vectors,sha
def sweep(tool,cycles,verify):
    root=B/tool
    dest=root/'interrupts'
    x,y=vectors(cycles==350)
    sample=[0,147,2,938,1201,1204,1232,7,1,1072,148,1024,1210]
    plan=[(sample[(cut-1)%len(sample)],cut,ph,0) for cut in range(1,cycles) for ph in (0,1)]
    ids=np.array([row[0] for row in plan])
    pairs=np.concatenate((x[ids],y[ids,None]),axis=1).astype('>u2').tobytes()
    txt=''.join('%d %d %d %d\n'%r for r in plan)
    cmd=['/usr/bin/time','-v','-o','simulate.usage','../obj/Vhost','+N='+str(len(plan))]
    if not verify:
        dest.mkdir()
        (dest/'plan.txt').write_text(txt)
        (dest/'vectors.bin').write_bytes(pairs)
        with (dest/'simulate.log').open('x') as log:
            subprocess.run(cmd,cwd=dest,stdout=log,stderr=subprocess.STDOUT,check=True)
    assert txt==(dest/'plan.txt').read_text()
    frame=(dest/'simulate.log').read_text().splitlines()
    assert frame.count('PASS rows=%d complete=%d aborted=%d adjacent=0'%((len(plan),)*3))==1
    checks=[tuple(map(int,l.split()[1:])) for l in frame if l.startswith('CHECKED ')]
    assert checks==[(j,*r) for j,r in enumerate(plan)]
    events=iter([tuple(map(int,l.split()[1:])) for l in frame if l.startswith('RUN ')])
    # Independent oracle for the write prefix length comes from the normal teacher trace.
    complete=[l.split() for l in (root/'trace.log').read_text().splitlines() if l.split()[0]=='0' and l.split()[4]=='1']
    writes=[int(r[3]) for r in complete if r[2]==complete[0][2]]
    assert len(writes)==64 and sorted(set(writes))==writes and writes[-1]==cycles
    for j,(i,c,ph,_) in enumerate(plan):
        committed=[v for v in writes if v<=c]
        p,q=next(events),next(events)
        assert (*p[:2],*p[3:])==(j,i,c,0,min(192,c-1),len(committed),committed[0] if committed else 0,committed[-1] if committed else 0)
        assert (*q[:2],*q[3:])==(j,i,cycles,0,192,64,writes[0],cycles)
    assert next(events,None) is None
    if not verify:
        out=bytes.fromhex((dest/'actual.mem').read_text())
        assert out==y[ids].astype('>u2').tobytes()
        (dest/'actual.u16be').write_bytes(out)
        raw=(dest/'trace.log').read_bytes()
        (dest/'trace.log.gz').write_bytes(gzip.compress(raw,compresslevel=2,mtime=0))
        assert gzip.decompress((dest/'trace.log.gz').read_bytes())==raw
        for name in ('actual.mem','vectors.bin','trace.log'):(dest/name).unlink()
    out=(dest/'actual.u16be').read_bytes()
    assert out==y[ids].astype('>u2').tobytes()
    # Replay every recorded transfer from independent host words and a normal
    # frame's fixed address/enable sequence. A reset keeps exactly the prefix.
    first=(root/'trace.log').read_text().splitlines()[:256]
    assert all(l.split()[2]==complete[0][2] for l in first)
    schedule=[]
    for l in first:
        _,_,_,c,w,a,_=l.split()
        schedule.append((int(c),w,a,[(int(a,16)>>(11*j))&2047 for j in range(7,-1,-1)]))
    streams={}
    for i in sample:
        words=np.concatenate((x[i].ravel(),y[i].ravel()))
        streams[i]=[(c,f'{c} {w} {a} '+''.join('%04x'%words[ix] for ix in addrs)) for c,w,a,addrs in schedule]
    transfers=0
    with gzip.open(dest/'trace.log.gz','rt') as f:
        for line in frame:
            if not line.startswith('RUN '):continue
            _,entry,i,at,limit,*_=line.split()
            for c,payload in streams[int(i)]:
                if c>int(limit):break
                assert next(f).strip()==f'{entry} {i} {at} {payload}'
                transfers+=1
        assert next(f,None) is None
    print(tool,'transfer replay',transfers,flush=True)
    info=dict(first_write=writes[0],cycles=cycles,aborted=len(plan),recovered=len(plan),distinct_ids=sample,
              interrupted_after_commit=2*(cycles-writes[0]),phase_count=2,command=cmd,
              vector_sha256=sha(pairs),actual_sha256=sha(out),trace_sha256=sha((dest/'trace.log.gz').read_bytes()))
    write_or_verify(f'{tool}/interrupts/result.json',json.dumps(info,indent=2)+'\n')
    print(tool,info,flush=True)
if __name__=='__main__':
    for t,c in [('vl',323),('basevl',350)]:
        sweep(t,c,'--verify' in sys.argv)
