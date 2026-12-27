"""Single read-only verification command. No Vivado, compilation or simulator in this job."""
from audit import *
import subprocess
assert sys.flags.optimize==0
for name in ['repeat','edges1','challenge','vectors3','site','row87','review','pins2']:
    folder=A/name
    for entry in r(folder/'driver.sha256').splitlines():
        sig,part=entry.split('  ',1)
        p=folder/part
        if not p.exists():p=A/part
        assert digest(p)==sig,p
    log=r(folder/'service.log')
    assert all(w in log for w in ['memory.max 1610612736','memory.swap.max 0','cpu.max 200000 100000','oom_kill 0'])
for mod in ['audit.py','paths.py']:
    subprocess.run([sys.executable,'-Bu',str(A/mod),sys.argv[1]],check=True)
for folder in ['review','pins2']:
    for name in (A/folder).iterdir():
        if name.suffix in ('.json','.csv') or name.name=='source_manifests.sha256':
            assert r(name)==r(B/name.name),name
print('ok archived inputs and all recomputed JSON and CSV reports')
assert all(entry['revised_disagreements']==0 for entry in j(B/'grid.json')['whole'])
seen=defaultdict(list)
for record in j(B/'wires.json'):
    case=record['case'];group=record['batch']
    if group=='site':
        shift=case in ('one_3','nofeedback_all','open_all','paired_all')
        want=[285,140,140,1359 if shift else 259]
        ending='0100' if shift or case=='calibrate' else '0101'
    elif case.startswith('scalar'):
        shift=case.endswith('_shift')
        want=[1826,632,893,1217] if shift else [526,132,93,117]
        ending='0100'
    else:
        shift=case.endswith('_shift')
        want=[156,122,122,1217 if shift else 117]
        ending='0100' if shift else '0101'
    assert record['total']==want and record['suffix']==ending,record
    seen[group].append(case)
assert len(seen['site'])==13 and len(seen['vectors3'])==14
print('ok site and vectors3')
d=A/'row87'; plan=j(d/'plan.json'); pins=plan['pins']
sourced=sdf(r(M/'post_time.sdf'))
base=r(d/'original/slice.sdf')
cells,links=sdf(base)
assert len(cells)==6 and len(links)==5
assert all(sourced[0][k]==v for k,v in cells.items())
assert [v for v in sourced[1] if v in links]==links
cone=evstream(W/'onset/11500/slow_max/BASE',495750)
target='core/addr[87]_INST_0_i_4/'
times=[1531,1704,2131,2268,2290]
for pin,stamp in zip(pins,times):assert cone[target+pin]==[(0,'x'),(stamp,'0')]
for i in range(4):
    assert cone[target+f'O[{i}]']==[(0,'x'),(2224 if i==3 else 2529,'0')]+([(2651,'x')] if i<2 else [])
assert len(plan['tests'])==len(plan['inputs'])==11
result=[]
for (case,delta,taps,open_end),(key,hv,hs) in zip(plan['tests'],plan['inputs']):
    x=d/case
    assert case==key and digest(x/'bench.v')==hv and digest(x/'slice.sdf')==hs
    assert r(x/'bench.v')==r(d/('original' if taps else 'no_taps')/'bench.v')
    text=base[:-4] if open_end else base
    for pin,increment in delta.items():
        assert increment==1000
        arc,=[s for s in links if s.split()[2].replace(chr(92),'')==target+pin]
        text=text.replace(arc,re.sub(r'\d+\.\d+',lambda m:f'{float(m[0])+1000:.1f}',arc))
    assert text==r(x/'slice.sdf')
    cmd=r(x/'commands.txt');sim=r(x/'xsim.stdout');el=r(x/'xelab.stdout')
    assert cmd.count('exit 0')==3 and cmd.count(th)==1 and '-pulse_e' not in cmd and '-sdfmax' in cmd
    assert el.count('43-3452')==1 and el.count('WARNING:')==el.count('43-3431')
    assert 'SW Build 6299465' in sim and 'Time resolution is 1 ps' in sim and not re.search('WARNING|ERROR|Fatal',sim)
    def hits(tag):return [[int(k),int(t),s] for k,t,s in lines(x/'xsim.stdout',tag)]
    src=hits('SRC');dst=hits('DST')
    ci='CI' in delta
    assert src==([[i,t,'0'] for i,t in enumerate(times)] if taps else [])
    assert dst==([[i,t+(1000 if i==4 and ci else 0),'0'] for i,t in enumerate(times)] if taps else [])
    changes=lines(x/'xsim.stdout','OUT')
    assert changes==[['2224','0xxx']]+([['2651','00xx'],['2788','000x'],['3529','0000']] if ci else [['2529','0000'],['2651','00xx']])
    final=changes[-1][-1]
    assert lines(x/'xsim.stdout','READ')==[['495750',final]]
    result.append(dict(case=case,source=src,destination=dst,output=changes,read=final))
assert result==j(d/'summary.json')
dump('row87',result)
print('Verified 11 row87 cases and exact match to the cone at the original setting')
