"""Read only the designated development experiments. Recalculate outcomes from their raw logs.
Use --live while workers run. With --write, the destination must be a new directory inside verification.
"""
from pathlib import Path
from decimal import Decimal
from collections import Counter
from functools import lru_cache
import os,sys,re,json,hashlib,shlex,ast,csv,argparse
HERE=Path(__file__).resolve().parent
N=HERE.parent
PHY=N.parent/'physical'
F=N/'fixtures'
R=N/'recovery'
SR=R/'replay'
assert __debug__
def read(p):return json.loads(p.read_text())
def lines(p):return p.read_text(errors='replace').splitlines()
def rows(p):return [l.lower().split() for l in lines(p)]
def rel(p):return os.path.relpath(p,N)
def to_json(x):return json.dumps(x,ensure_ascii=False,sort_keys=True,indent=2)+'\n'
def out_csv(path,records):
    keys=list(dict.fromkeys(k for d in records for k in d))
    with path.open('x',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=keys,lineterminator='\n')
        w.writeheader()
        for row in records:w.writerow(row)
def plan():
    src=ast.parse((N/'queue_native.py').read_text())
    v={t.targets[0].id:t.value for t in src.body if isinstance(t,ast.Assign)}
    points=ast.literal_eval(v['P'].func.value).split()
    primary=ast.literal_eval(v['primary']);other=ast.literal_eval(v['cross'])
    assert primary==['slow_max','fast_min'] and other==['fast_max','slow_min']
    assert points[0]=='guard307_bare_11p5' and set(points)=={j['point'] for j in read(PHY/'plan.json')['jobs'] if j['round']=='r1'} and len(points)==15
    return points,primary,other
P,PRIMARY,CROSS=plan()
J={j['point']:j for j in read(PHY/'plan.json')['jobs'] if j['round']=='r1'}
def path_config(tag):
    letter=(N/(tag+'.claim'))
    if letter.exists():
        try:
            role,kind,pid,when=letter.read_text().split()
            return kind,'RUNNING' if Path('/proc',pid).exists() else 'INTERRUPTED'
        except (FileNotFoundError,ValueError):pass
    return None,None
def resolve(tag,mode):
    a=F/tag/mode;b=SR/tag/mode
    if (b/'result.json').exists():
        assert not (a/'result.json').exists()
        return b,read(b/'result.json')['status']
    if (a/'result.json').exists():return a,read(a/'result.json')['status']
    claim,s=path_config(tag)
    if mode==claim:return a,s
    if (b.parent/(mode+'.returned')).exists():return b,'INCOMPLETE'
    if (b.parent/(mode+'.launched')).exists():return b,'ISOLATED_LAUNCHED'
    if a.exists() and list(R.glob(f'{tag}.{mode}.*.stale')):return a,'OOM_AWAITING_REPLAY'
    if a.exists():return a,'INTERRUPTED'
    return a,'PENDING'
def cells(tag):
    modes={}
    for mode in ['rtl','func',*PRIMARY,*CROSS]:
        p,s=resolve(tag,mode)
        if mode in CROSS and s=='PENDING' and tag!=P[0]:
            if any(modes[k][1]=='FAIL' for k in PRIMARY):s='SKIPPED_AFTER_FAILURE'
            elif any(modes[k][1]!='SAMPLES_PASS_ONLY' for k in PRIMARY):s='UNDECIDED'
        modes[mode]=(p,s)
    return modes
def live():
    counts=Counter()
    for tag in P:
        modes=cells(tag)
        print(tag,' '.join(f'{m}={s}' for m,(p,s) in modes.items() if not s.startswith('SKIPPED')))
        counts.update(s for m,(p,s) in modes.items() if m in PRIMARY+CROSS)
    print('Timing:',dict(counts),'Historical OOM records:',len(list(R.glob('*.stale'))))
