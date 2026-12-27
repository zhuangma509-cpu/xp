"""Check the additional integrated rapid run against the two frozen runs."""
import sys, csv, io, json
from pathlib import Path
B=Path(__file__).resolve().parent
sys.path.insert(0,str(B.parent))
import compare as paired
sys.path.pop(0)
CAND=B.parents[1]/'results/rapid'
NEW=B/'impl'

def write_or_verify(name,text):
    file=B/name
    if '--verify' in sys.argv or file.exists():
        assert file.read_text()==text,name
    else:
        with file.open('x') as f:f.write(text)

def inputs():
    common=paired.sources()
    spec=json.loads((CAND/'config.json').read_text())
    check=spec['sha256']
    assert spec['first']==194 and spec['cycles']==320 and spec['recipe']['mode']=='wide_eq'
    assert len(check)==11 and check==json.loads((CAND/'ooc/inputs.json').read_text())['sha256']
    recorded=paired.check_list(NEW,'inputs.sha256')
    for k,v in check.items():assert recorded[k]==v==paired.sha(CAND/'design'/k),k
    for k,v in common.items():assert recorded[k]==v,k
    assert (NEW/'synth.f').read_bytes()==(paired.NEW/'synth.f').read_bytes()
    for fn in ['host.sv','smoke.sv','stream.sv']:
        assert (B/fn).read_text()==(B.parent/fn).read_text().replace('323','320').replace('197','194')
    for base in (paired.NEW,paired.OLD):
        assert (NEW/'reopen/active.xdc').read_bytes()==(base/'reopen/active.xdc').read_bytes()
    assert (NEW/'smoke.log').read_text().splitlines()[0]=='PASS teacher cycles=320 readback=512'
    assert int((NEW/'timeline').read_text().splitlines()[1].split()[1])>10485760
    return common

def main():
    assert __debug__
    common=inputs()
    output=[]
    compare=[]
    audit={'same_inputs':common}
    for name,run,log,cycles in [('sync350',paired.OLD, B.parent/'basevl',350),('guard6',paired.NEW,paired.NEW,323),('rapid',NEW,NEW,320)]:
        stages,audit[name]=paired.run(run)
        for stage,data in stages.items():output.append(dict(design=name,stage=stage,**data))
        stream=(log/'stream.log').read_text().splitlines()
        actual=[list(map(int,l.split()[1:])) for l in stream if l.startswith('FRAME ')]
        period=2048+cycles
        assert actual==[[j,4+j*period,1540+j*period,3+(j+1)*period,period] for j in range(5)]
        assert stream.count(f'PASS 5 frames interval={period} cycles')==1
        compare.append(dict(design=name,cycles=cycles,frame_cycles=period,**{k:stages['reopen'][k] for k in 'luts ff slices dsp wns whs wpws'.split()},timing_ok=audit[name]['timing_ok']))
        print(compare[-1])
    for path,rows in [('stages.csv',output),('comparison.csv',compare)]:
        f=io.StringIO()
        w=csv.DictWriter(f,fieldnames=rows[0],lineterminator='\n')
        w.writeheader();w.writerows(rows)
        if path=='stages.csv':assert f.getvalue().startswith((B.parent/path).read_text())
        write_or_verify(path,f.getvalue())
    write_or_verify('audit.json',json.dumps(audit,indent=2,sort_keys=True)+'\n')
    print('PASS report consistency audit. See timing_ok for constraint satisfaction.')
if __name__=='__main__':main()
