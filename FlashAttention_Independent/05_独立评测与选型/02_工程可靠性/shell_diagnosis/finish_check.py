"""Compact verification and control witnesses. Prints JSON, no edits to evidence."""
from inside import *
import csv
root=A/'results'
def table(n):return list(csv.DictReader((root/(n+'.csv')).open()))
cases=table('cases')
assert len(cases)==30,len(cases)
timed=[q for q in cases if q['variant'] in ('fast_min','slow_max')]
base=[q for q in cases if q['variant']=='base']
assert len(timed)==8 and len(base)==4
assert all(q['matched_prefix']==q['rows'] and not int(q['warnings']) for q in timed+base)
assert all(q['state_BE_nonidentical']=='0' and q['phase_valid']=='True' for q in cases)
warned=[q['point']+'/'+q['variant'] for q in cases if int(q['warnings'])]
assert set(warned)=={'guard6_overlap_12/slow_'+key for key in ('all','core','ready','pending')}
assert all(q['reads']=='192' and q['writes']=='64' and q['unknown']=='0' for q in base)
raw=[];visibility=[];maxgroup=0
for row in cases:
    t=row['point'];ev=row['variant'];d=A/t/ev
    m=read(d.parent/'map.json')
    ctrl=m['heads']
    trace=(d/'state.txt').read_text().splitlines()
    final=trace[-1]
    if (d/'summary.json').is_file():
        maxgroup=max(maxgroup,read(d/'summary.json')['peak'])
    if ev=='skip_abort':assert int(row['first_host_difference'])==int(row['limit_tick'])
    if 'overlap' in t:
        def value(p):return final[m['drivers'].index(p)]
        rec={k:value(k+'/O') for k in ('host_ready_INST_0_i_3','host_ready_INST_0_i_10','host_ready_INST_0','pending_i_2')}
        rec['match']=value('host_ready_INST_0_i_2/CO[3]')
        rec['readable_sources_I0_first']=''.join(value(m['cells']['host_ready_INST_0_i_3']['inputs']['I'+str(i)]) for i in range(5))
        visibility.append(dict(point=t,variant=ev,**rec))
    if row not in timed:continue
    assert row['host']=='100' and row['writes']=='0'
    target=read(N/'fixtures'/t/ev/'result.json')
    assert target['status']=='FAIL' and target['negative_count']==1
    assert int(row['limit_tick'])==target['first_difference']['index']//2
    assert row['expected_host']==('011' if 'orig' in t else '101')
    for state in trace[6436:]:
        def val(k):return state[m['drivers'].index(ctrl[k])]
        assert val('wr')=='0'
        if 'overlap' in t:assert all(val(k)=='0' for k in ctrl if k.startswith(('pkt','pending','fault','cursor')))
        assert all(state[m['drivers'].index('dut/head_reg['+str(i)+']/Q')]=='0' for i in range(6))
    raw.append([t,ev,int(row['matched_prefix'])])
for path in (A/'guard6_overlap_12').glob('slow_*/simulate.log'):
    lines=[q for q in path.read_text().splitlines() if q.startswith('WARNING:')]
    if lines:assert len(lines)==2 and all('live_reg[0]' in q and '20454000' in q for q in lines)
sysout=dict(cases=len(cases),base=len(base),timed=len(timed),perturbations=len(cases)-len(base)-len(timed),prefix_rows=sum(z[-1] for z in raw),
    original_time_references=raw,warned=warned,highest_recorded_cgroup_peak_bytes=maxgroup,overlap_outputs=visibility)
print(json.dumps(sysout,indent=2))
