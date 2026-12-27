"""12 ns native 307-cycle implementation. No time scaling of DUT paths, annotated I/O or reset delay."""
from gate304 import P, g, xrun, graph
from fast304 import split_bus
from probe import timed
from pathlib import Path
import sys,datetime,inspect,json,runpy,traceback
src=P.parent/'impl/guard12/guard/fresh12'
split=P.parent/'split/guard';model=P/'export307/models'
def prepare(out,need_sdf):
    config=json.loads((split/'config.json').read_text())
    assert xrun.digest(split/'config.json')=='be9e16418fb955052eda50e1651e3d713446a6fb2d16396bf92675b641832b84'
    orig=config['sha256'];audit=json.loads((src/'ooc/inputs.json').read_text())
    assert audit['period']==12 and audit['original']==orig
    assert set(audit['changes'])=={'design.xdc','vivado/ooc.tcl'}
    for f,sha in orig.items():
        assert xrun.digest(split/'design'/f)==sha
        if f!='design.xdc':assert xrun.digest(src/'design'/f)==sha
    for f,sha in audit['changes'].items():assert xrun.digest(src/'design'/f)==sha
    assert (split/'design/design.xdc').read_bytes().replace(b'-period 14.000',b'-period 12.000')==(src/'design/design.xdc').read_bytes()
    console=(src/'ooc/console.log').read_text()
    commands=[s for s in console.splitlines() if s.startswith('Command: synth_design ')]
    assert len(commands)==1 and commands[0].endswith('-generic EXP_MODE=1')
    d=xrun.digest(src/'ooc/result.dcp')
    assert d==(model/'input.sha256').read_text().split()[0]=='af195e33e2611b790974fd1ee1a8e8c5e2a0248fae1042731ca43495ba19a457'
    assert config['mode']=='wide_eq' and config['first']==181 and config['cycles']==307
    w=[];seq=config['order']
    for i in range(64):w.append(max(194 if not w else w[-1]+1,181+2*seq.index(i)))
    o,_=runpy.run_path(str(split.parent/'model.py'))['compute'](backend=10)
    assert w==o['writes'] and seq==o['order'] and w[0]==194 and w[-1]==307
    config['sha256']['design.xdc']=audit['changes']['design.xdc']
    config.update(recipe={'name':'guard','mode':'wide_eq'},writes=w,short=True,dcp=d,model_dir=str(model),period_ps=12000)
    g.expected_bus=split_bus
    g.reference(out,config)
    bench=out/'bench.sv';v=bench.read_text()
    assert v.count('14000')==1 and v.count('IO=2000')==1
    bench.write_text(v.replace('PERIOD=14000','PERIOD=12000'))
    assert 'PERIOD=12000' in bench.read_text()
    # Clock begins at 168000 ps. First high edge is 174000. First previous-boundary
    # observation is 2ns before the 23rd active edge. Preserve the original paired checks.
    samples=inspect.getsource(g.samples)
    assert samples.count('481000+14000')==1 and 168000+6000+22*12000-2000==436000
    samples=samples.replace('481000+14000','436000+12000')
    (out/'samples12.py').write_text(samples)
    funcs={};exec(compile(samples,'samples12.py','exec'),vars(g),funcs);g.samples=funcs['samples']
    for f in ('sample.svh','plan.txt','input.mem','expected.mem'):assert (out/f).read_bytes()==(P/'gate304'/f).read_bytes()
    files=[Path(__file__),P/'gate304.py',P/'fast304.py',P/'probe.py',split/'config.json',split.parent/'model.py',src/'ooc/inputs.json',src/'ooc/console.log',src/'ooc/result.dcp',src/'design/vivado/ooc.tcl',out/'samples12.py',model/'input.sha256',*[src/'design'/f for f in orig]]
    (out/'candidate.sha256').write_text(''.join(xrun.digest(p)+'  '+str(p.resolve())+'\n' for p in files))
    if need_sdf:g.annotation_check(model,out)
def main(out,modes):
    assert modes and set(modes)<={'func','slow-extra','fast-extra'}
    out.mkdir();prepare(out,any('extra' in m for m in modes));g.timed=timed
    results=[]
    for mode in ['rtl',*modes]:
        r=g.run_mode(out,src/'design',model,mode,4)
        results.append(r);(out/'summary.json').write_text(json.dumps(results,indent=2)+'\n')
        if mode=='rtl' and r['status']!='PASS':break
    if any(r['status']=='FAIL' for r in results):raise SystemExit(1)
    if any(r.get('sdf_syntax')=='OPEN_EOF' for r in results):raise SystemExit(2)
if __name__=='__main__':
    print(datetime.datetime.now(),sys.argv,flush=True)
    try:main(P/sys.argv[1],sys.argv[2:])
    finally:print(datetime.datetime.now(),flush=True)
