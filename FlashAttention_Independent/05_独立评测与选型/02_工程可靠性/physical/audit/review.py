"""Standalone, read-only on artifacts. Calls no build script. JSON or CSV on stdout only."""
from pathlib import Path
import argparse,collections,csv,gzip,hashlib,json,math,re,statistics,sys,traceback
P=Path(__file__).resolve().parents[1]
F=P.parents[2]
D=P/'diagnostic'
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def text(p):return p.read_text(errors='strict')
def data(p):return json.loads(text(p))
def chk(ok,*detail):
    if not ok:raise ValueError(' '.join(str(t) for t in detail))
def once(pat,s):
    found=re.findall(pat,s,re.M)
    chk(len(found)==1,pat,found[:3])
    return found[0]
def manifest(f,h):
    chk(sha(f)==h,'configuration digest',f)
    for r in text(f).splitlines():
        checksum,name=r.split('  ',1)
        chk(sha(f.parent/name)==checksum,'changed configuration',name)
cols='WNS TNS setup_bad setup_count WHS THS hold_bad hold_count WPWS TPWS width_bad width_count'.split()
def timing(p):
    s=text(p)
    a=once(r'^ +WNS\(ns\).*\n *-[- ]+\n +([.\d -]+)$',s).split()
    b=once(r'^Clock +WNS\(ns\).*\n-[- ]+\nclk +([.\d -]+)$',s).split()
    chk(a==b and len(a)==12,'timing table disagrees with single clk',p)
    m={k:(int(v) if '_' in k else float(v)) for k,v in zip(cols,a)}
    chk(all(m[k]>0 for k in cols[3::4]) and m['setup_count']==m['hold_count'],'unexpected endpoints',m)
    met=all(m[k]>=0 for k in cols[::4]) and all(m[k]==0 for k in cols[1::4]+cols[2::4])
    chk(met==('All user specified timing constraints are met.' in s),'summary sign mismatch')
    return dict(m,met=met)
def table(s):
    return [[y.strip() for y in x.strip('|').split('|')] for x in s.splitlines() if x.startswith('|') and x.endswith('|')]
def resources(folder):
    s=text(folder/'route_util.rpt')
    a=table(s)
    names={'LUT':'Slice LUTs','logic':'LUT as Logic','LUTRAM':'LUT as Distributed RAM','SRL':'LUT as Shift Register',
      'FF':'Register as Flip Flop','latch':'Register as Latch','Slice':'Slice','DSP':'DSPs','BRAM':'Block RAM Tile'}
    v={}
    for name,lab in names.items():
        u={float(row[1]) for row in a if row[0]==lab}
        chk(len(u)==1,lab,u)
        value=u.pop()
        v[name]=int(value) if value.is_integer() else value
    chk(v['LUT']==v['logic']+v['LUTRAM']+v['SRL'] and v['latch']==0,'LUT accounting/latch',v)
    return v
def hier(folder,v,j):
    a=table(text(folder/'route_util_hier.rpt'))
    top,=[row for row in a if row[0]==j['top']]
    check=[int(x) for x in top[2:]]
    chk(check==[v[k] for k in ['LUT','logic','LUTRAM','SRL','FF']]+[0,0,v['DSP']] and v['BRAM']==0,'hier resource',check,v)
    array,=[row for row in a if row[:2]==['array','wave']]
    chk(int(array[-1])==64,'wave hierarchy',array)
    banks=[row for row in a if re.fullmatch(r'banks\[[0-7]\].bank_u',row[0])]
    chk(len(banks)==(0 if j['scope']=='bare' else 8),'bank count',len(banks))
    return dict(array_DSP=int(array[-1]),array_LUT=int(array[2]),bank_LUTRAM=sum(int(r[4]) for r in banks),bank_count=len(banks))
def route(folder):
    s=text(folder/'route_status.rpt')
    def field(k):return int(once('# of '+k+r'\.+ +: +(\d+) :',s))
    logical=field('logical nets')
    routable=field('routable nets')
    unrouted=field('nets not needing routing')
    routed=field('fully routed nets')
    bad=field('nets with routing errors')
    chk(logical==routable+unrouted and routable>0,'net count')
    return dict(routable=routable,routed=routed,routing_errors=bad,route_ok=routed==routable and bad==0,
                implicit_ports=field('implicitly routed ports'))
