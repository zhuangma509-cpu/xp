"""Reuse both integrated source sets and their original five-frame stimuli."""
from pathlib import Path
import tempfile,hashlib,json,subprocess
here=Path(__file__).resolve().parent
integration=here.parent/'integration'
def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
assert __debug__
print('stream.sv',sha(here/'stream.sv'))
for name,sub,cycles,core in (('sync350','basevl',350,here.parents[1]/'common/baseline/fa350'),
                             ('guard6','impl',323,here.parent/'results/guard6/design')):
    src=integration/sub
    inputs=json.loads((src/'stream.json').read_text())
    assert inputs['ids']==[0,147,2,1204,1232] and inputs['bench']==sha(integration/'stream.sv')
    assert inputs['raw']==sha(src/'stream.bin') and (src/'stream.bin').stat().st_size==5*4096
    sources=(src/'synth.f').read_text().splitlines()
    assert len(sources)==9 and all(sha(src/f)==sha(core/f) for f in [*sources,'synth.f','design.xdc'])
    assert sha(src/'shell.sv')==sha(integration/'impl/shell.sv')==sha(here.parents[2]/'work/nz/fa_signoff/research/sram/shell_dual.sv')
    print(name,inputs['ids'],inputs['raw'],flush=True)
    with tempfile.TemporaryDirectory(dir=here) as directory:
        work=Path(directory)
        (work/'stream.bin').write_bytes((src/'stream.bin').read_bytes())
        cmd=['iverilog','-g2012','-s','stream',f'-Pstream.CYCLES={cycles}','-o',work/'stream.vvp',
             '-f','synth.f','shell.sv',here/'stream.sv']
        subprocess.run(cmd,cwd=src,check=True,timeout=60)
        log=subprocess.check_output(['vvp','-N','stream.vvp'],text=True,cwd=work,timeout=90)
        expected=[line for line in (src/'stream.log').read_text().splitlines() if line.startswith(('FRAME ','PASS '))]
        lines=[line for line in log.splitlines() if line.startswith(('FRAME ','PASS '))]
        assert len(lines)==6 and lines==expected
        assert f'RISING launch=+2ns read=-2ns/edge edges={5*(2048+cycles)} output_words=2560' in log
        print(log.split(str(here))[0],end='',flush=True)
