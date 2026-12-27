"""Run only isolated small timing controls in a resource-limited batch."""
from pathlib import Path
import os, shutil, subprocess, shlex, hashlib, json, datetime, re
A=Path(__file__).resolve().parent
V=Path(os.environ['VIVADO_BIN']).parent
B=Path(os.environ['BATCH'])
tag='guard307_bare_11p5'
N=A.parent/'native'
M=N/'runs'/tag/'models'
D=A.parent/'physical/runs/r1'/tag/'final.dcp'
GLBL=V/'data/verilog/src/glbl.v'
def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
def dump(path,data):
    with path.open('x') as f:json.dump(data,f,indent=2,ensure_ascii=False);f.write('\n')
def check():
    exp=json.loads((M.parent/'export.json').read_text())
    assert sha(D)==exp['dcp_sha256']=='c67e8908274fcaddaee6ec80c5584efdedc833c69e82e65e2677526d66675aa3'
    for p in ['post_time.v','post_time.sdf','post_time_fast.sdf','ff.tsv']:
        assert sha(M/p)==exp['models'][p]
    with (B/'inputs.sha256').open('x') as f:
        for p in [A/'runner.py',M.parent/'export.json',D,*[M/u for u in ('post_time.v','post_time.sdf','post_time_fast.sdf','ff.tsv')],GLBL,N/'libraries.sha256']:
            print(sha(p),os.path.relpath(p,A),sep='  ',file=f)
def call(d,tag,*cmd):
    cmd=['/usr/bin/time','-v','-o',tag+'.usage',*map(str,cmd)]
    with (d/'commands.txt').open('a') as f:
        print('#',datetime.datetime.now().astimezone().isoformat(),file=f)
        print(shlex.join(cmd),' >',tag+'.log','2>&1',file=f,flush=True)
        with (d/(tag+'.log')).open('xb') as out:
            rc=subprocess.run(cmd,cwd=d,stdout=out,stderr=subprocess.STDOUT).returncode
        print('# exit',rc,file=f)
    return rc
def xrun(d,field='max',extra=(),lib=True,annotate=True):
    args=['xvlog','bench.v']
    if lib: args.append(GLBL)
    elab=['xelab','work.check']
    if lib: elab+=['work.glbl','-L','simprims_ver','-L','unimacro_ver','-L','secureip']
    if annotate: elab+=['-sdf'+field,'/check/dut='+str(d/'sample.sdf')]
    elab+=['-transport_int_delays','-pulse_int_r','0','-pulse_r','0',*extra,'-s','probe','-mt','2']
    results={}
    for step,argv in [('compile',args),('elab',elab),('sim',['xsim','probe','-runall'])]:
        results[step]=rc=call(d,step,*argv)
        if rc:break
    cache=d/'xsim.dir'
    if cache.exists():
        for t in cache.rglob('*'):
            if t.is_file() and t.suffix in ('.log','.txt','.tcl'):
                k=d/'cache_text'/t.relative_to(cache);k.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(t,k)
        shutil.rmtree(cache)
    dump(d/'return.json',results)
    print(d.name,results,flush=True)
    return results
