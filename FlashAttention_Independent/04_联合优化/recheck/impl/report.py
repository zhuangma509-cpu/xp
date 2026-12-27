"""Read only audit. stdout is CSV for recheck/impl/impl.csv. All paths relative to 04."""
from pathlib import Path
import csv, re, json, hashlib, sys, os
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D.parents[1]/'control'))
from verify import P, SOURCES, bench, load, mark, nine, sha, audit, ooc, period
from shell import pairs
import half_ns, fractional_shell
t=audit.txt
def rel(f):return str(f.relative_to(P))
def summary(key,p,root,old=False,shell=False):
    split=key in ('fast','guard','exact')
    src=(P/'recheck/split' if split else P/'results')/key
    if key=='guard309':src=D/'g309/guard309'
    cfg=load(src/'config.json')
    h=mark(src/'design')
    assert cfg['sha256']==h
    if shell:
        d=root
        design=d
        inputs=pairs.check_list(d,'inputs.sha256')
        assert all(inputs[n]==h[n] for n in SOURCES+['synth.f'])
        assert pairs.check_list(d,'checkpoints.sha256')['result.dcp']==sha(d/'result.dcp')
        overlay=(d/'nine.sha256').is_file()
        shell_source=P/('recheck/overlap/shell.sv' if overlay else 'integration/impl/shell.sv')
        assert sha(d/'shell.sv')==sha(shell_source)
        assert t(d/'impl.tcl')==t(P/'integration/impl/impl.tcl').replace('14.000',f'{p:.3f}')
        assert 'flash_attention_top #(.EXP_MODE(1)) dut(' in t(d/'shell.sv')
        assert t(d/'reopen/active.xdc')==t(P/'integration/impl/reopen/active.xdc').replace('14.000',f'{p:.3f}')
        assert 'INTEGRATION_COMPLETE' in t(d/'console.log').splitlines()
        assert 'PRE_OR_CLR_COUNT 0' in t(d/'console.log').splitlines()
        ext=d/'reopen/extended.rpt'
        if overlay:
            assert nine(h)==nine(pairs.check_list(d,'nine.sha256'))
            assert sha(d/'shell.sv')=='1e4fd89260b400597f77f3d3d7f6c02f3eac9d7837790b84a490bf408c04b86f'
            if p==11.5:assert t(d/'smoke.sv')==fractional_shell.monitor(True)
            else:assert sha(d/'smoke.sv')==sha(P/'recheck/overlap/smoke.sv')
            pulse='PS=11500' if p==11.5 else f'NS={p}'
            assert sha(d/'stream.bin')==sha(P/'integration/impl/stream.bin')
            n=2048
            for strict in (0,1):
                check=t(d/f'smoke{strict}.log')
                assert check.count(f'PASS frames=5 II={n+strict} ')==1 and f'writes=7680 reads=2560 {pulse} C={cfg["cycles"]} STRICT={strict}' in check
            func='|'.join(rel(d/f'smoke{q}.log') for q in (0,1))
            spec='重叠主机，5帧，STRICT=0/1 间隔2048/2049'
        else:
            stream=d/('stream.log' if old else f'stream{p}.log')
            if p==11.5:assert t(d/'stream11.5.sv')==fractional_shell.monitor(False)
            n=2048+cfg['cycles']
            assert t(stream).count(f'PASS 5 frames interval={n} cycles')==1
            if not old:assert f'RISING launch=+2ns read=-2ns/edge edges={5*n} output_words=2560' in t(stream)
            assert sha(d/'stream.bin')==sha(P/'integration/impl/stream.bin')
            func=rel(stream)
            spec='5帧旧流台，主机半拍仅作功能' if old else '5帧上升沿流台，主机+2/-2ns'
        pins=''
    else:
        d=root
        design=d.parent/'design'
        inputs=load(d/'inputs.json')
        assert all(sha(design/n)==h[n] for n in SOURCES+['synth.f'])
        for f in ooc.REF.glob('*.tcl'):
            ref=f.read_bytes()
            if f.name=='ooc.tcl':ref=ref.replace(b'14.000',f'{p:.3f}'.encode())
            if inputs.get('threads')==1 and f.name=='ooc.tcl':ref=ref.replace(b'general.maxThreads 4',b'general.maxThreads 1')
            assert (design/'vivado'/f.name).read_bytes()==ref
        if p==14:
            assert h==inputs['sha256'] and inputs['EXP_MODE']==1
            assert all(sha(design/'vivado'/f)==v for f,v in inputs['tcl'].items())
        else:
            assert h==inputs['original'] and inputs['period']==p
            assert all(sha(design/f)==v for f,v in inputs['changes'].items())
        assert 'COMPLETE reports only.' in t(d/'console.log')
        if p==11.5:
            half_ns.check(key,d)
            assert inputs['reference12']==sha(half_ns.reference(key)/'fresh12/ooc/result.dcp')
        else:period.check(d/'p14/active.xdc',d/'p14/checks.rpt',p)
        ext=d/'p14/extended.rpt'
        table=list(csv.DictReader((d/'direct.tsv').open(),delimiter='\t'))
        assert len(t(d/'cascade.tsv').splitlines())==1
        assert len({r['name'] for r in table})==64 and len(table)==len({(r['name'],r['bus'],r['bit']) for r in table})==3072
        sl=[]
        for r in table:
            assert r['a_input']==r['b_input']=='DIRECT'
            if int(r['bit'])>=16:
                assert r['net_type']=='GROUND'
                continue
            for side in ('min','max'):
                assert r[side+'_end']==r['name']+'/'+r['bus']+'['+r['bit']+']'
                sl.append(float(r[side+'_slack']))
        assert len(sl)==4096
        pins=min(sl)
        evidence=[]
        for test in ('smoke','full','teacher'):
            f=src/test/'pass.json'
            if f.is_file():
                z=load(f)
                assert z['sha256']==h and z['last']==cfg['cycles']
                evidence.append(rel(f))
        if key in ('curve','small4'):
            cold=D/(key+'Cold')/key/'teacher/pass.json'
            assert load(cold)['sha256']==h
            evidence.append(rel(cold))
        if key=='ram_flat':
            r=D/'flatRegression/ram_flat/full/pass.json'
            assert load(r)['sha256']==h
            evidence.append(rel(r))
        if key=='guard309':
            check=D/'g309check/same_words.json'
            proof=D/'g309beforeAfter/guard309/same_words.json'
            assert load(check)['nine']==load(proof)['nine']==nine(h)
            assert load(check)['exact_plan_hash']=='2e0e07d7891a553d60f74b4abce53ebfdd916c1ee14381cc7d7da21cad6e550e'
            assert load(check)['teacher_hash']==load(proof)['teacher_hash']==sha(src/'teacher/actual.u16be')
            assert load(proof)['full']==686592 and load(proof)['teacher']==631296
            assert load(proof.parent/'config.json')['sha256']==h
            assert sha(proof.parent/'retime.diff')==sha(src/'retime.diff')
            assert t(proof.parents[1]/'driver.log').endswith('FINISHED\n')
            evidence.append(rel(proof))
            evidence.extend([rel(check),rel(D/'g309negative/negative.json')])
        if key=='vdic':
            assert h==mark(P/'physical/designs/vdic')
            assert re.search('(?m)^PASS vdic complete=1363 aborted=94 words=697856 ',t(P/'physical/full.log'))
            evidence.append('physical/full.log')
        assert evidence
        func='|'.join(evidence)
        spec='同源RTL，DCP单独计'
        n=''
    assert (design/'design.xdc').read_bytes()==(ooc.B/'design.xdc').read_bytes().replace(b'14.000',f'{p:.3f}'.encode())
    log=t(d/'console.log')
    assert not re.search('(?m)^(ERROR|CRITICAL WARNING):',log)
    for s in ('synth','opt','place','route','physopt','reopen'):
        stage=d/s
        assert re.search(rf'(?m)^clk +{re.escape(f"{p:.3f}")} +', t(stage/'route_clocks.rpt'))
        assert 'No valid timing exceptions found.' in t(stage/'route_exceptions.rpt')
        c=dict(re.findall(r'checking (\w+) \((\d+)\)',t(stage/'route_check.rpt')))
        assert len(c)>=12 and set(c.values())=={'0'}
        x=audit.timing(stage/'route_timing.rpt')
        assert 'Vivado v.2025.2 (lin64) Build 6299465' in t(stage/'route_util_hier.rpt') and 'xc7a35tcpg236-1' in t(stage/'route_util_hier.rpt')
        if s in ('route','physopt','reopen'):
            r=t(stage/'route_status.rpt')
            total,routed,bad=[int(re.search('of '+k+r'\.+ *: *(\d+)',r).group(1)) for k in ('routable nets','fully routed nets','nets with routing errors')]
            assert total==routed>0 and bad==0
        if s=='physopt':
            q=x
            u=pairs.hw(stage) if shell else audit.usage(stage/'route_util_hier.rpt')
    assert q==x==audit.timing(ext)
    assert re.search('Enable Preset / Clear Arcs +: +Yes',t(ext))
    assert u==(pairs.hw(stage) if shell else audit.usage(stage/'route_util_hier.rpt'))
    drc=t(stage/('route_drc.rpt' if shell else 'expanded_drc.rpt'))
    assert not re.search(r'(?i)\|\s*(critical warning|error)\s*\|',drc)
    count=int(re.search(r'Checks found:\s*(\d+)',drc)[1])
    path=audit.pathdata(stage/'route_paths_max.rpt')
    assert x['WNS']==path['slack'] and x['WHS']==audit.pathdata(stage/'route_paths_min.rpt')['slack']
    columns='luts ff dsp ram srl array_dsp bram36 bram18' if shell else 'LUT FF DSP LUTRAM SRL array_dsp RAMB36 RAMB18'
    lut,ff,dsp,ram,srl,arr,b36,b18=[u[k] for k in columns.split()]
    assert arr==64 and b36==b18==0
    slices=int(re.search(r'(?m)^\|\s*Slice\s*\|\s*(\d+)',t(stage/'route_util.rpt'))[1])
    paths=list(pairs.paths(stage,'max'))
    groups=dict(div=0,host=0,sram=0,banks=0,sm=0,array=0,other=0)
    for row in paths:
        dest=row['destination']
        tag=('host' if row['group']=='host' else 'banks' if row['group']=='bank' else
             'sram' if dest.startswith('sram_') else 'div' if '.unit/' in dest else
             'sm' if '/sm/' in dest else 'array' if '/array/' in dest else 'other')
        groups[tag]+=1
    assert sum(groups.values())==50
    hr=pairs.rows(stage/'route_util_hier.rpt')
    def lut_count(key):return sum(int(r[2]) for r in hr if r[0]==key and r[2].isdigit())
    hier=dict(div_LUT=sum(int(r[2]) for r in hr if r[0].endswith('].unit')),
              sm_LUT=lut_count('sm'),array_LUT=lut_count('array'))
    assert all(hier.values())
    return dict(key=key,scope=('overlap' if overlay else 'shell') if shell else 'core',run='archive' if old else 'new',ns=p,
      candidate=key+str(cfg['cycles']) if split else key,threads=inputs.get('threads',4),
      cycles=cfg['cycles'],frame_II=n,STA='PASS' if audit.met(x) and (shell or pins>=0) else 'FAIL',
      **x,LUT=lut,FF=ff,DSP=dsp,Slice=slices,LUTRAM=ram,SRL=srl,BRAM=0,array_dsp=arr,
      DRC=count,route_nets=routed,min_DSP_slack=pins,src=path['src'],dst=path['dst'],
      logic_ns=path['logic_ns'],net_ns=path['net_ns'],**hier,**{'max50_'+a:b for a,b in groups.items()},
      nine=nine(h),result_dcp=sha(d/'result.dcp'),dcp_dir=rel(d),XDC=rel(stage/'active.xdc'),
      functional=func,limit=spec+'，仅OOC，存在未定位分区端口，无板测')
