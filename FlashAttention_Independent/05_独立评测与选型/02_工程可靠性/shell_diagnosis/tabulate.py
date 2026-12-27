"""Retain diagnostic warnings and compare every visible control beat; no functional signoff."""
from inside import *
from functools import lru_cache
import csv
MORE=['guard6_orig_12','guard307_overlap_12']
def words(p):return [r.lower().split() for r in p.read_text().splitlines()]
def writer(out,name,rows):
    with (out/name).open('x') as f:
        w=csv.DictWriter(f,list(dict.fromkeys(k for r in rows for k in r)),lineterminator='\n')
        w.writeheader();w.writerows(rows)
def verify(h):
    for line in (h/'inputs.sha256').read_text().splitlines():
        sig,f=line.split('  ',1)
        assert digest(h/f)==sig,f
def work(t,trial):
    h=A/t;f=N/'fixtures'/t;d=h/trial
    m=read(h/'map.json');gv=m['drivers'];ix={p:i for i,p in enumerate(gv)}
    c=m['cells'];heads=m['heads']
    verify(d)
    expected=(h/'base/state.txt').read_text().splitlines()
    state=(d/'state.txt').read_text().splitlines()
    samples=words(d/'samples.txt')
    mode='fast_min' if trial=='fast_min' else ('func' if trial=='base' else 'slow_max')
    ref=words(f/mode/'samples.txt');gold=words(f/'func/samples.txt')
    assert samples and len(state)==len(expected)==len(samples)==len(words(f/'slow_max/samples.txt'))==len(words(f/'fast_min/samples.txt'))
    assert all(len(q)==len(gv) for q in state)
    script=words(d/'host.mem')
    orig=words(h/'host.mem')
    changed=[i for i,(x,y) in enumerate(zip(script,orig)) if x!=y]
    assert changed==([1541] if trial=='skip_abort' else [])
    for i,row in enumerate(samples):
        assert len(row)==11 and row[:2]==['be'[i%2],str(436000+i//2*12000+2000*(i%2))]
        assert row[2:8]==script[i//2][:6]
    for variant in ('rtl','func'):
        controls=words(f/variant/'samples.txt')
        assert all(x==y for x,y in zip(controls,gold))
    selected=lambda k:heads[k]
    def field(k,n):return [f'{k}[{i}]/Q' for i in reversed(range(n)) if f'{k}[{i}]/Q' in ix]
    groups={'read':field('dut/core/reads_reg',8),'returned':field('dut/core/returned_reg',8),
            'bus':[heads[k] for k in ('en','wr')],'addr':list(m['addr'].values()),
            'bank':[z for i in reversed(range(8)) for z in reversed(m['bank'][f'banks[{i}]'])],
            'valid':field('dut/valid_reg',64),'head':field('dut/head_reg',6),
            'pkt':field('pkt_reg',6),'cursor':field('cursor_reg',9),
            'status':[heads[k] for k in ('pending0','fault0') if k in heads],
            'host':[heads[k] for k in ('busy','done','host_ready')]}
    assert len(groups['bank'])==56
    def at(seq,i,name):return ''.join(seq[i][ix[g]] for g in groups[name])
    a=lambda i,name:at(state,i,name)
    b=lambda i,name:at(expected,i,name)
    end=len(samples)//2-1
    assert all(a(i,'host')==''.join(q[8:11]) for i,q in enumerate(samples))
    assert all(b(i,'host')==''.join(q[8:11]) for i,q in enumerate(gold[:len(samples)]))
    pct=next((i for i,r in enumerate(samples) if r!=ref[i][:11]),len(samples))
    if trial in ('base','slow_max','fast_min','slow_none'):
        assert pct==len(samples),(t,trial,pct)
    log=(d/'simulate.log').read_text()
    assert log.count('TRACE_END')==1
    warnings=[x for x in log.splitlines() if re.search('(?i)^fatal:|^warning:|^error:|timing violation',x)]
    if trial!='skip_abort':
        assert (d/'elaborate.log').read_text().count('SDF backannotation was successful')==int(mode!='func')
    p0=h/('post_time_fast.sdf' if mode=='fast_min' else 'post_time.sdf')
    old=p0.read_text()
    s=(d/'probe.sdf').read_text() if (d/'probe.sdf').exists() else old
    assert old.count('(')-old.count(')')==s.count('(')-s.count(')')==3
    assert old.replace('(PATHPULSE (50.0))','')==s.replace('(PATHPULSE (50.0))','')
    assert (d/'commands.txt').exists() and re.search(r'\nx?/?usr/bin/time .* xsim test -runall\n# exit=0', (d/'commands.txt').read_text())
    minus=old.count('(PATHPULSE ')-s.count('(PATHPULSE ')
    last=range(2*3218+1,len(samples),2)
    counts=Counter(a(i,'bus') for i in last)
    row=dict(point=t,variant=trial,limit_tick=end,reference=mode,matched_prefix=pct,rows=len(samples),
        changed_start=bool(changed),removed_pulses=minus,warnings=len(warnings),
        reads=counts['10'],writes=counts['11'],unknown=sum(n for k,n in counts.items() if 'x' in k or 'z' in k),
        observed_combinations=str(dict(counts)),host=a(-1,'host'),expected_host=b(-1,'host'),
        host_control_differences_ID0=sum(a(i,'host')!=b(i,'host') for i in range(2*3218,len(samples))),
        state_BE_nonidentical=sum(state[2*i]!=state[2*i+1] for i in range(end+1)),
        final_head=a(-1,'head'),final_pkt=a(-1,'pkt'),final_cursor=a(-1,'cursor'),final_pending_fault=a(-1,'status'),
        pending_fault_values='|'.join(sorted({a(i,'status') for i in last})),ending_wr=a(-1,'bus')[1],
        phase_valid=all(a(i,'bus')==a(i-1,'bus') for i in last),
        first_host_difference=next((i//2 for i in range(2*3218,len(samples)) if a(i,'host')!=b(i,'host')),None))
    if trial=='slow_none':assert digest(d/'state.txt')==digest(h/'slow_max/state.txt')
    if trial in ('slow_max','fast_min'):
        assert row['host_control_differences_ID0']==2
        assert row['first_host_difference']==end
    differences=[];control_rows=[]
    for frame,j0,last_tick in [(569,1541,1667),(0,3218,end)]:
        if changed and frame==569:continue
        first={}
        for name,gg in groups.items():
            if not gg:continue
            valid=lambda i:name not in ('addr','bank') or a(i,'bus')[0]==b(i,'bus')[0]=='1'
            wrong=[i for i in range(j0*2,last_tick*2+2) if valid(i) and a(i,name)!=b(i,name)]
            if not wrong:continue
            i=wrong[0];j=i//2
            first[name]=j
            differences.append(dict(point=t,variant=trial,frame=frame,group=name,tick=j,phase='BE'[i%2],cycle=j-j0+1,
                ps=samples[i][1],actual=a(i,name),expected=b(i,name),E_actual=a(j*2+1,name),E_expected=b(j*2+1,name),different_phases=len(wrong),
                sources=' '.join(sorted(set(p for p in gg if state[i][ix[p]]!=expected[i][ix[p]])))))
        if trial in ('slow_max','fast_min','base'):
            for j in range(j0,last_tick+1):
                i=j*2+1
                control_rows.append(dict(point=t,variant=trial,frame=frame,tick=j,cycle=j-j0+1,B_ps=samples[i-1][1],E_ps=samples[i][1],**{name:a(i,name) for name in groups}))
        for k,v in first.items():row[f'first_{k}_{frame}']=v
    return row,differences,control_rows
def main():
    out=A/sys.argv[1]
    assert out.parent==A and not out.exists()
    summary=[];diff=[];frames=[];meta=[]
    for t in tags+MORE:
        if not (A/t/'base/summary.json').exists():continue
        h=A/t;m=read(h/'map.json');f=N/'fixtures'/t
        verify(h);assert digest(h/'host.mem')==digest(f/'host.mem')
        assert set(m['inputs']).isdisjoint({'host_wdata','host_rdata'})
        core=set(m['cones']['busy'])|set(m['cones']['done'])
        deps={v for k in core for v in m['cells'][k]['inputs'].values()}
        assert all(v.rsplit('/',1)[0] in core for v in deps if '/' in v)
        pure=sorted(v for v in deps if '/' not in v)
        assert set(pure)<={'clk','start','rst_n',"1'b0","1'b1"}
        S=(h/'post_time.sdf').read_text()
        meta.append(dict(point=t,dcp=read(N/'runs'/t/'export.json')['dcp_sha256'],cells=len(m['cells']),control_cells=len(m['control']),completion_cells=len(core),completion_bounds=' '.join(pure),
            outputs=len(m['drivers']),internal_links=m['wires'],pulse_records=S.count('(PATHPULSE '),addr_sources=len(m['addr']),bank_positions=56))
        for trial in ('base','slow_max','fast_min','slow_none','skip_abort','slow_read','slow_return','slow_both','slow_counters','slow_rest','slow_core','slow_all'):
            if not (h/trial/'state.txt').is_file(): continue
            a,b,c=work(t,trial)
            summary.append(a);diff+=b;frames+=c
            print(t,trial,'controls',a['host'],a['warnings'],'r/w/x',a['reads'],a['writes'],a['unknown'],'at',*[a.get(f'first_{k}_0','-') for k in ['read','returned','bank','bus','host']])
    out.mkdir()
    for k,v in [('cases',summary),('first',diff),('ticks',frames),('cones',meta)]:writer(out,k+'.csv',v)
if __name__=='__main__':main()
