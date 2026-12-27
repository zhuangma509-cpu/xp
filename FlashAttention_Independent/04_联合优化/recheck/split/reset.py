"""Extra all-edge reset plus immediate recovery on changed, directed vectors.
Uses a separate generated bench. The original full regression is unchanged.
"""
import itertools, numpy as np, json, argparse, hashlib, gzip, concurrent.futures as cf, shutil
from run import bench,adapt,R,compute
from oracle import spec,vectors
def directed():
    G=R.parents[1]/'numeric/results'
    eq=np.fromfile(G/'equal/joint/cases.u16be','>u2').reshape(-1,3,16,32).astype('int64')
    witnesses=np.fromfile(G/'witness/qkv.u16be','>u2').reshape(-1,3,16,32).astype('int64')
    x=[*eq,*witnesses]; labels=['tie_suite_'+str(i) for i in range(len(eq))]+['signed_tail_'+str(i) for i in range(len(witnesses))]
    def add(name,z):x.append(z.copy()); labels.append(name)
    z=np.zeros((3,16,32),np.int64)
    add('zero',z)
    z[:]=65535
    add('all_ones',z)
    for d in range(32):
        q,k,v=z
        q[:]=k[:]=0
        q[:,d]=65535
        k[:,d]=np.arange(16)
        k[15,d]=65535
        v[:]=np.arange(512).reshape(16,32)*121
        add(f'P1_last_key_dim_{d}',z)
    for h in [0,1]:
        q[:]=k[:]=65535
        q[:,16*h:16*h+16]=0
        k[0,16-16*h:32-16*h]=65534
        add(f'half_max_{1-h}',z)
    q[:]=k[:]=65535
    q[:,0]=1
    k[0,0]-=1
    add('full_minus_1',z)
    for variant in [0,1]:
        q[:]=k[:]=0
        q[:,15]=q[:,16]=1
        k[:,15]=np.arange(16)*2000
        k[:,16]=30000-k[:,15]
        k[15,16]=variant
        add(f'cross_cancel_{variant}',z)
    seed=0x5D304
    rng=np.random.default_rng(seed)
    for i in range(8):
        q[:]=rng.integers(0,4096,(16,32))
        k[:]=rng.integers(0,32,(16,32))
        v[:]=rng.integers(0,65536,(16,32))
        add(f'random_{seed}_{i}',z)
    return np.stack(x),labels
