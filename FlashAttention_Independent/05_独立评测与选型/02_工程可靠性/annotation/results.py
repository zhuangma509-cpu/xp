"""Recompute statistics from raw event streams. No simulator return status is treated as evidence of pass."""
from runner import *
from collections import defaultdict,Counter
import csv
check()
def table(name,rows):
    with (B/(name+'.csv')).open('x') as f:
        g=csv.DictWriter(f,fieldnames=list(rows[0]));g.writeheader();g.writerows(rows)
def load(path):return json.loads(path.read_text())
def sim(d):return (d/'sim.log').read_text()
def opt(p):return p.read_text() if p.exists() else ''
groups=['pilot','xcorr','corners','reach','negative','retained','ordinary','scalar','mux','challenge','precondition','mux_reset']
allruns=[];err=[]
def status(d):
    c=opt(d/'compile.log');e=opt(d/'elab.log');s=opt(d/'sim.log')
    r=load(d/'return.json')
    if any(r.values()):err.append(str(d.relative_to(A)))
    return dict(case=str(d.relative_to(A)),compile=r['compile'],elab=r.get('elab'),make=r.get('make'),sim=r.get('sim'),
                compile_warnings=c.lower().count('warning:'),elab_codes=' '.join(k+'x'+str(n) for k,n in sorted(Counter(re.findall(r'\[XSIM (43-\d+)\]',e)).items())),
                runtime_timing_warning=s.count('Timing violation in scope'),runtime_sdf_warning=s.count('SDF WARNING'),runtime_sdf_error=s.count('SDF ERROR'),
                command_log=str((d/'commands.txt').relative_to(A)))
for group in groups:
    for p in sorted((A/group).glob('*/return.json')):allruns.append(status(p.parent))
table('commands',allruns)
print('processes',len(allruns),'nonzero',err)
rows=[];traces={};direct=[]
for group in ['xcorr','corners','reach']:
    for p in sorted((A/group).glob('*/sim.log')):
        d=p.parent
        if 'checks' in d.name:continue
        events=defaultdict(list)
        for k,t,v in re.findall(r'^OBS (\w+) (\d+) (\w)$',sim(d),flags=re.M):
            events[k].append((int(t),int(v)))
        assert sim(d).count('END_LANE')==1 and 'Timing violation' not in sim(d)
        clocks=[120000,130000,140000,150000]
        dt={}
        delayed='shift' in d.name and ('solo' not in d.name or 'solo0' in d.name)
        for k,ev in events.items():
            assert len(ev)==4
            expected=[0,1,0,1] if k=='EARLY' and delayed else [1,0,1,0]
            assert [v for t,v in ev]==expected,(p,k,ev)
            rel=[t-z for (t,v),z in zip(ev,clocks)]
            assert len(set(rel))==1
            dt[k]=rel[0]
        traces[d.name]=dt
        warn=opt(d/'elab.log')
        if '_probe' in d.name and group!='reach' and 'none' not in d.name and 'bypass' not in d.name:
            assert warn.count('[XSIM 43-3452]')==1 and warn.count('WARNING:')==1 and '[XSIM 43-3431]' in warn
            idx=0 if '_min-' in d.name else 2
            sdf=(d/'sample.sdf').read_text()
            wires=[re.findall(r'\(\s*([0-9:.]+)\)',l) for l in sdf.splitlines() if 'INTERCONNECT' in l]
            assert len(wires)==3 and all(r[0]==r[1] for r in wires)
            vals=[float(r[0].split(':')[idx]) for r in wires]
            got=[dt['FD']-dt['FO'],dt['MI']-dt['MQ'],dt['LI']-dt['LQ']]
            assert dt['FDL']==dt['FD'] and got==list(map(int,vals)),(d,vals,got)
            measures=[dt['FO'],dt['F']-(4000 if delayed else 700),dt['MQ'],dt['M']-dt['MI'],dt['LQ'],dt['L']-dt['LI']]
            def value(b,pin):
                line=next(l for l in b.splitlines() if '(IOPATH '+pin+' ' in l)
                numbers=re.findall(r'\(\s*([0-9:.]+)\)',line)
                assert len(numbers)==2 and numbers[0]==numbers[1]
                return int(float(numbers[0].split(':')[idx]))
            keys=['active_i_1','active_reg','core/math[3].history/addend_reg[2]','core/math[3].history/c[3]_i_3','valid_reg[9]','valid[9]_i_1']
            cells={re.search(r'INSTANCE (.*)\)',b).group(1).replace(chr(92),''):b for b in sdf.split('(CELL \n')[1:]}
            declared=[value(cells[k],pin) for k,pin in zip(keys,['I5 O','C Q','C Q','I0 O','C Q','I5 O'])]
            assert measures==declared,(p,measures,declared)
            direct.append(dict(case=d.name,wire_declared='/'.join(map(str,vals)),wire_measured='/'.join(map(str,got)),
                               iopath_declared='/'.join(map(str,declared)),iopath_measured='/'.join(map(str,measures)),events_per_path=4))
        rows.append(dict(case=str(d.relative_to(A)),three_open_levels=int('open' in d.name),skip_warning=warn.count('43-3477'),reported_success=warn.count('43-3452'),
                first_lut=dt.get('FO'),first_data=dt.get('FD'),first_capture=dt['F'],middle_ff=dt.get('MQ'),middle_input=dt.get('MI'),middle_output=dt['M'],
                last_ff=dt.get('LQ'),last_input=dt.get('LI'),last_output=dt['L'],early=''.join(str(v) for t,v in events['EARLY']),late=''.join(str(v) for t,v in events['LATE'])))
