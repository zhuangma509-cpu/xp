"""Use identical five-attempt stimuli to verify that the guard RTL genuinely corrects ID 147."""
from pathlib import Path
import sys,shutil,json
from gate_guard import HERE,BASE,stamp,timed,model,generate,np,digest

def main(good,raw,out):
    expected=json.loads((good/'config.json').read_text())
    baseline=json.loads((raw.parent/'config.json').read_text())
    assert expected['short'] and expected['recipe']['mode']=='wide_eq' and baseline['recipe']['mode']=='wide'
    assert all(expected[k]==baseline[k] for k in ('cycles','first','order'))
    assert json.loads((good/'rtl/result.json').read_text())['status']=='PASS'
    for name,sha in baseline['sha256'].items(): assert digest(raw/name)==sha
    out.mkdir(parents=True)
    sources=[raw/n for n in (raw/'synth.f').read_text().splitlines()]
    sram=BASE/'tb/simple_sram_8port.v'
    files=[Path(__file__),good/'rtl/bus.txt',good/'rtl/output.mem',raw.parent/'config.json',*sources,sram]
    for f in ('bench.sv','sample.svh','input.mem','plan.txt'):
        shutil.copyfile(good/f,out/f)
        files.extend([good/f,out/f])
    stamp(out,files)
    timed(out,'compile',['iverilog','-g2012','-DRTL','-DEXP=1','-s','check_course','-o','sim',*sources,sram,'bench.sv'])
    sim=timed(out,'simulate',['vvp','-N','sim'])
    (out/'sim').unlink()
    assert 'FINISHED completed=4 aborted=1' in sim and 'FATAL' not in sim
    read=lambda path:path.read_text().lower().splitlines()
    a=read(out/'bus.txt'); b=read(good/'rtl/bus.txt')
    assert len(a)==len(b)==1150
    delta=[]
    for lhs,rhs in zip(a,b):
        x=lhs.split();y=rhs.split()
        assert x[:-1]==y[:-1]
        if x!=y:
            assert x[:2]==['1','147'] and x[3]=='1'
            assert x[-1]=='0001'*8 and y[-1]=='0000'*8
            delta.append(int(x[2]))
    assert len(delta)==64
    plan=[int(line.split()[1]) for line in read(out/'plan.txt')[1:]]
    x=np.frombuffer(bytes.fromhex((out/'input.mem').read_text()),'>u2').astype(np.int64).reshape(-1,3,16,32)
    raw_expected=model.integer(x,'wide',11)[np.array(plan)==0].astype('>u2').tobytes()
    assert bytes.fromhex((out/'output.mem').read_text())==raw_expected
    print('PASS eco6 vs guard6. Same 1150 control/address transactions, only differing transfers')
    print('ID 147,',len(delta),'writes, cycles',delta[0],delta[-1],', all 512 lanes changed from 1 to 0')
if __name__=='__main__': main(*(Path(t).resolve() for t in sys.argv[1:]))
