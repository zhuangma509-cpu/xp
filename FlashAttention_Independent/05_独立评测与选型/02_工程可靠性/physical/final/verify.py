"""Read-only, offline verification of the frozen matrix plus separately named diagnostics.

Run with the project interpreter and -B. Nothing under runs/, diagnostic/ or the archives
is written. With no --output, this script only checks data and reports counts to stdout.
"""
from pathlib import Path
from xml.etree import ElementTree
from collections import Counter
from datetime import datetime
from types import FunctionType
import csv, hashlib, io, gzip, json, os, re, statistics, sys, zipfile, argparse, subprocess
HERE=Path(__file__).resolve().parent
P=HERE.parent
D=P/'diagnostic'
A=P/'audit'
F=P.parents[2]
sys.path.insert(0,str(A))
import review
import fault_review
sha=review.sha
read=review.data
txt=review.text
def check(ok,*detail):
    if not ok:raise ValueError(' '.join(map(str,detail)))
def date(s):return datetime.fromisoformat(s)
def compact(d):return json.dumps(d,ensure_ascii=False,sort_keys=True,separators=(',',':'))
def digest(b):return hashlib.sha256(b).hexdigest()
def emit(path,rows):
    columns=list(dict.fromkeys(k for row in rows for k in row))
    with path.open('w',encoding='utf-8',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=columns,lineterminator='\n')
        writer.writeheader();writer.writerows(rows)
def ensure_plan():
    for key,h in [('review.py','af06a0aa7981177a651541e617d578ef3a11261f1eacdbe8beb4375e978365e5'),
              ('fault_review.py','b692ec3366bbf9dcd8a851960abfbc9bf2a0169504867dc25a87caffa85eb216'),
              ('branch_evidence.py','06b4a26549938992097f9a8652262a57c4856257dbb4506cb31b79addd0e7fc3')]:
        check(sha(A/key)==h,'review script digest',key)
    review.manifest(P/'freeze.sha256','d3842042589a91855e36d2360e9e586855606732478928c1975a2e94fdd39947')
    review.manifest(D/'configuration.sha256','5bfeb5b972785bc38f2c2b46f73a72aba5e8b65284645efe66952f15b71c3829')
    main=read(P/'plan.json')
    agenda=read(D/'jobs.json')
    jobs=main['jobs']
    extra=[j for j in agenda if j['kind']=='explore']
    faults=[j for j in agenda if j['kind']=='fault']
    expected=set('guard307_bare_11p5 guard309_bare_11p5 exact304_bare_14 fast304_bare_14 guard6_bare_14 B8_bare_14 slim_bare_14 guard307_bare_14 guard6_bare_12 guard307_bare_12 guard309_bare_12 guard6_orig_12 guard307_orig_12 guard6_overlap_12 guard307_overlap_12'.split())
    check(len(jobs)==45 and len(extra)==7 and len(faults)==21,'dimensions')
    for rnd,n in [('r1',4),('r2',4),('r3',1)]:
        subset=[j for j in jobs if j['round']==rnd]
        check(len(subset)==15 and set(j['point'] for j in subset)==expected,rnd,'scope set')
        for j in subset:
            check(j['threads']==n and j['designated']==(rnd=='r1') and j['id']==rnd+'/'+j['point'],'role',j)
    exset=set('guard307_bare_11p5 guard307_bare_12 guard309_bare_11p5 slim_bare_14 fast304_bare_14 exact304_bare_14 guard6_overlap_12'.split())
    check({j['point'] for j in extra}==exset,'Explore point set')
    check({j['id'] for j in faults}=={f'fault/{k}/{m}' for k in ('guard307','guard309','ram_xor') for m in ('standard4','standard1','place4','pin4','route4','critical4','restruct4')},'fault scope set')
    for j in extra:
        first,=[m for m in jobs if m['round']=='r1' and m['point']==j['point']]
        check(all(first[k]==j[k] for k in ('cmd','top','ns','period','core','scope','threads')) and not j['designated'],'unpaired experiment')
    check((P/'impl.tcl').read_bytes().replace(b'place_design -directive Default',b'place_design -directive Explore')==(D/'explore.tcl').read_bytes(),'Explore Tcl delta')
    return main,extra,faults
def object_names(scope):
    if scope=='bare':
        pins={'input':dict(clk=1,rst_n=1,start=1,q_base_addr=11,k_base_addr=11,v_base_addr=11,out_base_addr=11,sram_rdata=128),
             'output':dict(busy=1,done=1,sram_wr_mode=1,sram_en=8,sram_addr=88,sram_wdata=128)}
    else:
        pins={'input':dict(clk=1,rst_n=1,start=1,host_en=1,host_we=1,host_addr=11,host_wdata=16),
             'output':dict(busy=1,done=1,host_ready=1,host_rdata=16)}
    return pins
def canonical(xdc):
    out=[];variables={}
    for line in xdc.splitlines():
        l=line.strip()
        if not l or l.startswith(('#','set_property SRC_FILE_INFO ','set_property src_info ')):continue
        if l.startswith('set _xlnx_shared_'):
            _,key,value=l.split(' ',2)
            check(value in ['[get_ports -filter {DIRECTION == IN && NAME != clk}]','[all_outputs]'],'unrecognized shared XDC',l)
            variables['$'+key]=value;continue
        for k,v in variables.items():l=l.replace(k,v)
        out.append(l)
    return out