table('lane',rows);table('direct',direct)
for mode in ('slow_max','fast_min'):
    for label in ('_probe','_shift_probe'):
        assert traces[mode+'-open'+label]==traces[mode+'-closed'+label]
        a=A/('xcorr' if mode=='slow_max' else 'corners')
        x=a/(mode+'-open'+label);y=a/(mode+'-closed'+label)
        assert (x/'bench.v').read_bytes()==(y/'bench.v').read_bytes()
        assert (x/'sample.sdf').read_text()+')\n)\n)\n'==(y/'sample.sdf').read_text()
for suffix in ('','_shift'):
    assert traces['anchor'+suffix]==traces['open_anchor'+suffix]
    for k in ('F','M','L'):
        assert traces['anchor'+suffix][k]==traces['slow_max-open'+suffix+'_probe'][k]
for kind in ('badwire','badpin'):
    assert traces['anchor_'+kind]['L']==traces[kind+'_probe']['L']==486
for k in ('badsrc_probe','badsrcpin_probe','othersrc_probe','anchor_badsrc'):
    assert traces[k]['L']==1024
for k in ('anchor_badcell','badcell_probe'):
    assert traces[k]['F']==800
for k in ('slow_max-open','slow_max-closed','outerprobe'):
    assert traces[k]['M']==778
for k in ('anchor','alias','innerprobe','debug'):
    assert traces[k]['M']==1142
print('lane',len(rows),'nine-path checks',len(direct))
def violations(s):
    rows=[]
    for l in s.splitlines():
        if 'Timing violation' not in l:continue
        ff=re.search(r'head_reg\[(\d+)\]',l)
        kind=re.search(r'\$(\w+) violation detected',l).group(1)
        time=int(re.search(r' Time: (\d+) ps',l).group(1))
        lim=int(re.search(r' Limit: (-?\d+) ps',l).group(1))
        rows.append((ff.group(1) if ff else None,kind,time,lim))
    return rows
fields=[]
for p in sorted([*(A/'xcorr').glob('*checks*/sim.log'),*(A/'corners').glob('*checks*/sim.log')]):
    s=p.read_text();d=p.parent
    assert s.count('END_CHECKS 1 1')==1
    hits=violations(s)
    if not ('_none' in d.name or '_xform' in d.name):
        assert len(hits)==(11 if d.name.startswith('slow') else 3)
        for i,k,t,lim in hits:
            if k in ('period','width'):
                assert i==('1' if 'swap' in d.name else '2') and t in (125200,125400)
            else:assert t in (137930,149000) and k in ('setup','hold')
    fields.append(dict(case=d.name,pulses1=sum(x[0]=='1' and x[1] in ('period','width') for x in hits),pulses2=sum(x[0]=='2' and x[1] in ('period','width') for x in hits),
                       setup=sum(x[1]=='setup' for x in hits),hold=sum(x[1]=='hold' for x in hits),total=len(hits)))
table('checks',fields)
rows=[];grid_counts=Counter()
for p in sorted((A/'negative').glob('*-*/sim.log')):
    d=p.parent
    mode,kind=d.name.split('-')
    assert sim(d).count('GRID_END')==1
    for case in sim(d).split('\nTEST ')[1:]:
        actual,u,t=case.splitlines()[0].split()
        assert actual==kind
        u=int(u);t=int(t)
        hs=violations(case)
        for i in ['1','2']:
            sel=[(k,w,h) for f,k,w,h in hs if f==i]
            words=Counter(k for k,w,h in sel)
            if kind=='pulse':
                expect=(500 if mode=='slow_max' else 435)
                assert words==Counter(width=2,period=1) if i=='2' and u<expect else not words
                assert all((lim==expect and k=='width') or (lim==2*expect and k=='period') for k,w,lim in sel)
            elif kind=='data':
                lim=({'1':241,'2':225} if mode=='slow_max' else {'1':94,'2':93})[i]
                assert words['hold']==int(u<lim)
            else:
                lim=(428 if mode=='slow_max' else 89)
                assert words['setup']==int(u<lim)
            grid_counts[kind]+=1
            rows.append(dict(field=mode,kind=kind,separation_ps=u,ff=i,width=words['width'],period=words['period'],setup=words['setup'],hold=words['hold'],printed_limits_ps='/'.join(f'{k}={h}' for k,w,h in sel)))
