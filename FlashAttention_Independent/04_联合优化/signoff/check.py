"""Run in 04_联合优化 with source ../../fpga/env.sh and python3 -B signoff/check.py.
Only the original teacher TB runs in the default-parameter check. The second
test is a separate directed four-state experiment on the 320-cycle branches.
"""
import hashlib,json,re,subprocess,tempfile
from pathlib import Path

here=Path(__file__).resolve().parent
stage=here.parent
teacher=stage.parents[1]/'大作业材料整合/code'
tb=teacher/'tb/tb_flash_attention.v'
ram=teacher/'rtl/simple_sram_8port.v'
base=stage.parent/'common/baseline/fa350'
def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
def run(path,*args):
    proc=subprocess.run(args,cwd=path,capture_output=True,text=True,timeout=60)
    return proc.returncode,proc.stdout+proc.stderr
def compile_rtl(work,name,top,test):
    root=stage/'results'/name
    design=root/'design'
    cfg=json.loads((root/'config.json').read_text())
    assert all(sha(design/k)==v for k,v in cfg['sha256'].items())
    paths=[design/f for f in (design/'synth.f').read_text().splitlines()]
    assert len(paths)==9
    default=int(re.search(r'module flash_attention_top #\(parameter EXP_MODE=(\d)\)',paths[-1].read_text())[1])
    code,out=run(work,'iverilog','-g2012','-s',top,'-o','sim.vvp',*paths,ram,test)
    assert code==0 and 'error' not in out.lower(),out
    return default,cfg

def direct(work,name):
    d,cfg=compile_rtl(work,name,'tb_flash_attention',tb)
    tmp=work/'build'
    original=stage/'results'/name/'smoke/cold0/build'
    for key in ['q.mem','k.mem','v.mem']:
        assert bytes.fromhex((teacher/'build'/key).read_text())==bytes.fromhex((original/key).read_text())
    expect=original/'expected.mem'
    (tmp/'expected.mem').write_bytes(expect.read_bytes())
    output=tmp/'rtl_output.mem'
    if output.exists():
        output.unlink()
    code,log=run(work,'vvp','-N','sim.vvp')
    actual=output.read_text().split()
    gold=expect.read_text().split()
    assert len(actual)==len(gold)==512 and all(re.fullmatch('[a-f0-9]{4}',k) for k in actual)
    mismatch=[j for j,(a,b) in enumerate(zip(actual,gold,strict=True)) if a!=b]
    if d:
        assert code==0 and not mismatch and f"PASS: all 512 output words match golden ({cfg['cycles']} compute cycles)" in log,log
    else:
        assert code and mismatch and f'FAIL: {len(mismatch)} of 512 output words differ from golden' in log,log
    print('teacher',name,'EXP_MODE',d,'mismatch',len(mismatch),'first index / expected / actual',
          [mismatch[0],gold[mismatch[0]],actual[mismatch[0]]] if mismatch else '-',
          'vvp_status',code,'output_sha256',sha(output),flush=True)

def check():
    assert __debug__
    for f in [tb,ram]:
        assert f.read_bytes()==(base/'tb'/f.name).read_bytes()
        print(f.name,sha(f))
    with tempfile.TemporaryDirectory(dir=here) as path:
        work=Path(path)
        (work/'build').mkdir()
        for f in ['q.mem','k.mem','v.mem']:
            raw=(teacher/'build'/f).read_bytes()
            (work/'build'/f).write_bytes(raw)
            print(f,hashlib.sha256(raw).hexdigest())
        for name in ('guard6','slim','guard4','guard','rapid','wide320','exact320','exact321','exact325','eco','small'):
            direct(work,name)
        test=here/'halves.sv'
        print(test.name,sha(test))
        for name in ('rapid','exact320','wide320'):
            compile_rtl(work,name,'halves',test)
            code,log=run(work,'vvp','-N','sim.vvp')
            print(name,log.split('PASS')[0],end='',flush=True)
            assert code==0 and log.count('PASS 8 directed frames')==1,log
            print('PASS 8 directed frames',flush=True)

if __name__=='__main__':
    check()