def dcp_evidence(file,job):
    scope,top,ns=job['scope'],job['top'],job['ns']
    source=object_names(scope)
    with zipfile.ZipFile(file) as z:
        check(z.testzip() is None,file,'DCP archive CRC')
        meta=ElementTree.fromstring(z.read('dcp.xml'))
        for key,v in dict(PRODUCT='Vivado v2025.2 (64-bit)',BUILD_NUMBER='6299465',Part='xc7a35tcpg236-1',
                          Top=top,OutOfContext='1',DisableAutoIOBuffers='1').items():
            check(meta.find(key).get('Name')==v,file,key)
        stub=z.read(top+'_stub.v').decode()
        actual={'input':{},'output':{}}
        for io,width,name in re.findall(r'^\s*(input|output)\s+(?:\[(\d+):0\]\s*)?(\w+)\s*(?:/\*[^;]*\*/)?;',stub,re.M):
            check(name not in actual[io],'duplicate port',name)
            actual[io][name]=int(width or 0)+1
        check(actual==source,file,'unexpected DCP stub',actual)
        expected=[f'create_clock -period {ns:.3f} -name clk [get_ports clk]']
        for io,objs in [('input','[get_ports -filter {DIRECTION == IN && NAME != clk}]'),('output','[all_outputs]')]:
            for side in ('max','min'):expected.append(f'set_{io}_delay -clock clk -{side} 2.000 {objs}')
        expected.append('set_property HD.CLK_SRC BUFGCTRL_X0Y16 [get_ports clk]')
        blocks={p:z.read(p).decode() for p in z.namelist() if p.endswith('.xdc')}
        check(set(blocks)=={top+'.xdc',top+'_late.xdc',top+'_in_context.xdc'},file,'unexpected XDC set')
        check(canonical(blocks[top+'.xdc'])+canonical(blocks[top+'_late.xdc'])==expected,file,'embedded XDC')
        inc=canonical(blocks[top+'_in_context.xdc'])
        check(inc==[f'create_clock -period {ns:.3f} [get_ports {{clk}}]','set_property -quiet IS_IP_OOC_CELL TRUE [get_cells -of [get_ports -no_traverse -quiet busy]]'],file,'in-context XDC')
        return dict(checkpoint=str(file.relative_to(P)),sha256=sha(file),files=len(z.namelist()),crc='OK',part='xc7a35tcpg236-1',
            build=6299465,OOC=1,top=top,inputs=sum(actual['input'].values()),outputs=sum(actual['output'].values()),
            clock_ns=ns,embedded_clock_count=1,HD_CLK_SRC='BUFGCTRL_X0Y16',input_min_ns=2,input_max_ns=2,output_min_ns=2,output_max_ns=2,
            XDC_canonical_sha256=digest(('\n'.join(expected)+'\n').encode()),stub_sha256=digest(stub.encode()))
def logic(job,root):
    wr=txt(root/'rtl/wave.sv')
    direct=txt(root/'rtl/direct4.sv')
    check('input wire [127:0] a,b' in wr,'operand size')
    dual='input wire [127:0] b_odd' in wr
    check(dual==(job['core'] not in ('B8','slim')),'V paths disagree',job['id'])
    if dual:
        for needle in ('wire split=pv && group_id','reg [127:0] even_bank[0:31],odd_bank[0:31]','rhs_odd);'):
            check(needle in direct,job['id'],needle)
        check('assign alternate[0]=b_odd' in wr,'alternate V mux')
    else:check('rhs_odd' not in direct and 'b_odd' not in wr,'single V')
    return dict(V_words_128_per_PV_peak=1+int(dual),V_bits_per_PV_peak=128*(1+int(dual)))
def gate(r):
    return (all(float(r[k])>=0 for k in ['WNS','WHS','WPWS']) and
        all(float(r[k])==0 for k in ['TNS','THS','TPWS','setup_bad','hold_bad','width_bad','exceptions','nonzero_checks','routing_errors']) and
        all(int(r[k])>0 for k in ['setup_count','hold_count','width_count']) and
        r['routed']==r['routable'] and r['routed']>0 and r['clocks']==1 and r['drc_explained'] and r['check_timing']==12 and
        r['XDCH_2']==r['inputs']+r['outputs']-1 and r['array_DSP']==r['dsp_sites']==64)
