"""Run Xilinx simulators in fresh per-case directories, preserving logs and hashes."""
from pathlib import Path
import os, subprocess, shlex, hashlib, shutil, time, re
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
BASE=ROOT/'common/baseline/fa350'
HIST=ROOT.parent/'work/nz/fa_signoff'
SRC=Path(os.environ['VIVADO_BIN']).parent/'data/verilog/src'
LIBS=['-L','simprims_ver','-L','unimacro_ver','-L','secureip']
TRANSPORT=['-transport_int_delays','-pulse_int_r','0']
EXTRA=['-pulse_r','0']
def digest(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        while b:=f.read(1024*1024): h.update(b)
    return h.hexdigest()
def stamp(out,files):
    with (out/'inputs.sha256').open('w') as f:
        for p in files:
            print(digest(p)+'  '+os.path.relpath(p.resolve(),out),file=f)
def run(out,step,cmd,timeout=1400):
    for name in ('home','tmp'):
        (out/name).mkdir(exist_ok=True)
    env=dict(os.environ,HOME=str(out/'home'),TMPDIR=str(out/'tmp'),LC_ALL='C.UTF-8',LANG='C.UTF-8')
    args=list(map(str,cmd))
    t=time.monotonic()
    with (out/'commands.txt').open('a') as log, (out/(step+'.log')).open('w') as raw:
        print(shlex.join(args),file=log,flush=True)
        result=subprocess.run(args,cwd=out,env=env,stdout=raw,stderr=subprocess.STDOUT,timeout=timeout)
        print(f'# exit={result.returncode} seconds={time.monotonic()-t:.3f}',file=log)
    text=(out/(step+'.log')).read_text(errors='replace')
    if result.returncode or re.search('^ERROR:',text,re.M):
        raise RuntimeError(f'{out}/{step} exit={result.returncode}\n{text[-900:]}')
    return text
def trim(out):
    for name in ['xsim.dir','.Xil','home','tmp']:
        if (out/name).is_dir():
            shutil.rmtree(out/name)
    for pat in ('*.wdb','*.pb','*.jou','xsim.log','xvlog.log','xelab.log'):
        for f in out.glob(pat): f.unlink()