def checks(folder):
    s=text(folder/'route_check.rpt')
    wanted='no_clock constant_clock pulse_width_clock unconstrained_internal_endpoints no_input_delay no_output_delay multiple_clock generated_clocks loops partial_input_delay partial_output_delay latch_loops'.split()
    rows=re.findall(r'^\d+\. checking (\w+) \((\d+)\)',s,re.M)
    chk([k for k,v in rows]==wanted*2 and not any(int(v) for k,v in rows),'constraint checks',rows)
    chk('There are ' in s and not re.search(r'There (?:are|is) [1-9]',s),'check_timing details')
    exc=text(folder/'route_exceptions.rpt').strip().split('Exceptions Report')[-1].strip()
    chk(exc=='No valid timing exceptions found.','exception',exc[:180])
    return dict(check_timing=len(wanted),nonzero_checks=0,exceptions=0)
def active(folder,ns):
    s=text(folder/'active.xdc')
    rows=[x.strip() for x in s.splitlines() if x.strip() and not x.strip().startswith('#')]
    result=[]
    shared={}
    for r in rows:
        if r.startswith('set _xlnx_shared_'):
            _,name,src=r.split(' ',2)
            chk(src in ('[get_ports -filter {DIRECTION == IN && NAME != clk}]','[all_outputs]'),'XDC shared',src)
            shared['$'+name]=src
            continue
        for k,v in shared.items():r=r.replace(k,v)
        result.append(r)
    expected=[f'create_clock -period {ns:.3f} -name clk [get_ports clk]']
    for io,objects in [('input','[get_ports -filter {DIRECTION == IN && NAME != clk}]'),('output','[all_outputs]')]:
        for side in ('max','min'):expected.append(f'set_{io}_delay -clock clk -{side} 2.000 {objects}')
    expected.extend(['set_property HD.CLK_SRC BUFGCTRL_X0Y16 [get_ports clk]','current_instance -quiet'])
    chk(result==expected,'active XDC not exact',result)
def io_names(bare):
    def ports(single,**buses):
        return set(single.split())|{f'{x}[{i}]' for x,n in buses.items() for i in range(n)}
    if bare:
        return dict(input=ports('rst_n start',q_base_addr=11,k_base_addr=11,v_base_addr=11,out_base_addr=11,sram_rdata=128),
           output=ports('busy done sram_wr_mode',sram_en=8,sram_addr=88,sram_wdata=128))
    return dict(input=ports('rst_n start host_en host_we',host_addr=11,host_wdata=16),
                output=ports('busy done host_ready',host_rdata=16))
def constraints(folder,j):
    active(folder,j['ns'])
    reports=checks(folder)
    clocks=text(folder/'route_clocks.rpt')
    s=clocks.split('Attributes  Sources\n',1)[1].split('===',1)[0]
    chk(s.split()==['clk',f"{j['ns']:.3f}",'{0.000',f"{j['ns']/2:.3f}"+'}','P','{clk}'],'clock',s)
    for header in ('Generated Clocks','User Uncertainty','User Jitter'):
        chl=clocks.split(header+'\n',1)[1].strip('='+' \n')
        chk(not chl or chl.startswith(('User Uncertainty','User Jitter')),'extra clock or jitter',chl[:100])
    ports=io_names(j['scope']=='bare')
    method=text(folder/'methodology.rpt')
    hits=re.findall(r"The same (input|output) delay of 2\.000 ns has been defined on port '([^']+)' relative to clock clk for both max and min\.",method)
    chk(len(hits)==int(once(r'^\| XDCH-2 +\| Warning +\|[^|]+\| +(\d+) +\|',method)),'IO methodology coverage')
    details=collections.Counter(re.findall(r'^([-\w]+)#\d+ (?:Warning|Advisory)$',method,re.M))
    chk(sum(details.values())==int(once(r'Checks found: (\d+)',method)) and set(details)<={'XDCH-2','SYNTH-5','RTGT-1'},'unclassified methodology',details)
    chk(details['XDCH-2']==len(hits),'IO details')
    if details['SYNTH-5']:
        banks=re.findall(r'The instance banks\[(\d+)\]\.bank_u/store_reg_\S+ is implemented as distributed LUT RAM',method)
        chk(j['scope']!='bare' and len(banks)==details['SYNTH-5'] and set(banks)==set('01234567'),'distributed RAM bank coverage')
    reports.update(SYNTH_5=details['SYNTH-5'],RTGT_1=details['RTGT-1'])
    for direction,expected in ports.items():
        actual=[name for dr,name in hits if dr==direction]
        chk(len(actual)==len(expected) and set(actual)==expected,'IO methods',direction,set(actual)^expected)
    return dict(reports,clocks=1,clock_src='BUFGCTRL_X0Y16',inputs=len(ports['input'])+1,outputs=len(ports['output']),io_min=2,io_max=2,XDCH_2=len(hits))