table('grid',rows)
print('grids',grid_counts)
rows=[]
for p in sorted((A/'retained').glob('*/sim.log')):
    d=p.parent
    s=sim(d)
    e=(d/'elab.log').read_text()
    assert e.count('WARNING:')==1 and '[XSIM 43-3452]' in e
    for e0 in ['QP 120434 000000000006','QA 121188 1','QD 121190 1','QS 171472 1','BEFORE 190000 1 1 1 000000000006']:
        assert e0 in s
    words=Counter((k,lim) for _,k,w,lim in violations(s))
    ramd=sum('RAMD32.v' in l for l in s.splitlines() if 'Timing violation in scope' in l)
    rams=sum('RAMS32.v' in l for l in s.splitlines() if 'Timing violation in scope' in l)
    assert ramd==rams==words['width',1250]//2
    if 'baseline' in d.name:
        assert not words and 'MACRO_END 198400 1 1 1 000000000006' in s
    else:
        assert words==Counter({('width',1250):4,('width',980):2,('period',2154):1})
        assert 'MACRO_END 198400 x x 1 xxxxxxxxxxxx' in s
    rows.append(dict(case=d.name,RAMD32_width=ramd,RAMS32_width=rams,SRL16E_width=words['width',980],DSP48E1_period=words['period',2154],final=s.split('MACRO_END ')[1].splitlines()[0]))