def critical_paths(r):
    if r['state'] not in ('PASS','FAIL'):return
    root=P/r['path']/'reopen'
    for key,side,kind in [('WNS','max','setup'),('WHS','min','hold')]:
        path=root/('route_paths_'+side+'.rpt')
        h=txt(path).split('Location             Delay type',1)[0].split('Timing Report\n')[-1]
        source=review.once(r'^  Source: +(\S+)',h)
        destination=review.once(r'^  Destination: +(\S+)',h)
        check(source==r[side+'_Source'] and destination==r[side+'_Destination'],'path labels')
        tp=review.once(r'^  Path Type: +(.+)',h).strip()
        check(('Max' if kind=='setup' else 'Min')+' at ' in tp,'path corner',path,tp)
        data,logic,wire,ratio=map(float,review.once(r'^  Data Path Delay: +([.\d]+)ns +\(logic ([.\d]+)ns \([.\d]+%\) +route ([.\d]+)ns \(([.\d]+)%\)\)',h))
        check(abs(data-logic-wire)<=0.00101,'delay components')
        levels=int(review.once(r'^  Logic Levels: +(\d+)',h))
        requirement=float(review.once(r'^  Requirement: +([.\d]+)ns',h))
        check(requirement==(0 if kind=='hold' else r['ns']),'rise edge requirement',path)
        launch='in' if '(input port clocked by clk' in h else 'cell'
        capture='out' if '(output port clocked by clk' in h else 'cell'
        for label,want in [('Input',launch=='in'),('Output',capture=='out')]:
            delays=re.findall(r'^  '+label+r' Delay: +(-?[.\d]+)ns',h,re.M)
            check(delays==(['2.000'] if want else []),'budget',path,label,delays)
        yield dict(id=r['id'],analysis=kind,slack_ns=r[key],requirement_ns=requirement,
            source=source,destination=destination,endpoint_type=launch+'_'+capture,report_type=tp,
            logic_levels=levels,data_ns=data,logic_ns=logic,route_ns=wire,route_pct=ratio,report=path.relative_to(P).as_posix())
    path=root/'route_timing.rpt'
    rows=re.findall(r'^(Low Pulse Width|High Pulse Width|Min Period) +(\S+) +(\S+) +\S+ +([.\d]+) +([.\d]+) +([.\d-]+) +(\S+) +(\S+) *$',txt(path),re.M)
    check({x[0] for x in rows}=={'Low Pulse Width','High Pulse Width','Min Period'},'incomplete pulse table',path)
    worst=min(rows,key=lambda x:float(x[5]))
    note,corner,primitive,req,actual,slack,site,pin=worst
    check(float(slack)==r['WPWS'] and abs(float(actual)-float(req)-float(slack))<=0.00101,'width detail')
    yield dict(id=r['id'],analysis='pulse',slack_ns=r['WPWS'],requirement_ns=float(req),actual_ns=float(actual),
        destination=pin,endpoint_type=primitive,report_type=note+' '+corner,site=site,report=path.relative_to(P).as_posix())
def validate_timing(root,r):
    report=txt(root/'reopen/route_timing.rpt')
    group=report.split('| Design Timing Summary\n')[-1].split('| Clock Summary\n')[0]
    line,=re.findall(r'^\s*(-?\d+\.\d+(?: +[.\d-]+){11}) *$',group,re.M)
    keys='WNS TNS setup_bad setup_count WHS THS hold_bad hold_count WPWS TPWS width_bad width_count'.split()
    check([float(x) for x in line.split()]==[r[k] for k in keys],'secondary timing mismatch',r['id'])
    m=txt(root/'reopen/route_clocks.rpt')
    c=next(x.split() for x in m.splitlines() if x.startswith('clk '))
    check(float(c[1])==r['ns'] and float(c[3][:-1])*2==r['ns'],'clock waveform')
    cls=dict(x.split('=') for x in r['drc_class'].split())
    check(sum(map(int,cls.values()))==r['DRC'] and int(cls['DPIP-1'])==r['DSP']*2,'DRC distribution',r['id'],cls)
    return {'drc_'+k:int(cls.get(k,0)) for k in ['CFGBVS-1','DPIP-1','DPOP-1','DPOP-2','RTSTAT-10']}
def stage_metrics(folder,stage,job):
    data=review.timing(folder/'route_timing.rpt')
    check(data['met']==(all(data[k]>=0 for k in ('WNS','WHS','WPWS')) and
        all(data[k]==0 for k in ('TNS','THS','TPWS','setup_bad','hold_bad','width_bad'))),'stage result mismatch')
    data.update(review.checks(folder))
    ns=job['ns']
    clock=review.once('^clk +(.*)$',txt(folder/'route_clocks.rpt'))
    check(clock.split()==[f"{ns:.3f}",'{0.000',f"{ns/2:.3f}"+'}','P','{clk}'],'stage clock',folder)
    data.update(clock=ns)
    if stage in ('synth','opt'):
        table=review.table(txt(folder/'route_util.rpt'))
        fields={'LUT':'Slice LUTs*','logic':'LUT as Logic','LUTRAM':'LUT as Distributed RAM','SRL':'LUT as Shift Register',
           'FF':'Register as Flip Flop','latch':'Register as Latch','DSP':'DSPs','BRAM':'Block RAM Tile'}
        for k,f in fields.items():
            val,={int(row[1]) for row in table if row[0]==f}
            data[k]=val
        check(data['LUT']==data['logic']+data['LUTRAM']+data['SRL'] and not data['latch'],'early resources',folder)
    else:data.update(review.resources(folder))
    data.update(review.hier(folder,data,job))
    if stage in ('route','physopt','reopen'):
        data.update(review.route(folder),**review.drc(folder))
    return dict(id=job['id'],stage=stage,final_decision=int(stage=='reopen'),**data)
