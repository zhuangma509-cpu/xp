"""Independent per-row, bus and output checks for same-schedule, same-arithmetic experiments."""
from pathlib import Path
import argparse, concurrent.futures, gzip, hashlib, os, re, shlex, subprocess, sys, shutil
from build import BASE,HERE
sys.path.insert(0,str(BASE))
import numpy as np
import generate, integer
from check_bus import check_trace,BASE as MAPPING
ORACLE=HERE.parents[1]/'02_数值计算/numeric/results'
UNEQUAL=HERE.parents[1]/'02_数值计算/audit/unequal/base2'
def sha(data): return hashlib.sha256(data).hexdigest()

def prepare(out,quick):
    frames,meta=generate.inputs()
    extra=(ORACLE/'stress.qkv.u16be').read_bytes()
    assert len(extra)==32*3072
    frames.extend(extra[i:i+3072] for i in range(0,len(extra),3072))
    frames.append(b''.join(generate.read_mem(UNEQUAL/f'{x}.mem') for x in 'qkv'))
    ids=[0,2,938,1232] if quick else list(range(len(frames)))
    plan=[(i,*MAPPING,0,0,0) for i in ids]
    if not quick:
        plan+=[tuple(map(int,line.split())) for line in (BASE/'data/stress.txt').read_text().splitlines()]
    # Interrupt precisely on pending delayed writes at both query groups.
    for c in [127,134,191,198]:
        for phase in range(2 if not quick else 1):
            plan+=[(583,*MAPPING,c,phase,0),(560,*MAPPING,0,0,0)]
    (out/'plan.txt').write_text(''.join(' '.join(map(str,ent))+'\n' for ent in plan))
    inputs=b''.join(frames[row[0]] for row in plan)
    m=integer.evaluate(np.frombuffer(inputs,'>u2').reshape(-1,3,16,32),'base2')
    expected=m['out'].astype('>u2').tobytes()
    if not quick:
        for i,x in enumerate(meta):
            assert sha(expected[1024*i:1024*(i+1)])==x['base2']
        assert expected[1200*1024:1232*1024]==(ORACLE/'base2.stress.u16be').read_bytes()
        assert expected[1232*1024:1233*1024]==generate.read_mem(UNEQUAL/'expected.mem')
    (out/'d.mem').write_text(''.join(f'{d:06x}\n' for d in m['D'].ravel()))
    (out/'qkv.mem').write_bytes(generate.mem(inputs))
    (out/'o.mem').write_bytes(generate.mem(expected))
    (out/'vectors.sha256').write_text(''.join(sha((out/f).read_bytes())+'  '+f+'\n'
                          for f in ['qkv.mem','o.mem','d.mem','plan.txt']))
    return plan,inputs,expected

def pack(file):
    with file.open('rb') as src, gzip.GzipFile(str(file)+'.gz',mode='wb',mtime=0,compresslevel=3) as dst:
        shutil.copyfileobj(src,dst)
    file.unlink()

def test(out,data,name):
    plan,x,y=data
    design=BASE if name=='baseline' else HERE/'designs'/name
    trial=out/name
    trial.mkdir()
    def do(step,args):
        args=list(map(str,args))
        with (trial/'commands.txt').open('a') as c: print(shlex.join(args),file=c)
        with (trial/(step+'.log')).open('w') as log:
            p=subprocess.run(args,cwd=trial,stdout=log,stderr=subprocess.STDOUT,timeout=1800)
        text=(trial/(step+'.log')).read_text(errors='replace')
        if p.returncode or re.search(r'(?im)\b(fatal|error|fail):',text): raise RuntimeError(f'{trial}: {text[-600:]}')
        return text
    sources=[design/n for n in (design/'synth.f').read_text().splitlines()]
    sources+=[BASE/'tb'/f for f in ['simple_sram_8port.v','bench.sv','probe.sv']]+[HERE/'probe.sv']
    (trial/'sources.sha256').write_text(''.join(sha(f.read_bytes())+'  '+os.path.relpath(f,trial)+'\n' for f in sources))
    pipe='reg d_pending;' in (design/'rtl/direct4.sv').read_text()
    do('compile',['iverilog','-g2012',*(['-DD_PIPE'] if pipe else []),'-s','bench','-s','probe','-s','d_watch','-o','sim',*sources])
    text=do('sim',['vvp','-N','sim','+PLAN=../plan.txt','+QKV=../qkv.mem','+EXPECT=../o.mem','+DREF=../d.mem',f'+TOTAL={len(plan)}'])
    complete=sum(not r[5] for r in plan)
    assert text.count(f'END {complete} {len(plan)-complete}\n')==1 and 'RESET_ACCESS' not in text
    internals=[list(map(int,l.split()[1:])) for l in text.splitlines() if l.startswith('INTERNAL ')]
    assert len(internals)==complete and all(l[1:4]==[64,16,128] for l in internals)
    gaps={l[-1] for l in internals}
    assert gaps=={61 if pipe else 62},gaps
    ticks=[int(l.split()[3]) for l in text.splitlines() if l.startswith('FRAME ')]
    assert len(ticks)==len(plan)
    beats=0
    with (trial/'bus.log').open() as bus, (trial/'actual.mem').open('rb') as rec:
        for seq,(i,q,k,v,o,cut,phase,flags) in enumerate(plan):
            trace=[]
            # Include all partial traces before an interrupt, even with zero accesses.
            for _ in range(256 if not cut else expected_beats(cut)):
                f=bus.readline().split()
                assert int(f[0])==seq and f[2]=='0'
                trace.append((int(f[1]),int(f[3]),int(f[4],16),int(f[5],16)))
            beats+=len(trace)
            xx,yy=x[3072*seq:3072*(seq+1)],y[1024*seq:1024*(seq+1)]
            check_trace(trace,xx,yy,(q,k,v,o),cut)
            if not cut: assert bytes.fromhex(rec.read(2560).decode())==yy
            if flags&4 and seq and plan[seq-1][-1]&4: assert ticks[seq]-ticks[seq-1]==350
        assert bus.readline()=='' and rec.read(1)==b''
    digest=sha((trial/'bus.log').read_bytes())
    (trial/'summary.txt').write_text(f'PASS {name} complete={complete} aborted={len(plan)-complete} words={complete*512} D_rows={16*complete} D_uses={128*complete} D_gap={min(gaps)} beats={beats} busSHA={digest}\n')
    print((trial/'summary.txt').read_text().strip(),flush=True)
    for f in ['bus.log','actual.mem','sim.log']: pack(trial/f)
    (trial/'sim').unlink()
    return digest

def expected_beats(cut):
    last=0
    n=min(192,max(cut-1,0))
    for z in range(64):
        last=max(last+1,210+2*(32*(z//32)+8*(z%4)+(z%32)//4))
        n+=int(last<=cut)
    return n

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('out',type=Path)
    p.add_argument('--quick',action='store_true')
    p.add_argument('--jobs',type=int,choices=[1,2,3,4],default=2)
    p.add_argument('--variants',nargs='+',default=['baseline','v','d','vd','vdi','ce','vdic'])
    args=p.parse_args()
    out=args.out.resolve()
    out.mkdir(parents=True)
    data=prepare(out,args.quick)
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.jobs) as pool:
        digests=list(pool.map(lambda name:test(out,data,name),args.variants))
    assert len(set(digests))==1
    print('PASS exact bus comparison',digests[0],flush=True)