def drc(folder):
    s=text(folder/'route_drc.rpt')
    n=int(once('Checks found: (\\d+)',s))
    rows=[row for row in table(s) if len(row)==4 and row[3].isdigit()]
    chk(sum(int(row[3]) for row in rows)==n,'DRC count mismatch')
    details=collections.Counter(re.findall(r'^([-\w]+)#\d+ Warning$',s,re.M))
    groups={row[0]:int(row[-1]) for row in rows}
    known=set('CFGBVS-1 DPIP-1 DPOP-1 DPOP-2 RTSTAT-10'.split())
    no_load=once(r'^(\d+ net\(s\) have no routable loads\..*)$',s)
    ends=no_load.split(' are ')[-1].rstrip('.').split(', ')
    allowed=all(re.fullmatch(r'((dut/)?done|sram_addr\[87:[02]\]|sram_en\[0\]|sram_wdata\[127:0\]|host_rdata\[15:0\]|host_ready)',x) for x in ends)
    clean=all(x[1]=='Warning' for x in rows) and details==groups and set(groups)<=known and allowed
    return dict(DRC=n,drc_class=' '.join(f'{k}={v}' for k,v in sorted(groups.items())),drc_explained=clean,no_load=no_load)
def fingerprint(folder,done,v,full):
    f=folder/'footprint.txt.gz'
    cells=[]
    nets=[]
    # ROUTE often repeats identical text on hierarchical segments. Intern only the value, retaining all segment names.
    shared={}
    with gzip.open(f,'rb') as reader:
        for line in reader:
            if line.startswith(b'C '):cells.append(line);continue
            chk(line.startswith(b'N '),'unknown fingerprint format')
            if not full:break
            tag,name,r=line.split(b' ',2)
            nets.append((tag+b' '+name+b' ',shared.setdefault(r,r)))
    cells.sort()
    hc=hashlib.sha256(b''.join(cells))
    chk(hc.hexdigest()==done['cells_sha256'] and len(cells)==done['cells'],'primitive digest')
    dsps=[x for x in cells if b' DSP48E1 ' in x]
    chk(len(dsps)==v['DSP']==len({x.split()[-2] for x in dsps}),'DSP placement count',len(dsps))
    xy=[]
    for x in dsps:
        if b'/array/' not in x:continue
        m=re.search(rb'/array/lane\[(\d+)\]\.pe\[(\d+)\].* DSP48E1 DSP48_X\d+Y\d+ ',x)
        chk(m,'array DSP name',x)
        xy.append(tuple(map(int,m.groups())))
    chk(sorted(xy)==[(i,j) for i in range(8) for j in range(8)],'8x8 DSP sites')
    if full:
        hn=hashlib.sha256()
        nets.sort()
        for key,r in nets:
            hn.update(key);hn.update(r);hc.update(key);hc.update(r)
        chk(len(nets)==done['routes'] and hn.hexdigest()==done['routes_sha256'] and hc.hexdigest()==done['footprint_sha256'],'route digest')
    return dict(placement=done['cells_sha256'],routes=done['routes_sha256'],footprint=done['footprint_sha256'],route_rehashed=full,dsp_sites=len(xy))
