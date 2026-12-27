"""Counterexample and a simulation-only patch. Test internal arbitration only."""
from pathlib import Path
from hashlib import sha256
import numpy as np
from arithmetic import B,D2,HERE,load_x,ref,pack
from checks import command,roots
from generate import mem

def cases(quick):
    yield 'nominal',0,0,[]
    yield 'nominal',1206,0,[]
    for t in ([2,33,65,66,67,89,90,96,97,98,128,129,130,193] if quick else range(2,194)):
        yield 'single',0,0,[t]
    for t in [3,36,65,66,90,97,128,129,130,160,192,210,232,285,336]:
        for width in ([9] if quick else [2,9,40]):
            yield 'burst',0,0,list(range(t,t+width))
    rng = np.random.default_rng(20261226)
    for j in range(4 if quick else 32):
        # Pre-generate one mask per frame. 32 denied/allowed-run patterns across the pipeline.
        held = np.flatnonzero(rng.random(520) < [0.1,0.25,0.4,0.55][j%4])+2
        yield 'random',[0,7,938,1203,1207,2,560,1198][j%8],0,list(map(int,held))
    for t in [81,114,149,217,350]:
        yield 'reset',1204,t,list(range(90,98))
        yield 'restart',1201,0,[]
    yield 'reset',0,350,[]
    yield 'restart',2,0,[]

def grants(dst,write,quick):
    dst.mkdir()
    plan = list(cases(quick))
    x,meta = load_x()
    y = ref._spec.evaluate(x,'base2')
    ids = sorted({r[1] for r in plan})
    for i in ids:
        raw = np.concatenate([x[i].ravel(),y['out'][i].ravel()]).astype('>u2').tobytes()
        (dst/f'x{i}.mem').write_bytes(mem(raw))
        with (dst/f'sm{i}.mem').open('w') as f:
            for b in range(4):
                for r in range(b//2*8,b//2*8+8):
                    p = pack(y['P'+str(b%2)][i,r],16)
                    a = int(y['A'][i,r,0]) if b%2 else 0
                    partial = int(y['D'+str(1+b%2)][i,r,0])
                    d = int(y['D'][i,r,0]) if b%2 else 0
                    print(f'{(p<<56 | a<<40 | partial<<21 | d):046x}',file=f)
    with (dst/'plan.txt').open('w') as f:
        print(len(plan),file=f)
        for kind,i,cut,block in plan:
            print(i,cut,f'{sum(1<<t for t in block):0256x}',file=f)
    observations = []
    for design in ['gate','base','fixed']:
        files = roots(B if design=='base' else D2)
        if design=='gate':
            files[files.index(D2/'rtl/opt_sm.v')]=HERE/'gated/opt_sm.v'
        (dst/f'{design}.sha256').write_text(''.join(f'{sha256(p.read_bytes()).hexdigest()}  {p}\n' for p in files))
        # Disable the old pitch assertion only in 'fixed' so wrong words are observable.
        flags = ['-DSYNTHESIS'] if design=='fixed' else []
        command(dst,['iverilog','-g2012',*flags,'-s','pressure','-o','sim',*files,
                     B/'tb/simple_sram_8port.v',HERE/'gated/pressure.sv'],design+'_compile.log')
        text = command(dst,['vvp','-N','sim'],design+'.log')
        assert f'COMPLETE {len(plan)}\n' in text
        lines = [l.split()[1:] for l in text.splitlines() if l.startswith('OBS ')]
        stalls = [l.split()[2] for l in text.splitlines() if l.startswith('CE ')]
        for seq,(p,vals,stall) in enumerate(zip(plan,lines,stalls,strict=True)):
            kind,i,cut,block = p
            index,idx,rst,t,first,reads,writes,err,firstbad = map(int,vals[:9])
            actual,expected = vals[9:11]
            smerr,*other = map(int,vals[11:])
            c,v = other[:4],other[4:]
            assert (index,idx,rst)==(seq,i,cut)
            if design!='fixed' or not block:
                assert not (err or smerr),(design,p,vals)
            if not cut:
                assert reads==1536 and writes==512
                assert all(b-a>=32 for a,b in zip(c,c[1:]))
                if design=='gate':
                    end = 0
                    for j in range(4):
                        end = max(end,c[j]+3)+(36 if j%2 else 32)
                        assert v[j]==end+6,(seq,j,p,vals,end)
                if not block:
                    assert t==350 and first==210
            observations.append(dict(design=design,seq=seq,case=kind,id=i,cut=cut,
                lo=min(block) if block else '',hi=max(block) if block else '',
                inhibited=sum(t0<=t for t0 in block),cycles_observed=t,first=first,reads=reads,writes=writes,
                word_errors=err,first_bad=firstbad,actual=actual,expected=expected,sm_row_errors=smerr,
                **{f'cap{n}':a for n,a in enumerate(c)},**{f'sm_last{n}':a for n,a in enumerate(v)},ce_stall=int(stall),
                status='error' if err or smerr else ('aborted' if rst else 'ok')))
        print('grants',design,len(lines),'observed',flush=True)
    write(dst/'observed.csv',observations)
    summary = []
    for name in ['base','fixed','gate']:
        for category in ['nominal','single','burst','random','reset','restart']:
            group = [r for r in observations if r['case']==category and r['design']==name]
            times = [r['cycles_observed'] for r in group if r['status']=='ok']
            summary.append(dict(design=name,case=category,n=len(group),passed=len(times),
                wrong_output=sum(r['word_errors']>0 for r in group),wrong_sm=sum(r['sm_row_errors']>0 for r in group),
                aborted_correct_prefix=sum(r['status']=='aborted' for r in group),
                mean=np.mean(times) if times else '',p95=np.quantile(times,.95,method='inverted_cdf') if times else '',
                worst=max(times) if times else ''))
    write(dst/'summary.csv',summary)
    assert any(r['case']=='single' and r['lo']==90 and r['design']=='fixed' and r['word_errors'] and
               (r['actual'],r['expected'])==('01f4','01f0') for r in observations)
    (dst/'sim').unlink()