def rows():
    for key in ('rapid','guard6'):
        yield summary(key,14,P/'results'/key/'ooc',old=True)
        yield summary(key,14,P/'integration'/('rapid/impl' if key=='rapid' else 'impl'),old=True,shell=True)
    for key in ('eco','exact320'):yield summary(key,14,P/'results'/key/'ooc',old=True)
    yield summary('guard6',12,P/'results/guard6/fresh12/ooc',old=True)
    for d in sorted(D.glob('*/driver.log')):
        if not t(d).endswith('FINISHED\n'):continue
        args=t(d).splitlines()[1].split()
        if args[3] not in ('verify.py','split.py','shell.py','legacy.py','flat_ooc.py','recover.py','overlap.py','overlap_guard.py','g309_ooc.py','half_ns.py','fractional_shell.py') or args[5]=='teacher':continue
        key=args[4]
        p=11.5 if args[3] in ('half_ns.py','fractional_shell.py') else int(args[6] if args[3]=='split.py' else args[5])
        shell=args[3] in ('shell.py','overlap.py','overlap_guard.py','fractional_shell.py')
        root=d.parent/'impl' if shell else d.parent/key/('ooc' if p==14 else f'fresh{p}/ooc')
        row=summary(key,p,root,shell=shell)
        if d.parent.name=='fastOverlapReplay14':
            row['run']='replay'
            assert 'outer_exit 0' in t(D/'outer127/replay.log').splitlines()
        yield row
if __name__=='__main__':
    assert __debug__
    data=list(rows())
    w=csv.DictWriter(sys.stdout,list(data[0]),lineterminator='\n')
    w.writeheader();w.writerows(data)