@lru_cache(maxsize=None)
def sha(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        while True:
            b=f.read(1<<20)
            if not b:break
            h.update(b)
    return h.hexdigest()
def digest(p):return sha(p.resolve())
covered=set()
def pin(p):covered.add(p.resolve());return digest(p)
ledger=Counter()
def verify_list(p):
    pin(p)
    for l in lines(p):
        h,name=l.split('  ',1)
        f=((N if p.parent in {N/'dispatch',R} else p.parent)/name)
        if not f.is_file() or pin(f)!=h: raise ValueError((p,name))
        ledger[p.name]+=1
def cmds(p):return [shlex.split(l) for l in lines(p/'commands.txt') if l.startswith('/usr/bin/time')]
def command_tail(argv,exe):return argv[argv.index(exe):]
def check_command(d,tag,mode,c):
    p=N/'runs'/tag/'models'
    timing=mode in PRIMARY+CROSS
    cc=cmds(d)
    assert len(cc)==4
    assert len(re.findall(r'(?m)^# exit=0 seconds=',(d/'commands.txt').read_text()))==4
    assert command_tail(cc[0],'xvlog')[1]==str(p/('post_time.v' if timing else 'post_func.v'))
    assert command_tail(cc[0],'xvlog')[-1].endswith('/data/verilog/src/glbl.v')
    assert command_tail(cc[1],'xvlog')[:2]==['xvlog','--sv'] and cc[1][-1]=='bench.sv'
    assert command_tail(cc[3],'xsim')==['xsim','test','-runall']
    lib='simprims_ver' if timing else 'unisims_ver'
    opts=[]
    if timing:
        side,field=mode.split('_')
        sdf=p/('post_time.sdf' if side=='slow' else 'post_time_fast.sdf')
        assert digest(sdf)==c['sdf_sha256']
        opts=['-sdf'+field,'/check_course/dut='+str(sdf),'-transport_int_delays','-pulse_int_r','0','-pulse_r','0']
    assert command_tail(cc[2],'xelab')==['xelab','work.check_course','work.glbl','-L',lib,'-L','unimacro_ver','-L','secureip',*opts,'-s','test','-mt','4']
    e=(d/'elaborate.log').read_text()
    assert e.count('SDF backannotation was successful')==c['annotations']==int(timing)
    if timing:assert e.count(f'SDF backannotation was successful for SDF file "{sdf}", for root module "/check_course/dut".')==1
    assert 'Compiling module '+lib+'.' in e
    warnings=[]
    for lg in ['net_compile.log','compile.log','elaborate.log']:
        for row in lines(d/lg):
            assert not row.startswith(('ERROR:','CRITICAL WARNING:')),row
            if row.startswith(('WARNING:','Warning:')):warnings.append(row)
    return warnings
def selected(q,bare):
    if not bare:return q
    return q[:8]+([] if q[7]=='00' else [q[8],q[9 if q[6]=='1' else 10]])
def functional(tag,mode,d,c,r,ss):
    b=F/tag;bear='_bare_' in tag;x=read(b/'config.json')
    assert c['status']==('SAMPLES_PASS_ONLY' if mode in PRIMARY+CROSS else 'PASS') and r.count('FINISHED')==1 and not re.search('(?im)^(fatal|error|warning|critical warning):|timing violation|BOUNDARY_CHANGE',r)
    ref=rows(b/'rtl/samples.txt')
    assert len(ss)==len(ref)==c['boundaries'] and len(ss)%2==0
    assert rows(d/'output.mem')==rows(b/'expected.mem')
    raw=bytes.fromhex((d/'output.mem').read_text())
    assert len(raw)==2*c['words'] and hashlib.sha256(raw).hexdigest()==c['output_sha256']
    period=x['period_ps'];initial=168000+period//2+22*period
    for i,q in enumerate(ss):
        assert q[0]=='be'[i%2] and int(q[1])==initial+(i//2)*period-(0 if i%2 else 2000)
        assert selected(q,bear)==selected(ref[i],bear)
        assert not re.search('[xz]',''.join(selected(q,bear)[2:]))
        if i%2:assert selected(q,bear)[2:]==selected(ss[i-1],bear)[2:]
    complete=3 if J[tag]['core'] in ('B8','exact304') else 4
    assert c['words']==complete*512 and r.count(f'FINISHED completed={complete} aborted=1')==1
    if bear:
        a=rows(d/'bus.txt')
        assert a==rows(b/'expected_bus.txt') and len(a)==complete*256+126==c['bus_beats']
        plan=rows(b/'plan.txt')[1:]
        assert plan==[['0','0']]+([['147','0']] if complete==4 else [])+[['2','0'],['569','127'],['1232','0']]
        for i,(k,cut) in enumerate(plan):
            hits=[z for z in a if int(z[0])==i]
            assert all(z[1]==k for z in hits)
            limit=126 if cut=='127' else 192
            assert [int(z[2]) for z in hits if z[3]=='0']==list(range(2,limit+2))
            assert [int(z[2]) for z in hits if z[3]=='1']==([] if cut=='127' else x['writes'])
        return dict(completed=complete,aborts=1,beats=len(a),words=c['words'],boundaries=len(ss),output_sha256=c['output_sha256'])
    script=rows(b/'host.mem')
    host=read(b/'host.json')
    assert host['order']==[569,0,147,2,1232] and host['cut']==[127,0,0,0,0]
    assert len(script)*2==len(ss)
    for j,cmd in enumerate(script):
        v=int(cmd[6],16)
        assert ss[2*j][2:]==cmd[:6]+list(f'{v>>16:03b}')+[f'{v&65535:04x}']
    wr=sum(z[2:4]==['1','1'] for z in script);rd=sum(z[2:4]==['1','0'] for z in script)
    assert (wr,rd)==(7680,2048)
    launches=[j for j,k in enumerate(script) if k[1]=='1']
    assert launches==c['host']['launch_ticks'] and len(launches)==5
    assert all(j-i==c['host']['II'] for i,j in zip(launches[1:-1],launches[2:]))
    return dict(completed=4,aborts=1,host_writes=wr,host_reads=rd,II=c['host']['II'],words=c['words'],boundaries=len(ss),output_sha256=c['output_sha256'])
def arc(meta,port,sim,mode,period):
    spec=meta['direct_outputs'][port];t=spec['c_to_q_in_0p1ps']
    measured=[]
    for x,w,delta in re.findall(r'(?m)^'+port.upper()+r'_RISE (\d+) (\d+) (\d+)$',sim):
        assert (int(w)-int(delta)-168000-period//2)%period==0
        measured.append(int(delta))
    value=t[2 if mode.endswith('max') else 0] if t and spec['clock']=='clk' else None
    return dict(driver=spec['driver'],primitive=spec['primitive'],clock=spec['clock'],expected_ps=value/10 if value!=None else None,
         observed_ps=measured,match=(all(v*10==value for v in measured) if value!=None and measured else None))
def trace(tag,mode,d,c,sim,ss):
    period=int(J[tag]['ns']*1000)
    ref=rows(F/tag/'rtl/samples.txt')
    bare=J[tag]['scope']=='bare'
    assert len(ss)==c['boundaries']
    neg=re.findall(r'(?im)^(?:fatal:|error:|warning:|critical warning:|.*timing violation|.*BOUNDARY_CHANGE).*$',sim)
    assert neg==c['negative_lines']
    fixed=dict(first=None,normalized_differences=[],raw_count=len(ss),negative_lines=neg)
    for i,q in enumerate(ss):
        assert q[:2]==ref[i][:2]
        if selected(q,bare)!=selected(ref[i],bare):
            fixed['normalized_differences'].append(i)
            if fixed['first']==None:fixed['first']=i
    idx=fixed['first']
    delta=c.get('first_difference',{})
    assert idx==delta.get('index')
    if idx==None:return fixed
    base=(idx//2)*2;tick=idx//2
    actual=ss[base:base+2];expected=ref[base:base+2]
    assert actual==delta['actual_BE'] and expected==delta['rtl_BE']
    assert int(ss[idx][1])==delta['ps'] and int(expected[1][1])==delta['edge_ps']
    b,e=int(expected[0][1]),int(expected[1][1])
    assert e-b==2000 and e==(168000+period//2)+period*(tick+22)
    fixed.update(b_ps=b,e_ps=e,actual=actual,expected=expected,
        BE_agree=len(actual)==2 and selected(actual[0],bare)[2:]==selected(actual[1],bare)[2:])
    fatal=re.search(r'(?m)^Time: (\S+) (ps|ns|us) ',sim)
    if fatal:fixed['fatal_ps']=int(Decimal(fatal[1])*{'ps':1,'ns':1000,'us':1000000}[fatal[2]])
    if bare:
        cycle=(e-(168000+period//2+27*period))//period+1
        a=actual[0];g=expected[0]
        assert cycle==delta['first_frame_cycle']
        firstbus=c.get('first_bus_difference')
        if firstbus:
            aa=rows(d/'bus.txt');rr=rows(F/tag/'expected_bus.txt')
            j=next((n for n,(u,v) in enumerate(zip(aa,rr)) if u!=v),min(len(aa),len(rr)))
            assert firstbus==dict(index=j,got=aa[j] if j<len(aa) else None,expected=rr[j] if j<len(rr) else None)
            fixed.update(previous_beats=j,bus_missing=firstbus['got'] is None)
        reason='active_address_X' if a[7]=='ff' and re.search('[xz]',a[8]) else ('control_X' if re.search('[xz]',''.join(a[2:8])) else 'boundary_difference')
        fixed.update(cycle=cycle,reason=reason,ctrl_actual=''.join(a[4:7])+'/'+a[7],ctrl_expected=''.join(g[4:7])+'/'+g[7],
            addr_hex=a[8],expected_addr_hex=g[8],read_hex=a[10],expected_read_hex=g[10],
            idle_unknown_ps=next((int(v[1]) for v in ss if v[7]=='00' and re.search('[xz]',v[8])),None))
    else:
        q=actual[0];g=expected[0]
        host=read(F/tag/'host.json');cycle=tick-host['launch_ticks'][1]+1
        fixed.update(tick=tick,cycle=cycle,reason='host_read_not_accepted' if q[4:6]==['1','0'] and q[10]=='0' and g[10]=='1' else 'host_difference',
            ctrl_actual=''.join(q[8:11]),ctrl_expected=''.join(g[8:11]),addr_hex=q[6],expected_addr_hex=g[6],read_hex=q[11],expected_read_hex=g[11],
            previous_host_reads=sum(u[4:6]==['1','0'] and u[10]=='1' for u in ss[:base:2]))
    return fixed
def collect_models(tag,verify):
    job=J[tag]
    assert job['round']=='r1' and job['threads']==4 and job['designated']
    dcp=PHY/job['dcp']
    done=read(dcp.parent/'done.json')
    assert done['completed'] and done['rc']==0 and done['final_sha256']==pin(dcp)
    folder=N/'runs'/tag
    if not (folder/'audit/annotations.json').is_file():return None,None,[]
    for d in (folder,folder/'audit'):
        if verify:
            for manifest in ('inputs.sha256','evidence.sha256'):verify_list(d/manifest)
    meta=read(folder/'export.json');a=read(folder/'audit/annotations.json')
    assert meta['job']==job and meta['dcp_sha256']==done['final_sha256']
    assert meta['nine_sha256']==read(F/tag/'config.json')['nine_sources']
    assert meta['reopen_xdc_sha256']==pin(dcp.parent/'reopen/active.xdc')
    assert (folder/'audit.done').read_text().strip()=='0'
    assert meta['models']['post_time.v']==a['netlist']
    if verify:
        for f,h in meta['models'].items():assert pin(folder/'models'/f)==h
    summary=[]
    for side in ('slow','fast'):
        s=a[side]
        fp=folder/'models'/('post_time.sdf' if side=='slow' else 'post_time_fast.sdf')
        assert s['sha256']==meta['models'][fp.name]
        if verify:
            raw=fp.read_bytes()
            assert raw.count(b'(')-raw.count(b')')==s['unclosed']
            for k in ('CELL','IOPATH','INTERCONNECT','SETUPHOLD','RECREM','PERIOD','WIDTH'):
                assert raw.count(('('+k+' ').encode())==s[k],(tag,k)
            assert b'(TIMESCALE 1ps)' in raw
            del raw
        r=s['register'];h=s['FF_clock_record_histogram'];sites=s['FF_sites'];array=s['array']
        ff=r['fdre']+r['fdse']+r['async_count']
        assert ff==sum(h.values())==sites['matched']==sites['placed_rows']
        missing=h.get('0 PERIOD 0 WIDTH 6 SETUPHOLD',0)
        listed=h.get('1 PERIOD 2 WIDTH 6 SETUPHOLD',0)
        assert missing+listed==ff and r['all_ff_cq']==ff
        summary.append(dict(point=tag,side=side,DCP=done['final_sha256'],netlist=a['netlist'],sdf_sha256=s['sha256'],time_unit='ps',
            syntax=s['syntax'],unclosed=s['unclosed'],blocks=s['open_blocks'],leaf_cells=a['leaf_cells'],clock_loads=a['top_clock_loads'],
            inputs_excl_clk=a['other_input_loads'],output_pins=a['top_outputs'],internal=a['internal_wires'],interconnect=s['INTERCONNECT'],
            netlist_extra=s['netlist_extra'],netlist_absent=s['netlist_absent'],source_errors=s['source_differences'],iopath=s['IOPATH'],
            setuphold=s['SETUPHOLD'],recrem=s['RECREM'],pathpulse=s['pathpulse'],period=s['PERIOD'],width=s['WIDTH'],FF=ff,FF_CQ=r['all_ff_cq'],
            FF_data_ctrl_missing=s['FF_data_and_control']['missing'],ff_clock_listed=listed,ff_clock_unlisted=missing,
            ff_unlisted_same_site_record=sites['FF_omitted_but_same_site_has_record'],ff_unlisted_no_site_record=missing-sites['FF_omitted_but_same_site_has_record'],
            FF_occupied_sites=sites['locations'],FF_sites_wo_record=sites['records_per_occupied_site'].get('0',0),
            array_dsps=array['dsps'],AB=array['AB_low_pins'],missing_wire_AB=array['missing_wires'],missing_check_AB=array['missing_both_edges'],
            runtime_coverage=a['dynamic_arc_coverage'],source=rel(fp)))
    return meta,a,summary
def stripped(record):
    return {k:v for k,v in record.items() if not isinstance(v,(list,dict,tuple))}
def collect(verify):
    for f in ['freeze_bare.sha256','freeze_shell.sha256','dispatch/checked.sha256','dispatch/handoff.sha256','dispatch/files.sha256',
              'recovery/record.sha256','recovery/v1.sha256','recovery/baseline_selected.sha256','recovery/initial_B8.sha256','libraries.sha256']:
        if verify:verify_list(N/f)
    assert len(J)==15
    covered.add((PHY/'plan.json').resolve())
    points=[];attempts=[];sdf=[];evidence={};commands=[]
    for tag in P:
        res=cells(tag)
        meta,a,items=collect_models(tag,verify)
        sdf+=items
        scope=J[tag]['scope'];period=int(J[tag]['ns']*1000)
        pt=dict(point=tag,core=J[tag]['core'],scope=scope,period_ps=period,
            designated_DCP=read((PHY/J[tag]['dcp']).parent/'done.json')['final_sha256'],dynamic_arcs=(a['dynamic_arc_coverage'] if a else 'UNVERIFIED'))
        points.append(pt)
        if meta:
            pt.update(nine_sha256=meta['nine_sha256'],func_net=meta['models']['post_func.v'],time_net=a['netlist'],
                slow_sdf=a['slow']['sha256'],fast_sdf=a['fast']['sha256'],source=rel(N/'runs'/tag/'export.json'))
            commands.append(dict(point=tag,mode='export',path=rel(N/'runs'/tag/'commands.txt'),commands='\n'.join(shlex.join(l) for l in cmds(N/'runs'/tag))))
        evidence[tag]={}
        if verify:
            for mf in ('inputs.sha256','identity.sha256'):verify_list(F/tag/mf)
        for mode,(folder,status) in res.items():
            pt[mode]=status
            timing=mode in PRIMARY+CROSS
            prior=F/tag/mode
            row=dict(point=tag,mode=mode,status=status,location=rel(folder),source='isolated' if folder.is_relative_to(SR) else 'ordinary',
                 period_ps=period,scope=scope,designated_DCP=pt['designated_DCP'])
            stale=list(R.glob(f'{tag}.{mode}.*.stale'))
            if stale:
                assert len(stale)==1 and prior.exists() and not (prior/'result.json').exists()
                pin(stale[0])
                verify_list(prior/'inputs.sha256')
                assert not (prior/'simulate.log').exists()
                assert 'SDF backannotation was successful' in (prior/'elaborate.log').read_text()
                if tag=='B8_bare_14':
                    assert 'CONSTRAINT_MEMCG' in (R/'kernel_oom.log').read_text() and 'limit 9437184kB' in (R/'kernel_oom.log').read_text()
                attempts.append(dict(row,status='ENVIRONMENT_OOM',location=rel(prior),source='ordinary',xsim_rc='not_started',annotations=1))
                commands.append(dict(point=tag,mode=mode+'_OOM',path=rel(prior/'commands.txt'),commands='\n'.join(shlex.join(l) for l in cmds(prior))))
            attempts.append(row)
            if status not in ('PASS','FAIL','SAMPLES_PASS_ONLY'):continue
            if verify:
                for f in ('inputs.sha256','evidence.sha256'):verify_list(folder/f)
            c=read(folder/'result.json')
            assert c['tag']==tag and c['mode']==mode and c['status']==status
            if folder.is_relative_to(SR):
                for suffix in ['inputs.json','audit.json','launched','returned','log']:pin(folder.parent/(mode+'.'+suffix))
                app=read(folder.parent/(mode+'.audit.json'))
                assert app['status']==status
                info=read(folder.parent/(mode+'.inputs.json'))
                assert info['memory_max']==14*1024**3 and info['swap_max']==0
                assert info['models']==meta['models'] and info['dcp_sha256']==meta['dcp_sha256']
                for f,h in info['files'].items():assert pin(folder.parent/f)==pin(F/tag/f)==h
                assert info['prior_oom']==bool(stale)
                row.update(isolated_peak_bytes=app['peak_bytes'],isolated_memory_events=' | '.join(app['memory_events']))
                if stale:
                    assert app['identical_input_hashes'] and app['identical_command_prefix']
                    assert cmds(folder)[:len(cmds(prior))]==cmds(prior)
            if not (folder/'simulate.log').exists():
                row['evidence']='NO_SIMULATION'
                continue
            sim=(folder/'simulate.log').read_text(errors='replace')
            ss=rows(folder/'samples.txt')
            assert sim.count(f'CLOCK period_ps={period} start_ps=168000')==1
            launches=[int(l.split()[-1]) for l in sim.splitlines() if l.startswith('START ')]
            assert launches and launches==[int(q[1])-period+2000 for q in ss if q[0]=='e' and q[3]=='1']
            assert ss[0][:3]==['b',str(168000+period//2+22*period-2000),'1']
            row.update(start_events=len(launches),first_launch_ps=launches[0],first_sample_ps=ss[0][1])
            if mode!='rtl':
                assert meta and c['dcp_sha256']==meta['dcp_sha256']
                assert 'SW Build 6299465' in sim and 'Time resolution is 1 ps' in sim
                warn=check_command(folder,tag,mode,c)
                row.update(xsim_rc=0,annotations=c['annotations'],compile_elab_warnings=len(warn),
                    unclassified_warnings=sum('[XSIM 43-3431]' not in w for w in warn),sim_warnings=c['warning_count'],
                    peak_xelab_KiB=c['elaborate_rss_KiB'])
            commands.append(dict(point=tag,mode=mode,path=rel(folder/'commands.txt'),commands='\n'.join(shlex.join(l) for l in cmds(folder))))
            row.update(start=c['start'],end=c['end'],boundaries=len(ss),words=c['words'],number_negatives=c['negative_count'])
            if status in ('PASS','SAMPLES_PASS_ONLY'):
                f=functional(tag,mode,folder,c,sim,ss)
                row.update(f)
                if mode=='func':pt.update(f)
            if not timing:continue
            side,field=mode.split('_')
            assert c['sdf_field']==field
            t=trace(tag,mode,folder,c,sim,ss)
            t['busy']=arc(a[side],'busy',sim,mode,period)
            t['done']=arc(a[side],'done',sim,mode,period)
            t.update(location=rel(folder),mode=mode,source=row['source'],status=status,sdf_sha256=c['sdf_sha256'])
            evidence[tag][mode]=t
            row.update(stripped(t),fatal=' | '.join(t['negative_lines']),busy_arc_ps=t['busy']['expected_ps'],
                busy_observed_ps='|'.join(map(str,t['busy']['observed_ps'])),busy_matches=t['busy']['match'],
                done_arc_ps=t['done']['expected_ps'],done_observed_ps='|'.join(map(str,t['done']['observed_ps'])),done_matches=t['done']['match'])
            pt[mode+'_first_ps']=t.get('b_ps');pt[mode+'_reason']=t.get('reason')
            if 'actual' in t:
                row.update(B=' '.join(t['actual'][0]),E=' '.join(t['actual'][1]) if len(t['actual'])>=2 else '',expected_B=' '.join(t['expected'][0]),expected_E=' '.join(t['expected'][1]))
        reasons=[]
        if pt['func']!='PASS' or pt['rtl']!='PASS':reasons.append('FUNCTION_UNCONFIRMED')
        if any(pt[m]=='FAIL' for m in PRIMARY+CROSS):reasons.append('NATIVE_FAILURE')
        if any(pt[m] not in ['SAMPLES_PASS_ONLY','FAIL'] for m in PRIMARY+CROSS):reasons.append('FOUR_CORNERS_INCOMPLETE')
        if len(items)!=2:reasons.append('NO_TEXT_AUDIT')
        if any(x['unclosed'] for x in items):reasons.append('SDF_OPEN_EOF')
        if any(x['ff_clock_unlisted'] for x in items):reasons.append('FF_CLOCK_CHECK_SCOPE_UNPROVEN')
        if pt['dynamic_arcs']!='PROVEN':reasons.append('DYNAMIC_ARCS_UNPROVEN')
        pt['gaps']='|'.join(reasons)
        pt['signoff']='UNQUALIFIED' if reasons else 'SEPARATE_REVIEW_REQUIRED'
    modecounts={k:dict(Counter(p[k] for p in points)) for k in ['rtl','func',*PRIMARY,*CROSS]}
    times=[d for x in evidence.values() for d in x.values()]
    press=Counter(d.get('reason','none') for d in times)
    warnings=sum(int(r.get('unclassified_warnings',0)) for r in attempts)
    summary=dict(workpoints=len(points),DCPs=len({p['designated_DCP'] for p in points}),status=modecounts,attempt_rows=len(attempts),
        timing_results=len(times),timing_first_causes=dict(press),timing_all_be_stable=sum(t.get('BE_agree')==True for t in times),
        B_before_E_with_fatal_at_E=sum(t.get('fatal_ps')==t.get('e_ps') and 'fatal_ps' in t for t in times),
        xsim_return_zero_with_fatal=sum('fatal:' in r.get('fatal','').lower() and r.get('xsim_rc')==0 for r in attempts),
        environment_failures=sum(r['status']=='ENVIRONMENT_OOM' for r in attempts),skipped=sum(r['status']=='SKIPPED_AFTER_FAILURE' for r in attempts),
        unrelated_compile_warnings=warnings,unclosed_sdf=sum(x['unclosed']!=0 for x in sdf),sdf_files=len(sdf),
        signs_of_topology_mismatch=sum(x['netlist_extra']+x['netlist_absent']+x['source_errors'] for x in sdf),
        FF_CQ_missing=sum(x['FF']-x['FF_CQ'] for x in sdf),FF_nonconstant_missing=sum(x['FF_data_ctrl_missing'] for x in sdf),
        AB_missing=sum(x['missing_wire_AB']+x['missing_check_AB'] for x in sdf),signoff_status=dict(Counter(p['signoff'] for p in points)),
        hash_entries_by_manifest_name=dict(ledger),hash_entries=sum(ledger.values()),unique_input_files=len(covered))
    for k in ['busy','done']:
        summary[k]=dict(samples=sum(len(t[k]['observed_ps']) for t in times),corner_observed=sum(bool(t[k]['observed_ps']) for t in times),
            corner_match=sum(t[k]['match']==True for t in times),corner_mismatch=sum(t[k]['match']==False for t in times))
    return points,attempts,sdf,evidence,commands,summary
def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--live',action='store_true')
    parser.add_argument('--write',type=str)
    parser.add_argument('--verify',action='store_true')
    args=parser.parse_args()
    if args.live:return live()
    pts,att,sdf,evid,cmds_out,stats=collect(args.verify or args.write)
    print(to_json(stats))
    if args.write:
        path=(HERE/args.write).resolve()
        assert path.parent==HERE and not path.exists()
        path.mkdir()
        for name,items in [('points',pts),('attempts',att),('annotations',sdf),('commands',cmds_out)]:out_csv(path/(name+'.csv'),items)
        for name,items in [('summary',stats),('first_errors',evid)]:(path/(name+'.json')).write_text(to_json(items))
        (path/'inputs.sha256').write_text(''.join(f'{digest(p)}  {os.path.relpath(p,path)}\n' for p in sorted(covered)))
        (path/'tables.sha256').write_text(''.join(f'{digest(p)}  {os.path.relpath(p,path)}\n' for p in [Path(__file__).resolve(),*sorted(path.iterdir())]))
if __name__=='__main__':main()
