"""11.5 ns eight-bank top. Use integer ps in the monitors to avoid truncating half cycles."""
from shell import *
from verify import ROOT
from half_ns import reference
def monitor(overlap):
    src=(P/'recheck/overlap/smoke.sv' if overlap else P/'signoff/stream.sv')
    text=src.read_text()
    changes=[('1ns/1ps','1ps/1ps',1),('#2;','#2000;',2)]
    if overlap:
        changes += [('NS=12','PS=11500',1),('NS/2+2','PS/2+2000',1),('NS/2-2','PS/2-2000',1),
                    ('NS-4','PS-4000',1),('NS','PS',7)]
    else:
        changes += [('#7 clk','#5750 clk',1),('%14!=9','%11500!=7750',1),('%14!=7','%11500!=5750',1),
                    ('%14!=5','%11500!=3750',1),('#10;','#7500;',1)]
    for a,b,n in changes:
        assert text.count(a)==n,(a,n,text.count(a))
        text=text.replace(a,b)
    return text
def main(key):
    assert Path.cwd().parent==ROOT and sys.argv[2]=='11.5'
    overlap=key=='guard6'
    ref=integration/'impl'
    if overlap:
        orig=restore(key)
        prior=ROOT/'guard6Overlap12/impl'
        assert pairs.check_list(prior,'inputs.sha256')['shell.sv']=='1e4fd89260b400597f77f3d3d7f6c02f3eac9d7837790b84a490bf408c04b86f'
        assert sha(prior/'smoke.sv')==sha(P/'recheck/overlap/smoke.sv')
        assert audit.met(audit.timing(prior/'reopen/route_timing.rpt'))
    else:
        orig=reference(key)/'design'
        prior=ref
        core=ROOT/('guard309_115' if key=='guard309' else 'guard_115')/key/'fresh11.5/ooc'
        assert audit.txt(core.parents[2]/'driver.log').endswith('FINISHED\n')
        assert audit.met(audit.timing(core/'reopen/route_timing.rpt'))
        assert load(core/'inputs.json')['original']==mark(orig)
        print('SIBLING_CORE',sha(core/'result.dcp'))
    m=mark(orig); cfg=load(orig.parent/'config.json')
    assert cfg['sha256']==m
    cycles=cfg['cycles']
    assert cycles==dict(guard6=323,guard309=309,guard=307)[key]
    d=Path.cwd()/'impl';d.mkdir();(d/'rtl').mkdir()
    names=SOURCES+['synth.f','design.xdc','impl.tcl','shell.sv','stream.bin']
    for f in names:
        a=prior if f in ('shell.sv','stream.bin') else ref if f=='impl.tcl' else orig
        raw=(a/f).read_bytes()
        if f in ('design.xdc','impl.tcl'):
            assert raw.count(b'14.000')==1 and raw==(ref/f).read_bytes()
            raw=raw.replace(b'14.000',b'11.500')
        (d/f).write_bytes(raw)
    assert sha(d/'stream.bin')==sha(ref/'stream.bin')==load(ref/'stream.json')['raw']
    assert 'flash_attention_top #(.EXP_MODE(1)) dut(' in (d/'shell.sv').read_text()
    name='smoke.sv' if overlap else 'stream11.5.sv'
    names.append(name)
    (d/name).write_text(monitor(overlap))
    print('SOURCE',key,nine(m),sha(d/'shell.sv'),sha(d/name),cycles)
    if overlap:
        shutil.copyfile(prior/'nine.sha256',d/'nine.sha256')
        assert nine(m)==nine(pairs.check_list(d,'nine.sha256'))
        for strict in (0,1):
            file=f'smoke{strict}'
            run(d,['iverilog','-g2012','-s','smoke',f'-Psmoke.CYCLES={cycles}',f'-Psmoke.STRICT={strict}','-o',file+'.vvp','-f','synth.f','shell.sv',name],file+'.compile')
            text=run(d,['vvp','-N',file+'.vvp'],file+'.log')
            rows=lambda s:[x for x in s.splitlines() if x.startswith(('FRAME ','TAIL ','PASS '))]
            assert rows(text)==rows(audit.txt(prior/(file+'.log')).replace(' NS=12 ',' PS=11500 ')) and len(rows(text))==11
            print(rows(text)[-1])
    else:
        run(d,['iverilog','-g2012','-s','stream',f'-Pstream.CYCLES={cycles}','-o','stream11.5.vvp','-f','synth.f','shell.sv',name],'stream11.5.compile')
        lines=run(d,['vvp','-N','stream11.5.vvp'],'stream11.5.log').splitlines()
        n=cycles+2048
        assert [l for l in lines if l.startswith('FRAME ')]==[f'FRAME {j} {4+j*n} {1540+j*n} {3+(j+1)*n} {n}' for j in range(5)]
        assert lines.count(f'PASS 5 frames interval={n} cycles')==1
        assert lines.count(f'RISING launch=+2ns read=-2ns/edge edges={5*n} output_words=2560')==1
        print('STREAM_PS',key,11500,n,sha(d/'stream.bin'),load(ref/'stream.json')['ids'],'2560 words')
    save(d,names,'inputs.sha256')
    assert nine(pairs.check_list(d,'inputs.sha256'))==nine(m)
    (d/'timeline').write_text(stamp()+'\n')
    msg=run(d,['vivado','-mode','batch','-source','impl.tcl'],'console.log')
    assert 'INTEGRATION_COMPLETE' in msg.splitlines() and 'PRE_OR_CLR_COUNT 0' in msg.splitlines()
    pairs.check_list(d,'inputs.sha256')
    save(d,['synth.dcp','route.dcp','result.dcp'],'checkpoints.sha256')
    with (d/'timeline').open('a') as f:f.write(stamp()+'\nexit 0\n')
    x=audit.timing(d/'reopen/route_timing.rpt')
    assert x==audit.timing(d/'reopen/extended.rpt')
    print('REOPEN',key,11.5,sha(d/'result.dcp'),x,'MET' if audit.met(x) else 'VIOLATED')
if __name__=='__main__':main(sys.argv[1])
