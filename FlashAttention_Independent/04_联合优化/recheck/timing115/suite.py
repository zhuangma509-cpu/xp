"""Vivado 11.5 ns native verification. Run two independent full snapshots at most."""
from export import P,src,sha,digest,HERE,stamp
from gate304 import g, graph
from fast304 import split_bus
from pathlib import Path
import datetime,inspect,sys,shutil,json,runpy,concurrent.futures,threading
OLD=P.parent/'timing'
SPLIT=P.parent/'split'
PERIOD=11500
t0=168000+PERIOD//2
first=t0+22*PERIOD-2000
assert (t0,first,t0+27*PERIOD,t0+28*PERIOD-2000)==(173750,424750,484250,493750)
def now():return datetime.datetime.now().astimezone().isoformat()
def model(k):return P/('export'+k)/'models'
def sample_code():
    old=inspect.getsource(g.samples)
    assert old.count('481000+14000')==1
    new=old.replace('481000+14000','424750+11500')
    funcs={};exec(compile(new,'samples115.py','exec'),vars(g),funcs)
    g.samples=funcs['samples'];g.expected_bus=split_bus
    return new
def prepare(k,out,code):
    source=src(k);m=model(k);out.mkdir()
    base=SPLIT/'guard' if k=='307' else P.parent/'impl/g309/guard309'
    config=base/'config.json'
    assert digest(config)=={'307':'be9e16418fb955052eda50e1651e3d713446a6fb2d16396bf92675b641832b84','309':'eedfda56f0603823efd10214058d7dbdea4eb627a0627bc42c5a682576f7ec1d'}[k]
    assert config.read_bytes()==(source.parent/'config.json').read_bytes()
    info=json.loads(config.read_text());audit=json.loads((source/'ooc/inputs.json').read_text())
    orig=info['sha256']
    assert audit['original']==orig and audit['period']==11.5
    assert set(audit['changes'])=={'design.xdc','vivado/ooc.tcl'}
    for f,h in orig.items():
        assert digest(base/'design'/f)==h
        if f!='design.xdc':assert digest(source/'design'/f)==h
    for f,h in audit['changes'].items():assert digest(source/'design'/f)==h
    assert (base/'design/design.xdc').read_bytes().replace(b'-period 14.000',b'-period 11.500')==(source/'design/design.xdc').read_bytes()
    commands=[s for s in (source/'ooc/console.log').read_text().splitlines() if s.startswith('Command: synth_design ')]
    assert len(commands)==1 and commands[0].endswith('-generic EXP_MODE=1')
    assert digest(source/'ooc/result.dcp')==sha[k]==(m/'input.sha256').read_text().split()[0]
    assert audit['reference12']!=sha[k]
    assert info['mode']=='wide_eq' and info['cycles']==int(k)
    exp,_=runpy.run_path(str(SPLIT/'model.py'))['compute'](backend=10 if k=='307' else 12)
    assert info['first']==exp['first_offer']==int(k)-126 and info['order']==exp['order']
    w=[]
    for i in range(64):w.append(max(194 if not w else w[-1]+1,info['first']+2*info['order'].index(i)))
    assert w==exp['writes'] and w[0]==194 and w[-1]==int(k)
    info['sha256']['design.xdc']=audit['changes']['design.xdc']
    info.update(recipe={'name':info['name'],'mode':'wide_eq'},short=True,writes=w,dcp=sha[k],period_ps=PERIOD,model_dir=str(m))
    g.reference(out,info)
    bench=out/'bench.sv';v=bench.read_text()
    assert v.count('14000')==1 and v.count('IO=2000')==1 and '1ps/1ps' in v
    bench.write_text(v.replace('PERIOD=14000','PERIOD=11500'))
    assert 'PERIOD=11500' in bench.read_text()
    (out/'samples115.py').write_text(code)
    for name in ('plan.txt','input.mem','sample.svh','expected.mem'):assert (out/name).read_bytes()==(OLD/'gate307'/name).read_bytes()
    if k=='307':assert (out/'expected_bus.txt').read_bytes()==(OLD/'gate307/expected_bus.txt').read_bytes()
    files=[Path(__file__),P/'export.py',P/'setup.sh',HERE/'gate_guard.py',HERE/'annotations.py',HERE/'xrun.py',OLD/'gate304.py',OLD/'fast304.py',OLD/'probe.py',config,source.parent/'config.json',SPLIT/'model.py',source/'ooc/inputs.json',source/'ooc/console.log',source/'ooc/result.dcp',source/'design/vivado/ooc.tcl',out/'samples115.py',out/'bench.sv',m/'input.sha256',*[source/'design'/f for f in orig]]
    (out/'candidate.sha256').write_text(''.join(digest(f)+'  '+str(f.resolve())+'\n' for f in files))
def resource():
    available=int(Path('/proc/meminfo').read_text().split('MemAvailable:')[1].split()[0])/1024**2
    disk=shutil.disk_usage(P).free/1024**3
    print(now(),'available_GiB',round(available,2),'disk_GiB',round(disk,2),flush=True)
    return available,disk
def simulate(root,k,mode):
    print(now(),k,mode,'start',flush=True)
    r=g.run_mode(root/k,src(k)/'design',model(k),mode,4)
    print(now(),k,mode,r['status'],flush=True)
    return r
def main(root):
    assert __debug__
    root.mkdir();code=sample_code()
    for k in ('307','309'):prepare(k,root/k,code)
    result={'307':[],'309':[]}
    def batch(pool,tasks):
        jobs={pool.submit(simulate,root,k,m):k for k,m in tasks}
        for f,k in jobs.items():
            result[k].append(f.result())
            (root/k/'summary.json').write_text(json.dumps(result[k],indent=2)+'\n')
            (root/'summary.json').write_text(json.dumps(result,indent=2)+'\n')
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        for m in ['rtl','func']:
            batch(pool,[(k,m) for k in result])
            assert all(r[-1]['status']=='PASS' for r in result.values())
        g.annotation_check(model('307'),root/'307')
        available,disk=resource()
        tasks=[('307','slow-extra'),('307','fast-extra')]
        if available>=20 and disk>=3:batch(pool,tasks)
        else:
            for t in tasks:
                a,b=resource();assert a>=11 and b>=1.8
                batch(pool,[t])
    print(now(),'complete',flush=True)
    if any(r['status']=='FAIL' for v in result.values() for r in v):raise SystemExit(1)
    if any(r.get('sdf_syntax')=='OPEN_EOF' for v in result.values() for r in v):raise SystemExit(2)
if __name__=='__main__':
    print(now(),sys.argv,flush=True)
    main(P/sys.argv[1])
