"""Open variant of the project RTL bus checker. No course files or hidden test dispatch."""
from source import CORES, sha
from pathlib import Path
import itertools, re, shlex, subprocess as sp
from functools import lru_cache

HERE = Path(__file__).resolve().parent
S = HERE / "async_mem.sv"
IV = "iverilog"
V = "vvp"
C = {n:r["cycles"] for n,r in CORES.items()}

def check(ok,what):
    if not ok:
        raise ValueError(what)

BAD=re.compile(r'FAIL|FATAL|ERROR|WARN|\$stop|TIMEOUT|ASSERT|MISMATCH',re.I)
def compile_vvp(d,tag,cmd):
    cmd=[str(s) for s in [IV,'-g2012','-o',tag+'.vvp',*cmd]]
    log=d/(tag+'.compile')
    log.write_text(shlex.join(cmd)+'\n')
    r=sp.run(cmd,cwd=d,capture_output=True,timeout=60)
    with log.open('ab') as f:
        f.write(r.stdout+r.stderr+f'compile exit={r.returncode}\n{V} -N {tag}.vvp\n'.encode())
    check(r.returncode==0 and not (r.stdout+r.stderr).strip(),str(log))

MAPS=list(itertools.permutations(range(0,2048,512)))
SPLIT={'fast304','exact304','guard307','guard309'}
DUAL=SPLIT|{'guard6','rapid'}

def writes(name):
    # One 8-word group arrives every second cycle, in the physical producer's order.
    # A pending head may retire immediately after reads, one per clock in strict order.
    first=C[name]-(126 if name in DUAL else 140)
    arrivals={}
    for g,s,r in itertools.product(range(2),range(4),range(8)):
        z=32*g+4*r+s
        if g and name in DUAL:z=32+16*(s//2)+2*(s%2)+4*(r//2)+r%2
        arrivals[z]=first+2*len(arrivals)
    w=[]
    for z in range(64):
        w.append(max(arrivals[z],w[-1]+1 if w else 194))
    check(len(arrivals)==64 and w[-1]==C[name],(name,w))
    return w

def prepare_bus(d,name,row,data,entries,inject=False):
    n=len(data['qkv'])//3072
    (d/'qkv.u16be').write_bytes(data['qkv'])
    (d/'expected.u16be').write_bytes(data[row['model']])
    (d/'plan.txt').write_text(''.join(' '.join(map(str,z))+'\n' for z in entries))
    (d/'writes.txt').write_text(''.join(f'{w}\n' for w in writes(name)))
    opts=(['-DEXPLICIT_ONE'] if row['binding']=='explicit' else [])+(['-DINJECT'] if inject else [])
    compile_vvp(d,'bus',['-s','protocol',f'-Pprotocol.C={C[name]}',f'-Pprotocol.N={n}',
                         f'-Pprotocol.RUNS={len(entries)}',f'-Pprotocol.SPLIT={int(name in SPLIT)}',
                         *opts,*row["sources"],S,HERE/'protocol.sv'])

@lru_cache(None)
def trace_order(name,bases):
    # Alternate enumeration via logical row and column. Each index is in Q|K|V|O.
    a=[]
    for d in ([0,16] if name in SPLIT else [0]):
        for block in (0,2,3,1):
            for col in range(d,d+(16 if name in SPLIT else 32)):
                a.append([256*block+32*r+col for r in range(8)])
    if name in SPLIT:
        v=[(g,r,s) for s in range(4) for g in range(2) for r in range(8)]
    else:
        v=[(0,r,s) for r in range(8) for s in range(4)]+[(1,r,s) for s in range(4) for r in range(8)]
    for g,r,s in v:
        a.append([1024+256*g+32*r+8*s+j for j in range(8)])
    a+=[list(range(1536+8*j,1544+8*j)) for j in range(64)]
    check(sorted(itertools.chain.from_iterable(a))==list(range(2048)),'coverage')
    cycles=list(range(2,194))+writes(name)
    out=[]
    for t,index in zip(cycles,a,strict=True):
        addr=sum((bases[i//512]+(i%512))<<(11*j) for j,i in enumerate(index))
        out.append((t,f'{t} {int(t>193)} {addr:022x} '.encode(),tuple(2*x for x in reversed(index))))
    return out

def assess(d,name,row,data,entries,rc,kind):
    n=len(data['qkv'])//3072
    w=writes(name)
    stops=sum(int(z[-2]>0) for z in entries)
    log=(d/'bus.log').read_text()
    mark=f'PASS complete={len(entries)-stops} interrupted={stops}'
    check(not rc and log.count('PASS')==1 and log.splitlines().count(mark)==1 and not BAD.search(log),
          (d,rc,log[-640:]))
    records=[tuple(map(int,s.split()[1:])) for s in log.splitlines() if s.startswith('FRAME ')]
    check(len(records)==len(entries),'record count')
    tick=5; nr_total=nw_total=adj=prefix=0
    complete={}; memory=bytearray()
    abort=False
    with (d/'beats.log').open('rb') as bf,(d/'snapshot.hex').open('rb') as rf:
        for rec,z in zip(records,entries,strict=True):
            seq,i,q,k,v,o,cut,phase=z
            stop=cut or C[name]
            reads=min(192,stop-1)
            wr=sum(t<=stop for t in w)
            pulses=sum(t<=stop for t in (2,65,w[0],C[name]))
            check(rec==(seq,i,tick,q,k,v,o,stop,cut,phase,reads,wr,pulses),('identity/schedule',rec,z,tick))
            if seq and not abort:adj+=1
            abort=bool(cut)
            tick+=stop+((3 if phase else 1) if cut else 0)
            nr_total+=reads
            nw_total+=wr
            prefix+=wr if cut else 0
            y=data[row['model']][1024*i:1024*(i+1)]
            x=data['qkv'][3072*i:3072*(i+1)]
            raw=rf.readline()
            check(re.fullmatch(b'[0-9a-f]{2048}\n',raw),('snapshot',seq,i))
            got=bytes.fromhex(raw.decode())
            size=16*wr
            check(got==y[:size]+bytes(b^255 for b in y[size:]),('memory',seq,i))
            memory+=got
            if not cut and seq<n:
                check(i==seq and i not in complete,('id',seq,i))
                complete[i]=got
            source=x+y
            ident=f'{seq} {i} '.encode()
            for t,p,ix in trace_order(name,(q,k,v,o))[:reads+wr]:
                actual=bf.readline()
                expected=ident+p+b''.join(source[j:j+2] for j in ix).hex().encode()+b'\n'
                check(actual==expected,('beat',seq,i,t,actual,expected))
        check(not bf.read(1) and not rf.read(1),'extra evidence')
    check(set(complete)==set(range(n)) and not abort,'full coverage')
    raw=b''.join(complete[i] for i in sorted(complete))
    (d/'bus.u16be').write_bytes(raw)
    (d/'snapshots.u16be').write_bytes(memory)
    return dict(frames=len(complete),words=len(raw)//2,complete=len(entries)-stops,interrupts=stops,first_restart=stops,
                adjacent=adj,read_beats=nr_total,write_beats=nw_total,prefix_words=8*prefix,
                permutations=len(set(z[2:6] for z in entries)),first_write=w[0],cycles=C[name],
                sha256=sha(raw),snapshots_sha256=sha(memory),rtl_sha256=row['rtl_sha256'],binding=row['binding'])