def checked_implementation(root,job,main,full,done):
    # The archived main launcher stores phase_sha256, supplemental launcher stores phases_sha256.
    # External schema adapter for the identical, unchanged validation routine. Never edit either input.
    extra=job['round']=='explore'
    name='phases_sha256' if extra else 'phase_sha256'
    if done['completed']:
        check({k for k in done if k in ('phase_sha256','phases_sha256')}=={name},root,'phase manifest schema')
        check(sha(root/'phases.tsv')==done[name],root,'phase digest')
        seq=[line.split()[1] for line in txt(root/'phases.tsv').splitlines()]
        check(re.findall(r'^FA_PHASE (\w+)$',txt(root/'console.log'),re.M)==seq,'phase log disagreement')
    if not extra:r=review.check_record(root,job,main,full)
    else:
        def record(p):
            if p!=root/'done.json' or not done['completed']:return read(p)
            check(read(p)==done and done['footprint']==done['cells']+done['routes'],'explore archive count')
            return dict(done,phase_sha256=done['phases_sha256'])
        external=FunctionType(review.check_record.__code__,dict(review.check_record.__globals__,data=record))
        r=external(root,job,main,full)
    return dict(r,phase_manifest_key=name,phase_file_sha256=done.get(name,''))
def read_main(job,main,full):
    root=(D if job['round']=='explore' else P/'runs')/job['id']
    if not (root/'done.json').is_file():return None,[],[]
    r={k:job[k] for k in ('id','point','round','core','scope','ns','threads','designated')}
    done=read(root/'done.json')
    c=read(root/'command.json')
    log=txt(root/'console.log')
    check(all(c[k]==job[k] for k in ('cmd','threads','scope','round','core','designated','id','point','ns','top')),'job binding',r['id'])
    check(c['cwd'].endswith('/'+str(root.relative_to(P))),'directory mismatch',r['id'])
    if job['round']!='explore':check(c['plan_sha256']==sha(P/'plan.json'),'different preregistration')
    r.update(checked_implementation(root,job,main,full,done))
    r.update(logic(job,root))
    cycles=main['cores'][r['core']]['cycles']
    timeout=done['rc']=='timeout_1800s'
    r.update(cycles=cycles,core_ns=cycles*r['ns'],EXP_MODE=1,implementation_timeout_s=1800,timed_out=int(timeout),
             rc=done['rc'],started=c['started'],ended=done['ended'],elapsed_s=round((date(done['ended'])-date(c['started'])).total_seconds()),
             path=root.relative_to(P).as_posix(),command=' '.join(c['cmd']),console_sha256=sha(root/'console.log'))
    if r['scope']=='orig':r.update(II_contract='sequential',II_cycles=2048+cycles,II_ns=(2048+cycles)*r['ns'])
    elif r['scope']=='overlap':r.update(II_contract='overlap',II_cycles=2048,II_ns=2048*r['ns'],II_strict_cycles=2049,II_strict_ns=2049*r['ns'])
    checkpoints=[]
    for phase in ('synth','route','final'):
        file=root/(phase+'.dcp')
        if file.is_file() and (r['state']!='NO_FINAL' or phase!='final'):
            checkpoints.append(dict(id=job['id'],phase=phase,**dcp_evidence(file,job)))
    if r['state']=='NO_FINAL':return r,checkpoints,[]
    check(len(checkpoints)==3 and len({x['XDC_canonical_sha256'] for x in checkpoints})==1,'DCP constraints drift')
    check((root/'final.dcp').relative_to(P).as_posix()==job['dcp'],'wrong checkpoint label')
    check(all(v['inputs']==r['inputs'] and v['outputs']==r['outputs'] for v in checkpoints),'port count drift')
    check((r['state']=='PASS')==gate(r),'timing criterion',job['id'])
    r.update(validate_timing(root,r))
    group=re.findall(r'enabled for (synth_design|place_design|route_design|phys_opt_design) using a maximum of (\d+)',log)
    # A one-thread device run prints no 'Multithreading enabled' banners for place/route.
    # The controlling Tcl parameter is checked separately by review.check_record.
    announced={x[0] for x in group}
    required={'synth_design','phys_opt_design'}
    if job['threads']==4:required.update(('place_design','route_design'))
    check(announced>=required and {int(x[1]) for x in group}=={job['threads']},'thread count',r['id'],group)
    r['thread_banners']=' '.join(sorted(announced))
    r['thread_param_reported']=int(review.once(r'^FA_THREADS (\d+)$',log))
    r['route_warning_capped']=int("Message 'Route 35-198' appears 100 times" in log)
    r['ooc_drc_warning']=int('WARNING: [DRC 23-814]' in log)
    r['placer_directive']=review.once(r"The placer was invoked with the '(\w+)' directive",log)
    check(r['placer_directive']==('Explore' if job['round']=='explore' else 'Default'),'placement directive',r['id'])
    section=log.split('Command: phys_opt_design -directive Default\n')[-1].split('phys_opt_design completed successfully')[0]
    check('Physical synthesis in post route mode' in section and 'Directive used for phys_opt_design is: Default' in section,'post route directive',r['id'])
    skipped='All physical synthesis setup optimizations will be skipped.' in section
    r['postroute_setup_skipped']=int(skipped)
    r['postroute_unmodified_message']=int('No setup violation found. The netlist was not modified.' in section)
    opt=[row for row in review.table(section) if row[0]=='Critical Path' and len(row)==9]
    r['postroute_optimized_cells_nets']=sum(int(row[5]) for row in opt) if opt else ''
    r['postroute_begin_checksums']=' '.join(re.findall(r'^Phase 1 Physical Synthesis Initialization \| Checksum: (\w+)',section,re.M))
    r['postroute_end_checksums']=' '.join(re.findall(r'^Ending Physical Synthesis Task \| Checksum: (\w+)',section,re.M))
    r['origin_checksums']=' '.join(re.findall(r'^Phase 1 Physical Synthesis Initialization \| Checksum: (\w+)',log,re.M))
    summary=[stage_metrics(root/stage,stage,job) for stage in ('synth','opt','place','route','physopt','reopen')]
    check({k:v for k,v in summary[-1].items() if k not in ('stage','final_decision')}==
          {k:v for k,v in summary[-2].items() if k not in ('stage','final_decision')},'reopen result drift',job['id'])
    return r,checkpoints,summary