def source(folder,j,plan):
    cmd=data(folder/'command.json')
    chk(cmd['cmd']==j['cmd'] and cmd['id']==j['id'] and cmd['inputs']==sha(folder/'inputs.sha256'),'command mismatch')
    a=plan['cores'][j['core']]
    order=text(folder/'synth.f').splitlines()
    chk(order==a['order'] and len(order)==9 and sha(folder/'synth.f')==a['synth_f'],'synth.f')
    files={f:sha(folder/f) for f in order}
    chk(all(sha(F/a['src']/f)==files[f] for f in order) and files==a['hashes'],'nine original source files')
    nine=hashlib.sha256(b''.join(bytes.fromhex(files[f]) for f in order)).hexdigest()
    chk(nine==a['nine'],'nine digest')
    xdc=plan['constraints'][j['period']]
    chk(sha(folder/'design.xdc')==xdc['sha256']==sha(F/xdc['src']),'xdc input')
    arch='none'
    if j['scope']!='bare':
        spec=plan['shells'][j['scope']]
        arch=sha(folder/'shell.sv')
        chk(arch==spec['sha256']==sha(F/spec['src']) and '#(.EXP_MODE(1)) dut(' in text(folder/'shell.sv'),'shell source')
    tcl=(P/'impl.tcl').read_bytes()
    if j['round']=='explore':tcl=tcl.replace(b'place_design -directive Default',b'place_design -directive Explore')
    chk((folder/'impl.tcl').read_bytes()==tcl,'Tcl content')
    for line in text(folder/'inputs.sha256').splitlines():
        h,f=line.split('  ')
        chk(sha(folder/f)==h,'input file',f)
    return dict(nine=nine,shell=arch,xdc=xdc['sha256'],tcl=sha(folder/'impl.tcl'))
def check_record(folder,j,plan,full):
    done=data(folder/'done.json')
    chk(done['id']==j['id'],'job identity')
    r=source(folder,j,plan)
    if not done['completed']:return dict(r,state='NO_FINAL',rc=done['rc'],stage=done.get('stage',''),crashes=done['crashes'])
    chk(done['rc']==0 and not done['crashes'],'unexpected rc or crash')
    for n,k in [('final.dcp','final'),('route.dcp','route'),('console.log','console'),('phases.tsv','phase')]:
        chk(sha(folder/n)==done[k+'_sha256'],'artifact mismatch',n)
    r.update(final=done['final_sha256'],route_dcp=done['route_sha256'])
    phases=[x.split()[1] for x in text(folder/'phases.tsv').splitlines()]
    chk(phases=='prepare synth opt place route open_route physopt reopen fingerprint done'.split(),'phase sequence')
    log=text(folder/'console.log')
    chk('SW Build 6299465' in log and 'Vivado v2025.2' in log and 'FA_IMPLEMENTATION_COMPLETE' in log.splitlines(),'build or completion')
    chk(all("Got license for feature '"+k+"' and/or device 'xc7a35t'" in log for k in ['Synthesis','Implementation']),'license')
    chk(once(r'^FA_THREADS (\d+)$',log)==str(j['threads']),'threads')
    chk(not re.search('^(?:ERROR|CRITICAL WARNING|FATAL):',log,re.M),'critical tool message')
    desired=['synth_design -top '+j['top']+' -part xc7a35tcpg236-1 -mode out_of_context -flatten_hierarchy none'+(' -generic EXP_MODE=1' if j['scope']=='bare' else ''),
     'opt_design -directive Default','place_design -directive '+('Explore' if j['round']=='explore' else 'Default'),'route_design -directive Default',
     'open_checkpoint route.dcp','phys_opt_design -directive Default','open_checkpoint final.dcp']
    actual=[x for x in re.findall(r'^Command: (.+)$',log,re.M) if not x.startswith('report_')]
    chk(actual==desired,'implementation sequence',actual)
    folder2=folder/'reopen'
    r.update(constraints(folder2,j))
    bound=f"FA_BOUNDARY {j['scope']} {j['ns']:.3f} {r['inputs']} {r['outputs']} {r['clock_src']}"
    chk(log.splitlines().count(bound)==4 and once(r'^PRE_OR_CLR_COUNT (\d+)$',log)=='0','boundary')
    chk('Physopt postRoute' in text(folder2/'route_timing.rpt'),'wrong stage')
    t=timing(folder2/'route_timing.rpt')
    chk(t==timing(folder2/'extended.rpt')==timing(folder/'physopt/route_timing.rpt'),'timing changed on reopen')
    r.update(t)
    before=timing(folder/'route/route_timing.rpt')
    r.update(route_WNS=before['WNS'],route_WHS=before['WHS'],route_setup_bad=before['setup_bad'])
    for key,side in [('WNS','max'),('WHS','min')]:
        paths=text(folder2/f'route_paths_{side}.rpt')
        slack=float(re.search(r'Slack \(\w+\)\s*:\s*([\d.-]+)ns',paths)[1])
        chk(slack==r[key],'worst path slack',side,slack,r[key])
        for k in ['Source','Destination']:r[side+'_'+k]=re.search(k+r':\s+(\S+)',paths)[1]
    r.update(route(folder2),**resources(folder2),**drc(folder2))
    r.update(hier(folder2,r,j))
    r.update(fingerprint(folder,done,r,full))
    warnings=collections.Counter(re.findall(r'^WARNING: \[([^\]]+)\]',log,re.M))
    r['warnings']=' | '.join(f'{k}={v}' for k,v in sorted(warnings.items()))
    r['partpin_warnings']=warnings['Route 35-198']
    r['state']='PASS' if r['met'] and r['route_ok'] and r['drc_explained'] else 'FAIL'
    return r
