"""Standalone secondary check of replay argument, pre-physopt design and raw crash/success evidence."""
from pathlib import Path
import csv,json,re,hashlib,sys
P=Path(__file__).resolve().parents[1]
D=P/'diagnostic'
O=P.parents[2]/'04_联合优化'
def read(p):return p.read_text()
def digest(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def leafs(p):
    s=read(p)
    assert 'Segmentation fault' in s
    return [r.split('.so(',1)[1].rsplit(') [0x',1)[0] for r in s.splitlines() if 'libxv_' in r and '.so(' in r][:3]
def summ(p):
    rows=read(p).split('Design Timing Summary')[-1].splitlines()
    line=next(rows[i+2] for i,r in enumerate(rows) if r.strip().startswith('WNS(ns)'))
    fields=line.split()
    assert len(fields)==12
    return {n:x for n,x in zip('WNS TNS fail endpoints WHS THS hold_fail hold_end WPWS TPWS width_fail width_end'.split(),fields)}
def one(pat,s):
    hits=re.findall(pat,s,re.M)
    assert len(hits)==1,(pat,hits)
    return hits[0]
def inspect(j):
    run=D/j['id']
    a=j['archive']
    old=O/(a['path']+'.dcp')
    label=run.name
    selector={'standard':'-directive Default','pin':'-critical_pin_opt','place':'-placement_opt','route':'-routing_opt','restruct':'-restruct_opt','critical':'-critical_cell_opt'}[label[:-1]]
    assert digest(old)==digest(run/'route.dcp')==a['route_dcp']
    assert digest(run/'fault.tcl')==digest(D/'fault.tcl')
    assert digest(O/a['log'])==a['sha256']
    pre=summ(run/'before/route_timing.rpt')
    assert pre==summ(old.parent/'route/route_timing.rpt')
    console=read(run/'console.log')
    cmd=one(r'^Command: phys_opt_design (.+)$',console)
    assert cmd==selector
    cpus=one(r'phys_opt_design using a maximum of (\d+) CPUs',console)
    assert cpus==label[-1]
    raw=read(old.parent/'console.log').split('Command: phys_opt_design -directive Default')[-1]
    fingerprint=r'Phase 1 Physical Synthesis Initialization \| Checksum: (\w+)'
    check=one(fingerprint,console)
    assert one(fingerprint,raw)==check
    done=json.loads(read(run/'done.json'))
    row=dict(id=j['id'],cmd=cmd,CPU_limit=cpus,input_sha256=digest(old),initial=check,rc=done['rc'],
            WNS_in=pre['WNS'],TNS_in=pre['TNS'],setup_bad_in=pre['fail'],WHS_in=pre['WHS'],
            console_sha256=digest(run/'console.log'))
    assert row['console_sha256']==done['console_sha256']
    if done['rc']==139:
        assert not (run/'diagnostic.dcp').exists()
        f,=run.glob('hs_err_pid*.log')
        hits=leafs(f)
        assert len(hits)==3 and digest(f)==done['crashes'][f.name]
        row.update(status='SIGSEGV',same_3_frames=hits==leafs(O/a['log']),stack_sha256=digest(f),stack=' <- '.join(hits))
    elif done['completed']:
        assert digest(run/'diagnostic.dcp')==done['final_sha256'] and 'DIAG_REOPEN_COMPLETE' in console.splitlines()
        changed=re.findall(r'^\| +Critical Path +\|[^|]*\|[^|]*\|[^|]*\|[^|]*\| +(\d+) +\|',console,re.M)
        ending=re.findall(r'Ending Physical Synthesis Task \| Checksum: (\w+)',console)
        s=summ(run/'after/route_timing.rpt')
        row.update(status='REOPENED',WNS_out=s['WNS'],TNS_out=s['TNS'],setup_bad_out=s['fail'],WHS_out=s['WHS'],
                   opt_count=' '.join(changed),checksum_after=' '.join(ending),diagnostic_sha256=done['final_sha256'])
    else:row['status']='OTHER_FAILURE'
    return row
assert __debug__
jobs=[j for j in json.loads(read(D/'jobs.json')) if j['kind']=='fault']
if len(sys.argv)>1:jobs=jobs[:int(sys.argv[1])]
assert all((D/j['id']/'done.json').exists() for j in jobs)
rows=[inspect(j) for j in jobs]
out=csv.DictWriter(sys.stdout,fieldnames=list(dict.fromkeys(k for r in rows for k in r)))
out.writeheader();out.writerows(rows)
