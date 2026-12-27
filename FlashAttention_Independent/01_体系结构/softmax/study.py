"""Reproduce the cycle, accuracy, wave and routing comparisons."""
from pathlib import Path
from hashlib import sha256
import re,csv,sys
import numpy as np
from arithmetic import B, D2, HERE, COMMON, ref, load_x, calculate, compare, pack, rne
from checks import command, zipfile
from schedule import Config,simulate,Hazard

def model_grid(out,write):
    cases = {
        'independent':Config(),
        'serial4':Config(lanes=4),
        'serial2':Config(lanes=2),
        'serial1':Config(lanes=1,banks=4),
        'borrow8':Config(borrow=True,cut=1),
        'borrow2':Config(lanes=2,borrow=True,cut=3),
        'pressure':Config(borrow=True,cut=1,block=tuple(range(208,253))),
    }
    runs = {}
    summary = []
    for name,c in cases.items():
        s,r = simulate(c)
        summary.append(dict(name=name,**s))
        runs[name] = r
        write(out/f'{name}.csv',r)
    write(out/'schedules.csv',summary)
    sensitivity = []
    def point(name,c,arg):
        try:
            data,_ = simulate(c)
            item = dict(test=name,lanes=c.lanes,argument=arg,status='legal',**{k:data[k] for k in
                ('done','first_pv','last_pv','first_sm','last_sm','score_margin','stall_credit','stall_pop','stall_p')})
        except Hazard as why:
            item = dict(test=name,lanes=c.lanes,argument=arg,status='rejected',failure=str(why))
        sensitivity.append(item)
    for n in [2,4,8]:
        for pipe in range(1,37):
            point('pipe',Config(lanes=n,pipe=pipe),pipe)
        for delay in range(0,23):
            point('delay',Config(lanes=n,delay=delay),delay)
        for k in range(5):
            point('red_after_pairs',Config(lanes=n,borrow=True,cut=k),k)
    for b in [1,2,3,4]:
        point('single_banks',Config(lanes=1,banks=b),b)
        point('wait_full_block',Config(lanes=2,banks=b,front=False),b)
        point('ii2_banks',Config(lanes=2,banks=b,ii=2),b)
    for d in [23,24,25]:
        point('fifo',Config(depth=d),d)
    write(out/'sweep.csv',sensitivity)
    counter = []
    for w in range(0,65):
        s = {}
        for name,R in [('independent',False),('borrow',True)]:
            d,_=simulate(Config(borrow=R,cut=1,block=tuple(range(190,190+w))))
            s.update({f'{name}_{k}':d[k] for k in ['done','first_take','last_take','credit_peak','stall_credit','stall_pop','fifo_peak']})
        extra = s['borrow_done']-s['independent_done']
        assert extra==max(32-w,0)
        counter.append(dict(width=w,extra=extra,**s))
    write(out/'turn.csv',counter)
    # Validate after simulation. These event rows are never used for scheduling.
    history = HERE.parents[2]/'work/nz/fa_verify/audit/expanded_counts/events.csv'
    by_event = {r['event']:r for r in csv.DictReader(history.open()) if r['cycles']=='350' and r['mode']=='base2'}
    match = []
    r = runs['independent']
    for op,name in [('Q','QK'),('V','PV')]:
        for field,event in [('fire',name),('pop',name+'_return')]:
            match.append((event,[a['t'] for a in r if field in a and a[field][0]==op]))
    for field,name in [('sm','S'),('take','T'),('incoming','W'),('write','o')]:
        match.append((name,[a['t'] for a in r if field in a]))
    audit = []
    for name,cycles in match:
        hist = []
        for interval in by_event[name]['runs'].split():
            ends = list(map(int,interval.split('-')))
            hist.extend(range(ends[0],ends[-1]+1))
        assert hist==cycles
        audit.append(dict(event=name,count=len(hist),first=hist[0],last=hist[-1],differences=0))
    write(out/'calibration.csv',audit)
    return runs,cases

def wave_check(dst,write,x,z,runs,quick):
    dst.mkdir()
    ids = [0,938,1203] if quick else [0,1,2,7,8,583,938,1078,1199,*range(1200,1208)]
    lines,tests = [],[]
    def tag(kind,b,s):
        return (dict(Q=0,V=16,R=48)[kind]) | b<<2 | s
    for name in ['borrow8','borrow2','pressure']:
        r = runs[name]
        for idx in ids:
            q,k,v=x[idx]
            tests.append(dict(test=len(tests),schedule=name,id=idx,edges=len(r)))
            for row in r:
                t=row['t']
                kind,b,s,j = row.get('fire',('Q',0,0,0))
                if row.get('stall')=='credit':
                    kind,b,s,j = next(u['fire'] for u in r[t:] if 'fire' in u)
                g=b//2*8
                a=pack(q[g:g+8,j] if kind=='Q' else z['p'][idx,b,:,j],16)
                rhs = (pack(k[b%2*8:b%2*8+8,j],16) if kind=='Q' else 1 if kind=='R' else
                       pack(v[b%2*8+j,s*8:s*8+8],16))
                valid = int('fire' in row or row.get('stall')=='credit')
                line = f"{t} {valid} {tag(kind,b,s):x} {a:x} {rhs:x} {int('stall_pop' not in row)}"
                line += f" {int('fire' in row)} {int('push' in row)} {int('pop' in row)} {row['reserved']} {row['filled']}"
                if 'pop' in row:
                    op,b,s,i = row['pop']
                    out = int(z['sums'][idx,b,i]) if op=='R' else pack(z['score'][idx,b,i] if op=='Q'
                             else z['pv'][idx,b,i,8*s:8*s+8],37)
                    line += f' {tag(op,b,s):x} {i} {out:x}'
                else:
                    line += ' 0 0 0'
                lines.append(line)
    write(dst/'tests.csv',tests)
    (dst/'wave.txt').write_text(str(len(lines))+'\n'+'\n'.join(lines)+'\n')
    command(dst,['iverilog','-g2012','-s','borrow_wave','-o','sim',B/'rtl/wave.sv',HERE/'borrow_wave.sv'],'compile.log')
    log = command(dst,['vvp','-N','sim'],'sim.log')
    assert f"WAVE frames={len(tests)} beats={len(tests)*288} reduced_rows={len(tests)*32} edges={len(lines)}" in log
    (dst/'sim').unlink()
    zipfile(dst/'wave.txt')
    print(log.splitlines()[0],flush=True)