def records(full=False):
    manifest(P/'freeze.sha256','d3842042589a91855e36d2360e9e586855606732478928c1975a2e94fdd39947')
    manifest(D/'configuration.sha256','5bfeb5b972785bc38f2c2b46f73a72aba5e8b65284645efe66952f15b71c3829')
    plan=data(P/'plan.json')
    extra=[j for j in data(D/'jobs.json') if j['kind']=='explore']
    chk(len(plan['jobs'])==45 and len(extra)==7,'matrix sizes')
    for j in plan['jobs']+extra:
        root=(D if j['round']=='explore' else P/'runs')/j['id']
        r={k:j[k] for k in ['id','point','round','core','ns','scope','threads','designated']}
        r['state']='STARTED' if root.exists() else 'NOT_STARTED'
        if (root/'done.json').is_file():
            try:r.update(check_record(root,j,plan,full))
            except Exception as e:
                r.update(state='AUDIT_ERROR',failure=str(e))
                print(j['id'],file=sys.stderr);traceback.print_exc(file=sys.stderr)
        yield r
def aggregate(rows):
    for name in dict.fromkeys(r['point'] for r in rows if r['round']!='explore'):
        first,second,single=[r for r in rows if r['point']==name and r['round']!='explore']
        chk([r['threads'] for r in [first,second,single]]==[4,4,1],'matrix')
        trials=[first,second,single]
        usable=[r for r in trials if r['state'] in ['PASS','FAIL']]
        out=dict(point=name,states=' '.join(r['state'] for r in trials),planned=3,started=sum(r['state']!='NOT_STARTED' for r in trials),
            valid=len(usable),passed=sum(r['state']=='PASS' for r in trials),distinct_routes=len({r['routes'] for r in usable}),
            distinct_layouts=len({r['placement'] for r in usable}),distinct_DCP=len({r['final'] for r in usable}))
        for key,cur in [('repeat',second),('thread1',single)]:
            if first in usable and cur in usable:
                out[key+'_same_route']=first['routes']==cur['routes']
                out[key+'_same_placement']=first['placement']==cur['placement']
        if usable:
            for k in ['WNS','WHS','WPWS','TNS','THS','TPWS','LUT','logic','LUTRAM','SRL','FF','Slice','DSP','BRAM']:
                v=[r[k] for r in usable]
                out.update({k+'_min':min(v),k+'_median':statistics.median(v),k+'_max':max(v)})
        yield out
def output(rows):
    fields=list(dict.fromkeys(k for r in rows for k in r))
    writer=csv.DictWriter(sys.stdout,fieldnames=fields)
    writer.writeheader()
    writer.writerows(rows)
if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--full',action='store_true')
    ap.add_argument('--aggregate',action='store_true')
    ap.add_argument('--strict',action='store_true')
    args=ap.parse_args()
    rows=list(records(args.full))
    output(list(aggregate(rows)) if args.aggregate else rows)
    if any(r['state']=='AUDIT_ERROR' or (args.strict and r['state'] in ('NOT_STARTED','STARTED')) for r in rows):sys.exit(1)
