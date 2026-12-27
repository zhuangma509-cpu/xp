"""Shared constants and input identity. Run in native with source env.sh."""
import collections, time, json, sys, os, hashlib, re, subprocess, shlex, datetime, shutil, traceback
from pathlib import Path
N=Path(__file__).resolve().parent
ROOT=N.parents[2]
OLD=ROOT/'04_联合优化'
B=ROOT/'common/baseline/fa350'
RC=OLD/'recheck'
R1=N.parent/'physical/runs/r1'
D={'guard307':RC/'split/guard/design','slim':OLD/'results/slim/design','exact304':RC/'split/exact/design',
   'guard309':RC/'impl/g309/guard309/design','fast304':RC/'split/fast/design','B8':B,'guard6':OLD/'results/guard6/design'}
SHELL={'orig':OLD/'integration/impl/shell.sv','overlap':RC/'overlap/shell.sv'}
CYC=dict(guard307=307,slim=337,exact304=304,guard309=309,fast304=304,B8=350,guard6=323)
V=Path(os.environ['VIVADO_BIN']).parent
G=V/'data/verilog/src/glbl.v'
sys.path[:0]=[str(OLD/'physical'),str(RC/'timing')]
from xrun import digest,stamp
assert __debug__ and sys.dont_write_bytecode and G.is_file()
def read(f):return json.loads(f.read_text())
def save(f,d):
    tmp=f.with_name(f.name+'.incomplete'); tmp.write_text(json.dumps(d,indent=2,ensure_ascii=False)+'\n');tmp.replace(f)
def now():return datetime.datetime.now().astimezone().isoformat(timespec='seconds')
def part(tag):
    core,kind,t=tag.split('_')
    return core,kind,int(float(t.replace('p','.'))*1000)
def sources(tag):
    core,kind,_=part(tag)
    src=D[core]
    files=[src/n for n in (src/'synth.f').read_text().splitlines()]
    assert len(files)==9
    return files + ([] if kind=='bare' else [SHELL[kind]])
def identity(tag):
    files=sources(tag)
    return dict(nine_sources=hashlib.sha256(b''.join(bytes.fromhex(digest(p)) for p in files[:9])).hexdigest(),
              files={str(f):digest(f) for f in files},EXP_MODE=1)
def hardware():
    avail=int(Path('/proc/meminfo').read_text().split('MemAvailable:')[1].split()[0])/1024**2
    disk=shutil.disk_usage(N).free/1024**3
    swap=next(int(l.split()[1]) for l in Path('/proc/meminfo').read_text().splitlines() if l.startswith('SwapFree:'))/1024**2
    return dict(available_GiB=round(avail,2),root_free_GiB=round(disk,2),swap_free_GiB=round(swap,2))
def execute(out,step,args,timeout=1800):
    for d in ('home','tmp'):(out/d).mkdir(exist_ok=True)
    env=dict(os.environ,HOME=str(out/'home'),TMPDIR=str(out/'tmp'))
    args=['/usr/bin/time','-v','-o',step+'.usage',*map(str,args)]
    t=time.monotonic()
    with (out/'commands.txt').open('a') as log,(out/(step+'.log')).open('x') as raw:
        print('#',now(),hardware(),file=log)
        print(shlex.join(args),file=log,flush=True)
        p=subprocess.Popen(args,cwd=out,env=env,stdout=raw,stderr=subprocess.STDOUT,start_new_session=True)
        try: ret=p.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            import signal
            os.killpg(p.pid,signal.SIGTERM)
            try:p.wait(15)
            except subprocess.TimeoutExpired:os.killpg(p.pid,signal.SIGKILL);p.wait()
            print('# TIMEOUT',timeout,file=log)
            raise
        print('# exit=%d seconds=%.3f'%(ret,time.monotonic()-t),file=log)
    txt=(out/(step+'.log')).read_text(errors='replace')
    if ret or re.search('^(?:ERROR|CRITICAL WARNING):',txt,re.M): raise RuntimeError(f'{step} rc={ret} {txt[-650:]}')
    return txt
def purge(out):
    # Retain all stdout, journals, pb, external WDB, crash logs. Only dispose this new case's simulator cache.
    assert out.resolve().is_relative_to(N) and out.is_dir()
    cache=out/'xsim.dir'
    if cache.is_dir():
        for i in cache.rglob('*'):
            if i.is_file() and (i.suffix in {'.log','.tcl','.jou','.wdb','.crash','.txt','.err'} or i.name.startswith(('core','hs_err'))):
                d=out/'cache_logs'/i.relative_to(cache); d.parent.mkdir(exist_ok=True,parents=True);shutil.copyfile(i,d)
        shutil.rmtree(cache)
def snapshot(out):
    names=[p for p in out.rglob('*') if p.is_file() and p.name!='evidence.sha256' and not set(p.relative_to(out).parts)&{'home','tmp','.Xil','xsim.dir'}]
    (out/'evidence.sha256').write_text(''.join(f'{digest(p)}  {p.relative_to(out)}\n' for p in sorted(names)))
