#!/usr/bin/env python3
"""Serial XC7 synthesis, with common array and softmax hierarchy outside the comparison."""
from pathlib import Path
from hashlib import sha256
import os, sys, json, subprocess, shutil, time, gzip

BASE = Path(__file__).resolve().parent
os.chdir(BASE)
OUT = Path(os.environ.get('MAP_RUN','.'))
assert OUT.resolve().is_relative_to(BASE)
TOP = 'flash_attention_top'
LOCAL = Path('../../../fpga/.local/tools/usr/bin/yosys')
YOSYS = os.environ.get('YOSYS',str(LOCAL) if LOCAL.is_file() else shutil.which('yosys'))
B = Path(YOSYS).resolve()
os.environ['PATH'] = str(B.parent) + ':' + os.environ['PATH']
BASELINE = Path('../../common/baseline/fa350')
STANDARD = (BASELINE/'synth.f').read_text().split()
assert len(STANDARD)==9
DEFAULT = 'B8 ram_kv ram_kv_fold ram_shared ram_xor ram_flat ram_shared_xor_flat ps d8 nr8'.split()
def digest(p):
    return sha256(p.read_bytes()).hexdigest()
def available():
    return int(next(x for x in Path('/proc/meminfo').read_text().splitlines() if x.startswith('MemAvailable:')).split()[1])
def run(name):
    unit = name.startswith('unit/')
    if unit: name = name.split('/',1)[1]
    assert Path(name).name==name and name not in ('..','.')
    root = BASELINE if name in ('B8', 'full_hierarchy') else Path('../results') / name / 'design'
    sources = (root/'synth.f').read_text().split()
    assert sources == STANDARD, name
    work = OUT/'raw/B8' if name == 'full_hierarchy' else OUT/('unit' if unit else 'cases')/name
    work.mkdir(parents=True,exist_ok=True)
    ys = work / 'map.ys'
    src = ' '.join(str(root/path) for path in sources)
    body = f'read_verilog -sv -DSYNTHESIS {src}\nchparam -set EXP_MODE 1 {TOP}\n'
    if name=='full_hierarchy':
        body += f'synth_xilinx -family xc7 -top {TOP} -noiopad -noclkbuf\n'
    elif unit:
        body += f'hierarchy -check -top {TOP}\nsetattr -mod -unset top {TOP}\n'
        body += 'synth_xilinx -family xc7 -top satdiv -noiopad -noclkbuf -flatten\n'
    else:
        body += f'hierarchy -check -top {TOP}\nblackbox *wave *opt_sm*\n'
        body += f'setattr -mod -set keep_hierarchy 1 satdiv\nsynth_xilinx -family xc7 -top {TOP} -noiopad -noclkbuf -flatten\n'
    target = 'satdiv' if unit else TOP
    body += f'check -assert\ntee -o {work}/stat.json stat -json -top {target}\n'
    if name != 'full_hierarchy' and not unit:
        for t in ('RAM32M','RAM64M','RAM32X1D','RAM64X1D','RAM32X1S','RAM64X1S'):
            body += f'tee -o {work}/{t}.txt select -list t:{t}\n'
    files = {f:digest(root/f) for f in ['synth.f',*sources]}
    config = root.parent/'config.json'
    if name not in ('full_hierarchy','B8') and config.exists():
        ref = json.loads(config.read_text())['sha256']
        assert all(v==ref[f] for f,v in files.items()), name
    identity = dict(rtl=files,ys=sha256(body.encode()).hexdigest(),yosys=digest(B),
                    abc=digest(B.parent/'yosys-abc'))
    record = work/'run.json'
    if name=='full_hierarchy' and (work/'stat.json').exists() and not record.is_file():
        assert ys.read_text()==body
        print('original pilot found, set MAP_RUN=replay to repeat',flush=True)
        return
    if record.is_file():
        info = json.loads(record.read_text())
        if info['identity']==identity and info.get('exit')==0 and (work/'stat.json').is_file():
            print('cached',name,flush=True)
            return
        raise ValueError(f'{name}: archive existing results first')
    ys.write_text(body)
    while available()<5*1024*1024:
        print('waiting for 5 GiB MemAvailable',name,flush=True)
        time.sleep(15)
    env = dict(os.environ,TMPDIR=str(work.absolute()))
    cmd = ['/usr/bin/time','-v','yosys','-s',str(ys)]
    info = dict(identity=identity,start=time.strftime('%FT%T%z'),cmd=cmd,nice=os.nice(0),
                cores=sorted(os.sched_getaffinity(0)),mem_kib=available(),
                version=subprocess.check_output([B,'-V'],text=True).strip())
    record.write_text(json.dumps(info,indent=2)+'\n')
    print(info['start'],'start',name,flush=True)
    with (work/'output.log').open('w') as out,(work/'run.log').open('w') as err:
        r = subprocess.run(cmd,env=env,stdout=out,stderr=err)
    info.update(exit=r.returncode,end=time.strftime('%FT%T%z'))
    record.write_text(json.dumps(info,indent=2)+'\n')
    print(info['end'],'end',name,r.returncode,flush=True)
    if r.returncode: raise SystemExit(r.returncode)
    with (work/'output.log').open('rb') as log, gzip.open(work/'output.log.gz','wb',compresslevel=3) as archive:
        shutil.copyfileobj(log,archive)
    (work/'output.log').unlink()
if __name__=='__main__':
    if os.nice(0)<12: os.nice(12-os.nice(0))
    allowed = os.sched_getaffinity(0)
    if len(allowed)>1:
        cpu = 28 if 28 in allowed else min(allowed)
        os.sched_setaffinity(0,{int(os.environ.get('CPU',str(cpu)))})
    for name in sys.argv[1:] or DEFAULT: run(name)