METRICS='WNS WHS WPWS TNS THS TPWS setup_bad setup_count hold_bad hold_count width_bad width_count LUT logic LUTRAM SRL FF DSP Slice BRAM array_DSP array_LUT bank_LUTRAM DRC routable'.split()
def points(rows):
    for point in dict.fromkeys(r['point'] for r in rows):
        group=[r for r in rows if r['point']==point]
        good=[r for r in group if r['state'] in ('PASS','FAIL')]
        first,*rest=group
        check(first['round']=='r1' and first['designated'],'first artifact missing')
        item={k:first[k] for k in ['point','core','scope','ns','cycles','core_ns','nine','shell','V_words_128_per_PV_peak','V_bits_per_PV_peak']}
        item.update(planned=3,complete=len(group),reported=len(good),passed=sum(r['state']=='PASS' for r in group),
          timed_out=sum(r['timed_out'] for r in group),missing_final=sum(r['state']=='NO_FINAL' for r in group),
          unique_placement=len({r['placement'] for r in good}),unique_routing=len({r['routes'] for r in good}),
          unique_combined=len({r['footprint'] for r in good}),unique_dcp=len({r['final'] for r in good}),
          r1_dcp=first.get('final',''),all_passed=int(len(group)==3 and all(r['state']=='PASS' for r in group)))
        for r in group:
            item[r['round']+'_state']=r['state']
            if r!=first and first in good and r in good:
                for k in ('placement','routes','footprint','final'):item[r['round']+'_same_'+k]=int(first[k]==r[k])
                item[r['round']+'_same_numbers']=int(all(first[k]==r[k] for k in METRICS))
        if good:
            for k in METRICS:
                values=[r[k] for r in good]
                item.update({k+'_min':min(values),k+'_median':statistics.median(values),k+'_max':max(values)})
        yield item
def pairs(rows,extra,full=False):
    indexes={r['point']:r for r in rows if r['round']=='r1'}
    for r in extra:
        a=indexes[r['point']]
        check(all(a[k]==r[k] for k in ('point','core','scope','ns','threads','nine','shell','xdc','EXP_MODE','command')),'Explore mismatch',r['point'])
        out=dict(point=r['point'],r1_state=a['state'],explore_state=r['state'],r1_final=a.get('final',''),explore_final=r.get('final',''))
        if a['state'] in ('PASS','FAIL') and r['state'] in ('PASS','FAIL'):
            for sig in ('placement','routes','footprint'):out['different_'+sig]=int(a[sig]!=r[sig])
            for k in METRICS:
                out['r1_'+k]=a[k];out['explore_'+k]=r[k];out['delta_'+k]=round(r[k]-a[k],6)
            # Count moved common primitive names using direct content.
            for prefix,x in [('r1',a),('explore',r)]:
                for k in ('max_Source','max_Destination','min_Source','min_Destination'):out[prefix+'_'+k]=x[k]
            ca,cb=map(cells,(a,r))
            common=ca.keys()&cb.keys()
            out.update(cells_r1=len(ca),cells_explore=len(cb),common_cell_names=len(common),
                moved_same_primitive=sum(ca[k][0]==cb[k][0] and ca[k][1:]!=cb[k][1:] for k in common),
                moved_loc=sum(ca[k][0]==cb[k][0] and ca[k][1]!=cb[k][1] for k in common),
                changed_bel_at_same_loc=sum(ca[k][:2]==cb[k][:2] and ca[k][2]!=cb[k][2] for k in common),
                moved_array_dsp=sum(ca[k][0]==cb[k][0]==b'DSP48E1' and b'/array/' in k and ca[k][1:]!=cb[k][1:] for k in common),
                changed_primitive_type=sum(ca[k][0]!=cb[k][0] for k in common),
                only_r1_names=len(ca)-len(common),only_explore_names=len(cb)-len(common))
            check(out['moved_same_primitive']==out['moved_loc']+out['changed_bel_at_same_loc'],'placement accounting')
            if full:
                na,nb=map(net_segments,(a,r))
                shared=na.keys()&nb.keys()
                differences=[(na[k],nb[k]) for k in shared if na[k]!=nb[k]]
                out.update(segment_count_r1=len(na),segment_count_explore=len(nb),common_segment_names=len(shared),
                    changed_route_strings=len(differences),distinct_old_new_route_pairs=len(set(differences)),
                    only_r1_segments=len(na)-len(shared),only_explore_segments=len(nb)-len(shared))
        yield out
def net_segments(row):
    out={}
    with gzip.open(P/row['path']/'footprint.txt.gz','rb') as f:
        for l in f:
            if l.startswith(b'C '):continue
            tag,n,route=l.split(b' ',2)
            check(tag==b'N' and n not in out,'nonunique network segment',row['id'],n)
            out[n]=hashlib.sha256(route).digest()
    check(len(out)==read(P/row['path']/'done.json')['routes'],'network count')
    return out