def run(name,jobs,quick=False):
    d=R/name/'design'
    cfg=json.loads((d.parent/'config.json').read_text())
    assert cfg['sha256']==bench.mark(d)
    dst=d.parent/('directed' if quick else 'sweep')
    dst.mkdir()
    x,labels=directed()
    y=spec.integer(x,cfg['mode'],11 if name!='exact' else 0)
    if name=='exact':np.testing.assert_array_equal(y,bench.ref.integer(x))
    x.astype('>u2').tofile(dst/'inputs.u16be')
    y.astype('>u2').tofile(dst/'expected.u16be')
    (dst/'labels.txt').write_text(''.join(s+'\n' for s in labels))
    vectors(dst/'oracle.mem',x,cfg['mode'])
    w=adapt(dst,cfg['first'],cfg['order'])
    # Use the declared default even on the enhanced instance.
    f=dst/'bench.sv';s=f.read_text().replace('flash_attention_top #(.EXP_MODE(1)) dut','flash_attention_top dut')
    a=s.index('            rst_n=1;\n            @(posedge clk);')
    z=s.index('            aborted=aborted+1;',a)
    s=s[:a]+'''            // Release, replace frame at this same falling-edge window;
            // host preload is instantaneous. Accept on the first rising edge.
            rst_n=1;
'''+s[z:]
    s=s.replace('            rst_n=0;','            rst_n=0; start=1;')
    s=s.replace('            if(phase==1) #2;', '''            if(phase==1) #2;
            // A prior strictly ordered prefix survives the abort.
            for(i=0;i<nw*8;i=i+1) if(ram.mem[o+i]!==expword[i])
                $fatal(1,"abort corrupted write prefix cut=%0d word=%0d",cut,i);''')
    f.write_text(s)
    f=dst/'probe.sv'
    s=f.read_text().replace('../../../oracle_exact.mem','../oracle.mem').replace('../../../oracle.mem','../oracle.mem').replace('1233*256',f'{len(x)}*256')
    f.write_text(s)
    files=[d/s for s in bench.SOURCES]+[bench.B/'tb/simple_sram_8port.v']
    cmd=['iverilog','-g2012','-s','bench','-s','probe','-o','sweep.vvp',*files,dst/'bench.sv',dst/'probe.sv']
    bench.run(dst,cmd,dst/'bench.compile')
    maps=list(itertools.permutations([0,512,1024,1536]))
    sets=[[] for _ in range(jobs)]
    for i in range(len(x)):sets[0].append((i,*maps[i%24],0,0,7))
    cuts=[1,18,35,146,154,155,193,194,w[-1]-1] if quick else range(1,w[-1])
    for cut in cuts:
        for phase in range(2):
            n=cut*2+phase
            sets[n%jobs].append((n%len(x),*maps[n%24],cut,phase,7))
            sets[n%jobs].append(((n+23)%len(x),*maps[(n+7)%24],0,0,7))
    def shard(arg):
        j,plan=arg
        sd=dst/f's{j:02}';sd.mkdir()
        (sd/'plan.txt').write_text(''.join(' '.join(map(str,r))+'\n' for r in plan))
        ids=[r[0] for r in plan]
        ok=[r[0] for r in plan if r[5]==0]
        bench.mem(sd/'qkv.mem',x[ids]);bench.mem(sd/'expected.mem',y[ids])
        log=bench.run(sd,['vvp','-N',dst/'sweep.vvp','+PLAN=plan.txt','+QKV=qkv.mem','+EXPECT=expected.mem',f'+TOTAL={len(plan)}'],sd/'sim.log')
        frames=[list(map(int,r.split()[1:])) for r in log.splitlines() if r.startswith('FRAME ')]
        wins=[r for r in log.splitlines() if r.startswith('WINDOW ')]
        assert len(wins)==len(ok)
        assert log.count(f'END {len(ok)} {len(plan)-len(ok)}\n')==1
        adjacent=immediate=0
        for i,(record,row) in enumerate(zip(frames,plan,strict=True)):
            assert record[:2]==[i,row[0]] and record[-2:]==[row[5],0]
            if i:
                delta=record[2]-frames[i-1][2]
                if plan[i-1][5]:
                    assert delta==plan[i-1][5]+1+2*plan[i-1][6],(delta,plan[i-1])
                    assert not row[5]
                    immediate+=1
                else:
                    assert delta==w[-1]
                    adjacent+=1
        raw=bytes.fromhex((sd/'actual.mem').read_text())
        assert raw==y[ok].astype('>u2').tobytes()
        (sd/'actual.u16be').write_bytes(raw)
        for fn in ['bus.log','actual.mem','qkv.mem','expected.mem']:
            src=sd/fn
            if fn=='bus.log':(sd/'bus.log.gz').write_bytes(gzip.compress(src.read_bytes(),2,mtime=0))
            src.unlink()
        return dict(completed=len(ok),aborted=len(plan)-len(ok),adjacent=adjacent,immediate=immediate)
    with cf.ThreadPoolExecutor(max_workers=jobs) as pool:result=list(pool.map(shard,enumerate(sets)))
    summary={k:sum(r[k] for r in result) for k in result[0]}
    assert summary['immediate']==summary['aborted']==len(cuts)*2
    summary.update(name=name,cut_count=len(cuts),directed=len(x),sha256=bench.mark(d))
    assert summary['sha256']==cfg['sha256']
    (dst/'pass.json').write_text(json.dumps(summary,indent=2)+'\n')
    (dst/'sweep.vvp').unlink()
    print('PASS',name,dst.name,summary,flush=True)
if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('name')
    ap.add_argument('-j',type=int,default=3)
    ap.add_argument('--quick',action='store_true')
    args=ap.parse_args()
    run(args.name,args.j,args.quick)
