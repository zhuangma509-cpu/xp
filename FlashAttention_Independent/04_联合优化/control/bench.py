"""Protocol, restart and arithmetic checks. The original course TB and watcher are never edited.
The enhanced monitor is specialized to the mathematical packet schedule of the tested pipeline.
"""
import argparse, csv, hashlib, json, re, os, itertools, sys, gzip, subprocess, concurrent.futures, tempfile, importlib.util, shutil
from pathlib import Path
import numpy as np
from ooc import P,R,B,N,SOURCES,mark,sha
def mod(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
ref=mod('common_ref',R/'common/golden/reference.py')
old=mod('historic_spec',N/'numeric/model.py')
def data(mode):
    x,meta=ref.public()
    G=N/'numeric/results'
    stress=np.fromfile(G/'stress.qkv.u16be','>u2').astype('int64').reshape(32,3,16,32)
    for a,rec in zip(stress,csv.DictReader((G/'stress_inputs.csv').read_text().splitlines()),strict=True):
        assert hashlib.sha256(a.astype('>u2').tobytes()).hexdigest()==rec['sha256']
    fail=np.stack([np.loadtxt(N/f'audit/unequal/base2/{key}.mem',dtype=np.int64,converters=lambda t:int(t,16)).reshape(16,32) for key in 'qkv'])
    x=np.concatenate([x,stress,fail[None]])
    if mode in old.DESIGNS:
        y=old.evaluate(x,**old.DESIGNS[mode])['out']
        if mode=='base2':np.testing.assert_array_equal(y,ref.integer(x))
        for name,sub in [('public',y[:1200]),('stress',y[1200:1232])]:
            assert sub.astype('>u2').tobytes()==(G/f'{mode}.{name}.u16be').read_bytes()
        assert y[-1].astype('>u2').tobytes()==bytes.fromhex((N/f'audit/unequal/{mode}/expected.mem').read_text())
    else:
        spec=mod('new_spec',P/'numeric/model.py')
        if mode=='wide_eq':
            # Independent tie detection and mathematical mean. No use of the circuit's D comparison.
            m=spec.evaluate(x,'wide',11)
            tie=np.ptp(m['score'],axis=-1,keepdims=True)==0
            assert np.array_equal(tie,m['d']==1048560)
            y=np.where(tie,spec.even(x[:,2].sum(axis=1,keepdims=True),16),m['out'])
        else:
            y=spec.integer(x,mode.split('_')[0],11 if mode=='wide' else 10 if mode.endswith('_u10') else 0)
    return x,y
def schedule(first,order):
    arrival={z:first+2*i for i,z in enumerate(order)}
    assert sorted(arrival)==list(range(64))
    write=[]; last=193
    for z in range(64):
        last=max(last+1,arrival[z]);write.append(last)
    return arrival,write
def mkbench(dest,first,order):
    arr,w=schedule(first,order); n=w[-1]
    s=(B/'tb/bench.sv').read_text().replace('TARGET=350;',f'TARGET={n};').replace('first!=210',f'first!={w[0]}')
    repl='        case(n)\n'+''.join(f'            {i}:write_time={t};\n' for i,t in enumerate(w))+'            default:write_time=-1;\n        endcase\n'
    s=s[:s.index('        if(n<4)')]+repl+s[s.index('    endfunction'):]
    s=s.replace('cyc==209 || cyc==336',f'cyc=={w[0]-1} || cyc=={max(arr.values())}')
    (dest/'bench.sv').write_text(s)
    pr=(B/'tb/probe.sv').read_text().replace('c<=336',f'c<={max(arr.values())}').replace('c==337',f'c=={max(arr.values())+1}').replace('c!=350',f'c!={n}').replace(f'c>=210 && c<={max(arr.values())} && c%2==0',f'c>={first} && c<={max(arr.values())} && c%2=={first%2}')
    pr=pr.replace('    integer c=',"""    reg [5:0] expected_z[0:63];
    initial begin
"""+''.join(f'        expected_z[{i}]=6\'d{z};\n' for i,z in enumerate(order))+"""    end
    integer c=""")
    pr=pr.replace('seen[bench.dut.incoming]=1;', '''if(bench.dut.incoming!==expected_z[arrived]) $fatal(1,"producer order c=%0d",c);
                seen[bench.dut.incoming]=1;''')
    (dest/'probe.sv').write_text(pr)
    return w
def run(work,cmd,f,timeout=600):
    with f.open('w') as out:
        out.write(' '.join(map(str,cmd))+'\n');out.flush()
        r=subprocess.run(cmd,cwd=work,stdout=out,stderr=subprocess.STDOUT,timeout=timeout)
    raw=f.read_text(errors='replace')
    if r.returncode or re.search(r'(?im)\b(?:fatal|fail|error):',raw):raise RuntimeError(str(f)+'\n'+raw[-900:])
    return raw
def mem(path,arr):
    raw=arr.astype('>u2').tobytes().hex()
    path.write_bytes(('\n'.join(raw[i:i+4] for i in range(0,len(raw),4))+'\n').encode())
def test(which,mode='base2',first=210,kind='smoke',order=None,jobs=2,root=None):
    if order is None:order=[32*g+r*4+j for g in range(2) for j in range(4) for r in range(8)]
    cand=(root or P/'results')/which
    d=cand/'design';h=mark(d)
    dst=cand/kind;dst.mkdir()
    x,y=data(mode)
    w=mkbench(dst,first,order)
    files=[d/s for s in SOURCES]+[B/'tb/simple_sram_8port.v']
    cold=[0,2,7,568,938,1072,1078,1201,1204,1227,1230,1232]
    def teacher(idx):
        label=dst/f'cold{idx}'
        b=label/'build';b.mkdir(parents=True)
        for k,v in zip(['q','k','v','expected'],[*x[idx],y[idx]],strict=True):mem(b/(k+'.mem'),v)
        log=run(label,['vvp','-N',dst/'teacher.vvp'],label/'sim.log',60)
        txt=f'COURSE cycles={w[-1]} first={w[0]} last={w[-1]} read_beats=192 write_beats=64 read_words=1536 write_words=512 order=strict'
        assert log.splitlines().count(txt)==1 and log.count(f'PASS: all 512 output words match golden ({w[-1]} compute cycles)')==1
        assert bytes.fromhex((b/'rtl_output.mem').read_text())==y[idx].astype('>u2').tobytes()
        if fullcold:
            actual=bytes.fromhex((b/'rtl_output.mem').read_text())
            packet=(idx,actual,log,hashlib.sha256(x[idx].astype('>u2').tobytes()).hexdigest())
            shutil.rmtree(label)
            return packet
        return idx
    tb=[B/'tb/tb_flash_attention.v',R/'common/tools/course_watch.sv']
    run(dst,['iverilog','-g2012','-DFA_EXP_MODE=1','-s','tb_flash_attention','-s','course_watch','-o','teacher.vvp',*files,*tb],dst/'teacher.compile')
    fullcold=kind=='teacher'
    checks=range(len(x)) if fullcold else cold[:2]+cold[-1:] if kind=='smoke' else cold
    with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as tp:
        done=list(tp.map(teacher,checks))
    summary=dict(name=which,mode=mode,first=w[0],last=w[-1],order=order,writes=w,cold=len(done),sha256=h,bench={str(f.relative_to(R)):sha(f) for f in [*tb,files[-1],B/'tb/bench.sv',B/'tb/probe.sv']})
    if fullcold:
        assert [i for i,*_ in done]==list(checks)
        raw=b''.join(q[1] for q in done)
        assert raw==y.astype('>u2').tobytes()
        (dst/'actual.u16be').write_bytes(raw)
        (dst/'cold.log.gz').write_bytes(gzip.compress(''.join(f'FRAME {i} INPUT {h}\n'+log for i,_,log,h in done).encode(),mtime=0))
        summary['actual']=hashlib.sha256(raw).hexdigest()
    if not fullcold:
        cmd=['iverilog','-g2012','-s','bench','-s','probe','-o','enhanced.vvp',*files,dst/'bench.sv',dst/'probe.sv']
        run(dst,cmd,dst/'bench.compile')
        maps=list(itertools.permutations([0,512,1024,1536]))
        plan=[]
        def add(i,cut=0,phase=0,flags=3):plan.append((i,*maps[len(plan)%24],cut,phase,flags))
        if kind=='full':
            for i in range(len(x)):add(i)
        if kind=='stress':
            for i in range(1200,1233):add(i)
        for i in (cold if kind!='smoke' else [2,938,1232]):add(i,flags=7)
        if kind!='smoke':
            cuts=sorted({1,2,3,32,33,34,35,36,64,65,66,67,68,77,78,82,90,97,100,110,127,128,129,130,154,160,161,162,163,164,171,180,187,188,189,190,191,192,193,194,198,w[0]-1,w[0],w[0]+1,w[3],w[31],w[35]-1,w[35],w[-1]-2,w[-1]-1,first+125,min(first+126,w[-1]-1)})
            for cut in cuts:
                for phase in range(2):
                    add(cold[(cut+phase)%len(cold)],cut,phase)
                    add(cold[(cut+phase+5)%len(cold)])
        else:
            add(938,w[-1]-1)
            add(7)
        def shard(arg):
            j,lines=arg
            sd=dst/f's{j:02}';sd.mkdir()
            ids=[row[0] for row in lines]; ok=[row[0] for row in lines if not row[-3]]
            (sd/'plan.txt').write_text(''.join(' '.join(map(str,row))+'\n' for row in lines))
            for fn,arr in [('qkv',x[ids]),('expected',y[ids])]:mem(sd/(fn+'.mem'),arr)
            log=run(sd,['vvp','-N',dst/'enhanced.vvp','+PLAN=plan.txt','+QKV=qkv.mem','+EXPECT=expected.mem',f'+TOTAL={len(lines)}'],sd/'sim.log')
            assert log.splitlines().count(f'END {len(ok)} {len(lines)-len(ok)}')==1
            actual=bytes.fromhex((sd/'actual.mem').read_text()); assert actual==y[ok].astype('>u2').tobytes()
            (sd/'actual.u16be').write_bytes(actual)
            frames=[[int(a) for a in s.split()[1:]] for s in log.splitlines() if s.startswith('FRAME ')]
            buffers=[s for s in log.splitlines() if s.startswith('BUFFER ')]
            assert len(frames)==len(lines) and len(buffers)==len(ok)
            ii=[]
            for ix,(frame,row) in enumerate(zip(frames,lines,strict=True)):
                assert frame[0:2]==[ix,row[0]] and frame[-2:]==[row[-3],0]
                if row[-3]==0:assert frame[3:10]==[w[-1],64,64,64,64,w[0],w[-1]]
                if ix and lines[ix-1][-1]==7 and row[-1]==7:
                    ii.append(frame[2]-frames[ix-1][2]);assert ii[-1]==w[-1]
            for fn in ['bus.log','qkv.mem','expected.mem','actual.mem']:
                path=sd/fn
                if fn=='bus.log':(sd/(fn+'.gz')).write_bytes(gzip.compress(path.read_bytes(),compresslevel=2,mtime=0))
                path.unlink()
            return dict(complete=len(ok),cut=len(lines)-len(ok),adjacent=len(ii),peak=max(int(z.split()[-1]) for z in buffers),actual=hashlib.sha256(actual).hexdigest())
        k=1 if kind=='smoke' else jobs
        # Keep adjacent-start runs together. Each partition is an independent cold simulation.
        sets=[plan[i*len(plan)//k:(i+1)*len(plan)//k] for i in range(k)]
        with concurrent.futures.ThreadPoolExecutor(max_workers=k) as tp:stats=list(tp.map(shard,enumerate(sets)))
        summary.update(shards=stats,**{a:sum(z[a] for z in stats) for a in ['complete','cut','adjacent']})
        assert summary['adjacent']>=1
        (dst/'enhanced.vvp').unlink()
    (dst/'teacher.vvp').unlink()
    assert mark(d)==h
    (dst/'pass.json').write_text(json.dumps(summary,indent=1,ensure_ascii=False))
    print('PASS',which,mode,kind,w[0],w[-1],len(done),'cold, enhanced',summary.get('complete'),summary.get('cut'),summary.get('adjacent'),flush=True)
if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('name');ap.add_argument('first',type=int);ap.add_argument('--mode',default='base2')
    ap.add_argument('--order',type=lambda s:list(map(int,s.split(','))))
    ap.add_argument('--kind',default='smoke',choices=['smoke','stress','full','teacher'])
    ap.add_argument('-j',type=int,default=2)
    a=ap.parse_args()
    test(a.name,a.mode,a.first,a.kind,a.order,a.j)