def cells(row):
    out={}
    with gzip.open(P/row['path']/'footprint.txt.gz','rb') as f:
        for line in f:
            if line.startswith(b'N '):break
            key,kind,loc,bel=line[2:].rstrip().rsplit(b' ',3)
            check(key not in out,'duplicate cell name')
            out[key]=(kind,loc,bel)
    return out
def trace(path):
    lines=re.findall(r'^(/.*) \[0x[0-9a-f]+\]$',txt(path),re.M)
    check(len(lines)>3 and len(lines)==sum('[0x' in x for x in txt(path).split('Stack:',1)[1].splitlines()),path,'incomplete stack')
    return lines
def activity(path):
    return re.findall(r'^INFO: \[Physopt 32-(?:710|952|953|668)\].*$',txt(path),re.M)
def sequence_hash(lines):return digest(('\n'.join(lines)+'\n').encode())
def forensic(count):
    rows=list(fault_review.faults())[:count]
    check(all(r['state'] not in ('AUDIT_ERROR','NOT_STARTED','STARTED') for r in rows),'fault review incomplete')
    p=subprocess.run([sys.executable,'-B',str(A/'branch_evidence.py'),str(count)],capture_output=True,text=True)
    check(p.returncode==0,p.stderr)
    secondary=list(csv.DictReader(io.StringIO(p.stdout)))
    check(len(secondary)==count,'fault dimensions')
    evidence=[]
    for r,s in zip(rows,secondary):
        check(r['id']==s['id'] and r['route_dcp']==s['input_sha256'] and r['checksum_before']==s['initial'],'fault identity')
        check(r['state']=={'SIGSEGV':'SEGFAULT','REOPENED':'REOPENED','OTHER_FAILURE':'OTHER_FAILURE'}[s['status']],'fault status')
        check(r['before_WNS']==float(s['WNS_in']) and r['before_TNS']==float(s['TNS_in']) and r['before_setup_bad']==int(s['setup_bad_in']),'initial timing mismatch')
        if r['state']=='SEGFAULT':
            check(r['same_stack']==(s['same_3_frames']=='True') and r['stack_hash']==s['stack_sha256'],'stack mismatch')
        if r['state']=='REOPENED':
            check(r['after_WNS']==float(s['WNS_out']) and r['after_TNS']==float(s['TNS_out']) and r['after_setup_bad']==int(s['setup_bad_out']),'final timing mismatch')
        c=read(D/r['id']/'command.json')
        done=read(D/r['id']/'done.json')
        d=D/r['id']
        historical=c['archive']
        old=fault_review.O/(historical['path']+'.dcp')
        counts=activity(d/'console.log')
        prev=activity(old.parent/'console.log')
        s.update(physopt_records=len(counts),historical_records=len(prev),selected_records_identical=int(counts==prev),
             records_hash=sequence_hash(counts),historical_records_hash=sequence_hash(prev),last_record=counts[-1])
        all_in=txt(d/'inputs.sha256').splitlines()
        check(len(all_in)==2 and {name for h,name in map(str.split,all_in)}=={'fault.tcl','route.dcp'},'incomplete input manifest')
        for line in all_in:
            h,name=line.split()
            check(h==sha(d/name),'changed historical copy',name)
        if r['state']=='SEGFAULT':
            crash,=done['crashes']
            old_stack=trace(fault_review.O/historical['log'])
            new_stack=trace(d/crash)
            s.update(crash_log=(d/crash).relative_to(P).as_posix(),historical_log=historical['log'],
                stack_count=len(new_stack),historical_stack_count=len(old_stack),all_frames_match=int(old_stack==new_stack),
                normalized_stack_sha256=sequence_hash(new_stack),normalized_historical_sha256=sequence_hash(old_stack))
        is_core=(historical['scope']=='core')
        meta=dict(top='flash_attention_top' if is_core else 'fa_sram_top',scope='bare' if is_core else 'orig',ns=float(historical['ns']))
        for phase in ('route','diagnostic'):
            file=d/(phase+'.dcp')
            if file.is_file():evidence.append(dict(id=r['id'],phase=phase,**dcp_evidence(file,meta)))
        check(file.is_file()==(r['state']=='REOPENED'),'diagnostic DCP outcome')
        r.update(actual_option=s['cmd'],tool_CPU_max=s['CPU_limit'],archive_route=c['archive']['path']+'.dcp',
             original_stack_log=c['archive']['log'],archive_stack_sha256=c['archive']['sha256'],
             seconds=int((date(done['ended'])-date(c['started'])).total_seconds()),timeout_s=1800,
             console_sha256=s['console_sha256'],workdir='diagnostic/'+r['id'])
    return rows,secondary,evidence