table('macros',rows)
print('macro pairs',len(rows)//2)
# Cross-simulator ordinary logic. Compare scalar delays and timing violation observations separately.
rows=[]
for p in sorted([*(A/'ordinary').glob('*/sim.log'),*(A/'scalar').glob('*ordinary*/sim.log'),A/'scalar/vl_override/sim.log']):
    d=p.parent
    s=sim(d)
    assert 'ORDINARY_END' in s
    def lag(key):
        t=[int(v)-5000*(j+1) for j,v in enumerate(re.findall(r'^'+key+r' (\d+) [01]$',s,re.M))]
        assert len(t)==4 and len(set(t))==1
        return t[0]
    iv=d.name.startswith('iv_');vl=d.name.startswith('vl_')
    expected=(0,0) if vl else (47,94) if d.name.endswith('_no') else (124,274) if iv or 'iopath' in d.name else (124,952)
    assert (lag('TAP'),lag('ENDPOINT'))==expected
    assert s.count('Timing violation in scope')==(0 if iv or vl else 5)
    rows.append(dict(case=str(d.relative_to(A)),tap=lag('TAP'),endpoint=lag('ENDPOINT'),clock_data_alerts=s.count('Timing violation in scope'),
                     interconnect_unsupported='INTERCONNECT not supported' in s,sdf_error='SDF ERROR' in s))
table('ordinary',rows)
for eng in ('iv','x'):
    s=sim(A/f'scalar/{eng}_scalar_cal')
    assert re.findall(r'^(O[01] \d+ [01])$',s,re.M)==['O0 5222 0','O1 5334 1','O0 10223 1','O1 10400 0','O1 15205 1','O1 20407 0']
fixture=A.parents[2]/'04_联合优化/recheck/sdf_review/run1/plain_ug900/xsim.log'
rows=[]
for p in [fixture,A/'scalar/x_scalar_series/sim.log',A/'scalar/iv_scalar_series/sim.log',*sorted((A/'precondition').glob('*/sim.log'))]:
    s=p.read_text()
    initial_errors=s.count('FAIL_INIT')
    assert s.count('REVIEW_END')==1
    if p==A/'scalar/x_scalar_series/sim.log':
        assert initial_errors==10918 # First replay invalid. Count it, keep it out of usable comparisons.
    else:
        assert not initial_errors
    for k,want,n in [('1','00',12000),('2','11',26093),('3','00',12000)]:
        data=re.findall(r'^DATA '+k+r' (\d+) ([01xz]{2})$',s,re.M)
        assert [int(i) for i,v in data]==list(range(n))
        hist=Counter(v for i,v in data)
        rows.append(dict(case=os.path.relpath(p,A),aggregate_init_errors=initial_errors,valid_initialization=not initial_errors,lane=k,total=n,expected=want,wrong=n-hist[want],unknown=sum(v for q,v in hist.items() if 'x' in q or 'z' in q),
                         histogram=' '.join(f'{q}={v}' for q,v in sorted(hist.items()))))
table('scalar',rows)
print("scalar rows",len(rows))
# Verify full sample enumeration and period/condition sensitivity.
pred=load(A/'challenge/predictions.json')
plan={v['name']:v for v in pred}
assert len(plan)==18
rows=[];bad=[]
def ranges(values):
    ans=[]
    for x in sorted(set(values)):
        if not ans or ans[-1][1]+1<x:ans.append([x,x])
        else:ans[-1][1]=x
    return ','.join(f'{lo}..{hi}' for lo,hi in ans)
for p in sorted([*(A/'mux').glob('*/sim.log'),*(A/'challenge').glob('*/sim.log'),*(A/'mux_reset').glob('*/sim.log')]):
    d=p.parent;s=p.read_text()
    iv=d.name.startswith('iv_')
    if not iv:
        e=(d/'elab.log').read_text()
        assert e.count('WARNING:')==1 and 'XSIM 43-3452' in e
    assert 'MUX_END' in s and 'Timing violation' not in s
    values=re.findall(r'^TRUTH (\d) (\w) (\w)$',s,re.M)
    assert len(values)==8
    for i,u,v in values:
        assert str((0xb8>>int(i))&1)==u and v==('z' if iv else u)
    callouts=defaultdict(list)
    count=unknown=match=0
    invalid_pre=[]
    if d.name in plan:
        meta=plan[d.name]
        a,b,limit=meta['t0'],meta['t2'],meta['p']
    else:
        a,b=(117,149) if 'slow' in d.name else (49,44)
        limit=(0 if 'None' in d.name else int(d.name.split('_')[-1]))
    visited=set()
    assert s.count('\nPRE ')==808
    for seg in s.split('\nPRE ')[1:]:
        pre=seg.splitlines()[0].split()
        sl,q,early,gap=map(int,pre[:4])
        u,v=pre[4:6];t=int(pre[6])
        assert v==('z' if iv else u)
        if u!=str(1-q):invalid_pre.append((sl,q,early,gap,u))
        tail=seg.split('POST ',1)[1].splitlines()[0].split()
        assert pre[:4]==tail[:4] and int(tail[-1])==t+gap+1000
        post,other=tail[4:6]
        assert (sl,q,early,gap) not in visited
        visited.add((sl,q,early,gap));count+=1
        assert other==('z' if iv else post)
        sel,unsel=(a,b) if sl else (b,a)
        hit=bool(early and 0<gap<unsel and 0<gap+sel-unsel<limit)
        if d.name in plan:
            assert hit==bool(early and gap in meta['X_if_earlier_dormant'][sl])
        if not early and u==str(1-q):
            edge=int(re.search(r'^P (\d+) [01]$',seg,re.M).group(1))
            assert edge-t-gap==sel,(p,sl,q,early,gap,sel,edge-t-gap)
        if post=='x':
            unknown+=1
            callouts[sl,q,early].append(gap)
        if post==('x' if hit and not iv else str(q)):match+=1
        else:bad.append(dict(case=d.name,sl=sl,edge=q,dormant=early,d=gap,p=post))
    assert len(visited)==808
    if d.parent.name=='challenge' and d.name.startswith('t0_59_t2_107_p_88'):
        assert invalid_pre==[(1,1,0,0,'x')]
    else:
        assert not invalid_pre,(d,invalid_pre[:5])
    assert not any(callouts[sl,q,0] for sl in (0,1) for q in (0,1))
    assert all(callouts[sl,0,1]==callouts[sl,1,1] for sl in (0,1))
    rows.append(dict(case=str(d.relative_to(A)),t0_ps=a,t2_ps=b,limit_ps=limit,total=count,X=unknown,sel0=ranges(callouts[0,0,1]),
                     sel1=ranges(callouts[1,0,1]),misses=count-match,invalid_pre=len(invalid_pre)))
table('mux',rows)
dump(B/'mux_exceptions.json',bad)
challenge=[r for r in rows if r['case'].startswith('mux_reset/t0_')]
assert len(challenge)==18 and len(rows)==50
assert all(v['invalid_pre']==0 for v in challenge)
out=dict(cases=len(allruns),exits_nonzero=err,direct_sets=len(direct),wire_pin_observations=3*4*len(direct),iopath_observations=6*4*len(direct),
         mux_rows=len(rows),challenge_points=sum(r['total'] for r in challenge),challenge_X=sum(r['X'] for r in challenge),
         challenge_disagreements=sum(r['misses'] for r in challenge),all_mux_model_exceptions=len(bad))
print(out)
dump(B/'overview.json',out)
