"""Independent check for failed post-route physical optimizations. No final STA."""
from ram_effects import D,values,load,ooc,nine,mark,sha,audit,csv,sys,P
def crash_row(run,threads):
    dst=D/run/'ram_xor'
    root=dst/'ooc'
    inp=load(root/'inputs.json')
    assert inp.get('threads',4)==threads
    for f in ooc.REF.glob('*.tcl'):
        b=f.read_bytes()
        if f.name=='ooc.tcl' and threads==1:b=b.replace(b'general.maxThreads 4',b'general.maxThreads 1')
        assert b==(dst/'design/vivado'/f.name).read_bytes()
        assert inp['tcl'][f.name]==sha(dst/'design/vivado'/f.name)
    m=mark(dst/'design')
    assert m==load(dst/'smoke/pass.json')['sha256']
    assert 'Abnormal program termination (11)' in audit.txt(root/'console.log')
    assert not (root/'result.dcp').exists() and not (root/'reopen').exists()
    faults=list(root.glob('hs_err_pid*.log'));assert len(faults)==1
    log=audit.txt(faults[0])
    assert all(x in log for x in ('Segmentation fault','HDLHInstTerm::getInstanceLH','HAPSRouteMgr::route','HAPSPathLenReduct::optimizeSingleNet','PhysOptDesignTclTask::phys_opt_design'))
    row=values('ram_xor',dst/'design',root)
    return dict(threads=threads,ns=14,scope='core',method='HAPSPathLenReduct',STA='NO_FINAL',valid_stage='route',**row,
        functional='results/ram_xor/full/pass.json',log=str(faults[0].relative_to(P)),sha256=sha(faults[0]))
def shell_row(key,run):
    from report import pairs,rel,t,fractional_shell
    root=D/run/'impl'
    design=D/'g309/guard309' if key=='guard309' else P/'recheck/split/guard'
    ref=P/'integration/impl'
    assert (root/'impl.tcl').read_bytes()==(ref/'impl.tcl').read_bytes().replace(b'14.000',b'11.500')
    assert (root/'design.xdc').read_bytes()==(ref/'design.xdc').read_bytes().replace(b'14.000',b'11.500')
    inputs=pairs.check_list(root,'inputs.sha256')
    assert inputs['shell.sv']==sha(ref/'shell.sv') and inputs['stream.bin']==sha(ref/'stream.bin')
    src=mark(design/'design')
    assert all(src[f]==inputs[f] for f in ooc.SOURCES+['synth.f'])
    assert t(root/'stream11.5.sv')==fractional_shell.monitor(False)
    n=2048+load(design/'config.json')['cycles']
    assert f'PASS 5 frames interval={n} cycles' in t(root/'stream11.5.log')
    stage=root/'route'
    cp=t(stage/'route_clocks.rpt')
    assert '11.500' in cp and '5.750' in cp
    assert 'No valid timing exceptions found.' in t(stage/'route_exceptions.rpt')
    assert 'Abnormal program termination (11)' in t(root/'console.log')
    assert not (root/'result.dcp').exists() and not (root/'reopen').exists()
    logs=list(root.glob('hs_err_pid*.log'))
    assert len(logs)==1
    stack=t(logs[0])
    assert all(v in stack for v in ['Segmentation fault','HAPSRouteMgr::route','HDLHInstTerm::getInstanceLH','PhysOptDesignTclTask::phys_opt_design'])
    method=next(m for m in ['HAPSPinSwap','HAPSPathLenReduct'] if m in stack)
    u=pairs.hw(stage)
    x=audit.timing(stage/'route_timing.rpt')
    path=audit.pathdata(stage/'route_paths_max.rpt')
    assert path['slack']==x['WNS']
    return dict(threads=4,ns=11.5,scope='shell',method=method,STA='NO_FINAL',valid_stage='route',
        name='guard307' if key=='guard' else key,LUT=u['luts'],logic=u['logic'],LUTRAM=u['ram'],SRL=u['srl'],
        FF=u['ff'],DSP=u['dsp'],Slice=u['slices'],WNS=x['WNS'],WHS=x['WHS'],setup_bad=x['setup_bad'],
        src=path['src'],dst=path['dst'],nine=nine(src),route_dcp=sha(root/'route.dcp'),path=rel(stage),
        functional=rel(root/'stream11.5.log'),log=rel(logs[0]),sha256=sha(logs[0]))
if __name__=='__main__':
    assert __debug__
    data=[crash_row('ram_xor14',4),crash_row('ram_xor1t14',1)]
    assert all(data[0][k]==data[1][k] for k in data[0] if k not in ['threads','route_dcp','path','log','sha256'])
    data.append(shell_row('guard309','guard309Shell115'))
    if 'Abnormal program termination (11)' in audit.txt(D/'guardShell115/impl/console.log'):
        data.append(shell_row('guard','guardShell115'))
    w=csv.DictWriter(sys.stdout,list(data[0]),lineterminator='\n')
    w.writeheader();w.writerows(data)