def appointments(jobs,root,log):
    stream=txt(log)
    ok=[]
    for j in jobs:
        d=root/j['id']
        if not (d/'done.json').exists():continue
        marker=re.escape(j['id'])
        matches=[re.findall('^(\\S+) '+k+' '+marker+'(?: |$)',stream,re.M) for k in ('START','END')]
        check(list(map(len,matches))==[1,1],'duplicate or missing dispatch',j['id'],matches)
        start,end=[x[0] for x in matches]
        check(date(end)>=date(start),'event order')
        c=read(d/'command.json')
        check(c['id']==j['id'] and c['cmd']==j['cmd'],'event labels')
        check(abs((date(start)-date(c['started'])).total_seconds())<=3,'dispatch discrepancy')
        phases=[]
        if (d/'phases.tsv').is_file():
            phases=[l.split() for l in txt(d/'phases.tsv').splitlines()]
            check(all(int(b[0])>=int(a[0]) for a,b in zip(phases,phases[1:])),'phase order')
        detail={a[1]+'_s':int(b[0])-int(a[0]) for a,b in zip(phases,phases[1:])}
        done=read(d/'done.json')
        gz=d/'footprint.txt.gz'
        ok.append(dict(id=j['id'],dispatch=start,archived=end,dispatch_to_archive_s=(date(end)-date(start)).total_seconds(),
            recorded_completion=done['ended'],rc=done['rc'],tool_limit_s=1800,tool_window_s=(date(done['ended'])-date(c['started'])).total_seconds(),
            archive_tail_s=(date(end)-date(done['ended'])).total_seconds(),
            thread_limit=j['cmd'][-1] if j['kind']!='fault' else j['cmd'][-2],
            footprint_gz_bytes=gz.stat().st_size if gz.exists() else 0,**detail))
    return ok
def supplemental_admission(extra):
    script=HERE/'admission'
    review.manifest(script/'post.sha256','acde8d559fbb083525af9899457c3a2c08904ef1f2d05242345b12a369b3b34a')
    subprocess.run([sys.executable,'-B',str(script/'make.py')],check=True)
    history=[json.loads(l) for l in txt(script/'handover.jsonl').splitlines()]
    old,=[e for e in history if e['action']=='idle']
    new,=[e for e in history if e['action']=='reconfirmed_after_startup_import_fix']
    check(new['state']['active']==[] and new['same_records']==len(old['records'])==11,'supplement previous count')
    for key,files in old['records'].items():
        check(all(sha(D/key/n)==h for n,h in files.items()),'supplement replaced',key)
    baseline=script/'startup_v1'
    check(sha(baseline/'post.sha256')==new['pre_fix'] and sha(script/'post.sha256')==new['post_fix'],'post scheduler identity')
    for l in txt(baseline/'post.sha256').splitlines():
        h,name=l.split('  ',1)
        file=(baseline/name) if (baseline/name).exists() else (script/name)
        check(sha(file)==h,'startup archive',name)
    post=[e for e in extra if e.get('policy')=='post_native']
    check(post and max(len(e['active']) for e in post)<=2,'supplement concurrency')
    check(all(e['native_anon']==[0,0,0] for e in post),'native service returned during supplement')
    times=[date(t) for t in re.findall(r'^(\S+) START ',txt(D/'driver.log'),re.M) if date(t)>date(new['time'])]
    diffs=[(b-a).total_seconds() for a,b in zip(times,times[1:])]
    check(all(dt>=18 for dt in diffs),'post handover spacing')
    return dict(recheck=new['time'],prior_evidence=new['same_records'],prior_jobs_kept=sorted(old['records']),
       post_max_simultaneous=max(len(e['active']) for e in post),post_starts=len(times),
       shortest_gap_s=min(diffs,default=None),min_post_disk_GiB=min(e['disk'] for e in post))
def run_summary(counts,finish):
    main=[json.loads(s) for s in txt(P/'resources.jsonl').splitlines() if s]
    extra=[json.loads(s) for s in txt(D/'resources.jsonl').splitlines() if s]
    resets=[json.loads(s) for s in txt(A/'rounds.jsonl').splitlines() if s]
    results=[]
    for k in (1,2):
        before=[r for r in resets if r.get('round')==k and r['step']=='idle_verified']
        after=[r for r in resets if r.get('round')==k and r['step']=='restarted_identical']
        if not (before and after):
            check(not finish,'incomplete restart evidence',k)
            continue
        a,=before;b,=after
        check(a['freeze']==b['freeze']==sha(P/'freeze.sha256') and a['members']==[str(a['pid'])] and b['members']==[str(b['pid'])],'not idle')
        check(not a['status']['active'] and not b['status']['active'] and a['status']['pending']==b['status']['pending']==45-15*k,'wrong restart count')
        check(b['same_hashes']==len(a['files'])==15*k,'restart identity')
        for key,vals in a['files'].items():
            for name,h in vals.items():check(sha(P/'runs'/key/name)==h,'changed after restart',key,name)
        results.append(dict(round=k,idle=a['time'],restarted=b['time'],same_hashes=b['same_hashes'],heap_rss_KiB_before=a['rss_kib'],heap_rss_KiB_after=b['rss_kib']))
    return dict(completed=counts,idle_restarts=results,supplement_start=supplemental_admission(extra),
        matrix_samples=len(main),supplement_samples=len(extra),
        matrix_concurrency_samples=sorted(Counter(len(r['active']) for r in main).items()),
        matrix_min_available_GiB=min(r['available'] for r in main),matrix_peak_swap_GiB=max(r['swap'] for r in main),
        matrix_max_active=max(len(r['active']) for r in main),sampled_disk_min_GiB=min(r['disk'] for r in main+extra),
        admission_holds=dict(Counter(x for r in extra if r['state']=='waiting' for x in r['admit_obstacles'])))