def local_cost(out,write):
    records=[]
    for m in ['reduce_base','reduce_extra']:
        script=f'read_verilog "{HERE}/cost.v"; synth_xilinx -family xc7 -top {m} -noiopad -noclkbuf -nodsp; stat -tech xilinx'
        text = command(out,['yosys','-Q','-p',script],m+'.log')
        tail = text.rsplit('=== '+m+' ===',1)[1]
        cells={name:int(n) for name,n in re.findall(r'^ +([A-Z0-9]+)\s+([0-9]+)$',tail,re.M)}
        assert cells and 'Found and reported 0 problems.' in text
        records.append(dict(module=m,LUT1_to_6=sum(v for k,v in cells.items() if k.startswith('LUT')),**cells))
    write(out/'local_cost.csv',records)

def hazard_metrics(out,write,x,z,reference,meta):
    real,target = ref.mathematical(x)
    y = z['out']
    total = len(meta)
    groups={'teacher':[0],'all':list(range(total)),
            'unique':sorted(np.unique([d['sha'] for d in meta],return_index=True)[1]),
            'extra':list(range(total,len(x)))}
    assert len(groups['unique'])==1198
    for i,row in enumerate(meta):
        groups.setdefault('suite_'+row['suite'],[]).append(i)
    metric = []
    for group,ix in groups.items():
        ix=np.asarray(ix)
        m=ref.metrics(y[ix],real[ix],target[ix],ix)
        metric.append(dict(group=group,rate=m['diff']/m['words'],**m))
    write(out/'metrics.csv',metric)
    write(out/'extra.csv',[dict(id=i,q0=x[i,0,0,0],sha256_be=sha256(x[i].astype('>u2').tobytes()).hexdigest())
                           for i in groups['extra']])
    # Bad variant: return only 16 low bits of the 19-bit row sum.
    clipped = z['sums'] & 65535
    den = clipped[:,1::2]*2+rne(clipped[:,::2]*z['alpha'][:,1::2],1<<14)
    wrong = np.minimum(65535,rne(2*z['u'],np.maximum(den[...,None],1)))
    correct = y.reshape(wrong.shape)
    neg = []
    for name,ix in [('all',slice(0,total)),('teacher',slice(0,1)),('all_max',slice(2,3))]:
        valid = den[ix]!=0
        neg.append(dict(case=name,partial_sums_changed=np.sum(clipped[ix]!=z['sums'][ix]),
                        zero_den_rows=np.sum(~valid),wrong_words_with_nonzero_den=np.sum((wrong[ix]!=correct[ix]) & valid[...,None]),
                        valid_words=np.sum(valid)*32))
    write(out/'truncated_sum.csv',neg)
    # Preserve all operands at the two worst mathematical errors.
    worst = []
    for key in ['real','code']:
        i,r,c=[metric[1][key+'_'+k] for k in ['id','row','col']]
        trace = {k:int(reference[k][i,r,0]) for k in ['m0','m_final','A','D1','D2','D']}
        trace.update({k:int(reference[k][i,r,c]) for k in ['U1','U2','U','out']})
        worst.append(dict(metric=key,id=i,row=r,col=c,**trace,real=real[i,r,c],target=target[i,r,c],
                          P0=' '.join(map(str,reference['P0'][i,r])),P1=' '.join(map(str,reference['P1'][i,r]))))
    write(out/'worst.csv',worst)
    print('global',metric[1],flush=True)

def study(out,write,quick):
    runs,cases = model_grid(out,write)
    x,meta = load_x()
    reference = ref._spec.evaluate(x,'base2')
    records = []
    for name,r in runs.items():
        z=calculate(x,r,cases[name].lanes)
        compare(z,reference)
        raw = z['out'][:1200].astype('>u2').tobytes()
        digest=sha256(raw).hexdigest()
        assert all(sha256(raw[i*1024:i*1024+1024]).hexdigest()==entry['base2'] for i,entry in enumerate(meta))
        records.append(dict(name=name,frames=len(x),public=1200,unique_public=1198,extra=8,
                            output_words=z['out'].size,diff_vs_integer=0,public_sha256_be=digest))
    write(out/'equivalence.csv',records)
    hazard_metrics(out,write,x,z,reference,meta)
    wave_check(out/'wave',write,x,z,runs,quick)
    local_cost(out,write)
    from figures import plot
    plot(out,runs)
