"""Same Vivado flow and boundary as the standard host wrapper. Use an independently locked shell."""
from shell import *
from verify import ROOT,period
from split import stage_candidate
LOCK='c75dfd00fc23ae91b8122b4c34d3713a14957fb34e6b483f3775eb829adaa254'
def implement(key,p):
    assert key=='guard' and p in (12,14)
    cycles=307
    src=P/'recheck/overlap'
    locked=src/'extra'/key
    assert sha(src/'EXTRA.sha256')=='a45d837a6ad89a470a02fa3c28c0e608f6b675f2e7347d59d3cbe809f18bbb0f'
    pairs.check_list(src,'EXTRA.sha256')
    assert sha(src/'LOCK.sha256')==LOCK
    pairs.check_list(src,'LOCK.sha256')
    pairs.check_list(locked,'inputs.sha256')
    ref=integration/'impl'
    orig=stage_candidate(key,cycles)/'design'
    h=mark(orig)
    assert sha(locked/'stream.bin')==sha(ref/'stream.bin')
    d=Path.cwd()/'impl'
    d.mkdir();(d/'rtl').mkdir()
    files=SOURCES+['synth.f','shell.sv','smoke.sv','stream.bin','impl.tcl','design.xdc']
    for f in files:
        a=src if f in ('shell.sv','smoke.sv') else locked if f=='stream.bin' else ref if f=='impl.tcl' else orig
        raw=(a/f).read_bytes()
        if f in ('design.xdc','impl.tcl'):
            assert raw.count(b'14.000')==1 and raw==(ref/f).read_bytes()
            raw=raw.replace(b'14.000',f'{p}.000'.encode())
        (d/f).write_bytes(raw)
    shutil.copyfile(locked/'nine.sha256',d/'nine.sha256')
    assert nine(h)==nine(pairs.check_list(d,'nine.sha256'))
    save(d,files,'inputs.sha256')
    print('LOCKED',key,cycles,nine(h),sha(d/'shell.sv'),LOCK)
    for strict in (0,1):
        args=['iverilog','-g2012','-s','smoke',f'-Psmoke.CYCLES={cycles}',f'-Psmoke.NS={p}',f'-Psmoke.STRICT={strict}',
            '-o',f'smoke{strict}.vvp','-f','synth.f','shell.sv','smoke.sv']
        run(d,args,f'smoke{strict}.compile')
        log=run(d,['vvp','-N',f'smoke{strict}.vvp'],f'smoke{strict}.log')
        lines=[l for l in log.splitlines() if l.startswith(('FRAME ','TAIL ','PASS '))]
        old=[l for l in (locked/f'smoke{strict}_{p}.log').read_text().splitlines() if l.startswith(('FRAME ','TAIL ','PASS '))]
        assert len(lines)==11 and [re.sub(r' NS=\d+ ',f' NS={p} ',l) for l in old]==lines
        assert f'PASS frames=5 II={2048+strict} ' in lines[-1] and f'writes=7680 reads=2560 NS={p} C={cycles} STRICT={strict}' in lines[-1]
        print(lines[-1])
    (d/'timeline').write_text(stamp()+'\n')
    msg=run(d,['vivado','-mode','batch','-source','impl.tcl'],'console.log')
    assert 'INTEGRATION_COMPLETE' in msg.splitlines() and 'PRE_OR_CLR_COUNT 0' in msg.splitlines()
    pairs.check_list(d,'inputs.sha256')
    pairs.check_list(d,'nine.sha256')
    save(d,['synth.dcp','route.dcp','result.dcp'],'checkpoints.sha256')
    with (d/'timeline').open('a') as f:f.write(stamp()+'\nexit 0\n')
    x=audit.timing(d/'reopen/route_timing.rpt')
    assert x==audit.timing(d/'reopen/extended.rpt')
    print('REOPEN',key,p,sha(d/'result.dcp'),x,'MET' if audit.met(x) else 'VIOLATED')
if __name__=='__main__':implement(sys.argv[1],int(sys.argv[2]))