def evidence_files(jobs,extra,faults):
    files={P/k for k in ['freeze.sha256','impl.tcl','launch.sh','plan.json','plan.py','run_matrix.py','start.sh',
        'driver.log','resources.jsonl','status.json','diagnostic/status.json','audit/rounds.jsonl','audit/rounds.py','audit/rounds.zero','audit/launch_rounds.sh',
        'audit/review.py','audit/fault_review.py','audit/branch_evidence.py','audit/branch_snapshot.sha256',
        'audit/first11.csv','diagnostic/物优隔离_前11次.md','env/board_probe.sh','env/board_probe.log','env/native.log','env/probe.log','env/mount.log']}
    files.update(f for f in (HERE/'admission').rglob('*') if f.is_file() and '__pycache__' not in f.parts)
    files.update([HERE/'verify.py',A/'supplement_guard.py',A/'supplement_guard.jsonl',A/'supplement_guard.sh',A/'supplement_guard.token'])
    files.update(D/k for k in ['configuration.sha256','driver.log','resources.jsonl','jobs.json','fault.tcl','explore.tcl','queue.py','start.sh','launch.sh','prepare.py','help/console.log','help/query.tcl'])
    for j in jobs+extra+faults:
        folder=(P/'runs' if j.get('round') in ('r1','r2','r3') else D)/j['id']
        for pattern in ('*.tcl','*.json','*.log','*.sha256','*.dcp','*.rpt','*.xdc','*.tsv','*.sv','*.f','*.gz','*.jou','clockInfo.txt',
                        'rtl/*.sv','rtl/*.v','synth/*.rpt','opt/*.rpt','place/*.rpt','route/*.rpt','physopt/*.rpt','reopen/*.rpt','reopen/*.xdc',
                        'before/*.rpt','after/*.rpt','before/*.xdc','after/*.xdc'):
            files.update(x for x in folder.glob(pattern) if x.is_file())
    return sorted(files)
def build(full,finish,out=None):
    main,extra,faults=ensure_plan()
    defaults=main['jobs']
    itemsets=[[],[]]
    checks=[];stages=[]
    for group,jobs in zip(itemsets,[defaults,extra]):
        for j in jobs:
            row,cc,ss=read_main(j,main,full)
            if row is None:
                check(not finish,'unfinished',j['id'])
                continue
            group.append(row);checks.extend(cc);stages.extend(ss)
    basic,ex=itemsets
    fcount=sum((D/j['id']/'done.json').is_file() for j in faults)
    observed=[len(basic),fcount,len(ex)]
    if finish:check(observed==[45,21,7],'incomplete matrix',observed)
    fc,secondary,fchecks=forensic(fcount) if fcount else ([],[],[])
    profiles=[record for r in basic+ex for record in critical_paths(r)]
    sizes=list(points(basic))
    contrasts=list(pairs(basic,ex,full))
    main_t=appointments([dict(j,kind='main') for j in defaults],P/'runs',P/'driver.log')
    diag_t=appointments(read(D/'jobs.json'),D,D/'driver.log')
    counts=run_summary(observed,finish)
    print('checked',observed,'Main',dict(Counter(r['state'] for r in basic)),'Explore',dict(Counter(r['state'] for r in ex)),
            'PhysOpt',dict(Counter(r['state'] for r in fc)),'embedded',len(checks),'fault_checkpoint',len(fchecks),'full',full,flush=True)
    if out:
        check(read(P/'status.json')['pending']==0 and not read(P/'status.json')['active'] and read(D/'status.json')['state']=='drained','queue not drained')
        check(counts['supplement_start']['post_starts']==17,'diagnostic dispatch count')
        check(json.loads(txt(A/'supplement_guard.jsonl').splitlines()[-1])['step']=='released','guard closure')
        check(all(e['tool_window_s']<1800 for e in diag_t),'review timeout cause')
        check(len(main_t)==45 and len(diag_t)==28 and len({r['id'] for r in main_t+diag_t})==73,'event coverage')
        check(full and finish,'final evidence requires complete full rehash')
        out.mkdir(parents=True,exist_ok=True)
        for name,table in [('runs45',basic),('points15',sizes),('pairs7',contrasts),('explore7',ex),('faults21',fc),
             ('stack21',secondary),('fault_dcp',fchecks),('embedded_dcp',checks),('timing_stages',stages),('critical_paths',profiles),('dispatch73',main_t+diag_t)]:
            emit(out/(name+'.csv'),table)
        (out/'resources.json').write_text(json.dumps(counts,indent=2,ensure_ascii=False)+'\n')
        historical={fault_review.O/'recheck/impl/faults.csv'}
        for j in faults:
            a=j['archive']
            root=fault_review.O/a['path']
            historical.update([root.with_suffix('.dcp'),root/'route_timing.rpt',root.parent/'console.log',fault_review.O/a['log']])
        with (out/'archive.sha256').open('w') as f:
            for file in sorted(historical):print(sha(file),os.path.relpath(file,P),sep='  ',file=f)
        with (out/'evidence.sha256').open('w') as f:
            for file in evidence_files(defaults,extra,faults):
                print(sha(file),file.relative_to(P).as_posix(),sep='  ',file=f)
if __name__=='__main__':
    if not __debug__:raise RuntimeError('run without -O')
    p=argparse.ArgumentParser()
    p.add_argument('--partial',action='store_true',help='check available completed records, no output files')
    p.add_argument('--fast',action='store_true',help='defer the ROUTE gzip rehash, no output files')
    p.add_argument('--output',type=Path)
    args=p.parse_args()
    build(not args.fast,not args.partial,args.output)
