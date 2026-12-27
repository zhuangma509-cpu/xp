"""Paired report audit. No Vivado launch. All inputs local and read-only."""
import csv,hashlib,io,json,re
from collections import Counter
from pathlib import Path
B=Path(__file__).resolve().parent
OLD=B.parents[2]/'work/nz/fa_signoff/research/sram/impl02'
NEW=B/'impl'
BASE=B.parents[1]/'common/baseline/fa350'
CAND=B.parent/'results/guard6'
def sha(f):
    return hashlib.sha256(f.read_bytes()).hexdigest()
def check_list(folder,name):
    items={}
    for l in (folder/name).read_text().splitlines():
        val,k=l.split()
        assert sha(folder/k)==val,folder/k
        items[k]=val
    return items
def sources():
    old=check_list(OLD,'frozen.sha256')
    check_list(OLD,'flow.sha256')
    new=check_list(NEW,'inputs.sha256')
    spec=json.loads((CAND/'config.json').read_text())['sha256']
    assert len(spec)==11 and spec==json.loads((CAND/'ooc/inputs.json').read_text())['sha256']
    for k,v in spec.items():
        assert sha(CAND/'design'/k)==new[k]==v,k
        if k.startswith('rtl/'):assert sha(BASE/k)==old[k]
    assert new['impl.tcl']==sha(OLD/'impl.tcl')==sha(OLD.parent/'impl.tcl')
    assert new['shell.sv']==old['shell.sv']==sha(OLD.parent/'shell_dual.sv')
    assert new['design.xdc']==old['design.xdc']==sha(BASE/'design.xdc')
    f=(BASE/'synth.f').read_text().splitlines()
    assert len(f)==9 and (NEW/'synth.f').read_text().splitlines()==f
    assert 'set sources {'+' '.join(f)+' shell.sv}' in (NEW/'impl.tcl').read_text()
    return {k:new[k] for k in ('impl.tcl','shell.sv','design.xdc')}
def timing(path):
    lines=path.read_text().splitlines()
    at=next(i for i,l in enumerate(lines) if l.strip().startswith('WNS(ns)'))
    return dict(zip('wns tns setup_bad setup_all whs ths hold_bad hold_all wpws tpws pulse_bad pulse_all'.split(),
            [int(s) if '.' not in s else float(s) for s in lines[at+2].split()],strict=True))
def rows(path):
    return [[s.strip() for s in line[1:-1].split('|')] for line in path.read_text().splitlines() if line.startswith('|') and line.endswith('|')]
def counts(path):
    items={x[0]:[x[1],int(x[3])] for x in rows(path) if len(x)==4 and x[3].isdigit()}
    assert sum(n for _,n in items.values())==int(re.search('Checks found: *(\\d+)',path.read_text()).group(1))
    return items
def hw(d):
    hier={x[0]:list(map(int,x[2:])) for x in rows(d/'route_util_hier.rpt') if len(x)==10 and x[2].isdigit()}
    u={x[0].strip('*'):int(x[1]) for x in rows(d/'route_util.rpt') if len(x)>=2 and x[1].isdigit()}
    bks=[hier[f'banks[{i}].bank_u'] for i in range(8)]
    arr=[k for k in hier if k=='array']
    assert len(arr)==1 and hier['array'][-1]==64
    top=hier['fa_sram_top']
    assert top==[u[k] for k in ['Slice LUTs','LUT as Logic','LUT as Distributed RAM','LUT as Shift Register','Slice Registers','RAMB36/FIFO','RAMB18','DSPs']]
    assert all(x[2]==128 for x in bks)
    a=dict(zip('luts logic ram srl ff bram36 bram18 dsp'.split(),top,strict=True))
    assert a['logic']+a['ram']+a['srl']==a['luts']
    a.update(dut_luts=hier['dut'][0],banks_luts=sum(x[0] for x in bks),banks_lutram=sum(x[2] for x in bks),
             shell_logic=hier['(fa_sram_top)'][0],array_dsp=hier['array'][-1],slices=u.get('Slice',''))
    # Vivado adjusts device-level LUT totals for combining. Hierarchical subtotals
    # need not be additive after placement, so expose the gap and check its type.
    a['hier_lut_delta']=a['luts']-a['shell_logic']-a['dut_luts']-a['banks_luts']
    delta=[n-sum(r[j] for r in [*bks,hier['(fa_sram_top)'],hier['dut']]) for j,n in enumerate(top)]
    assert delta==[a['hier_lut_delta']]*2+[0]*6
    if a['hier_lut_delta']:assert 'LUT value is adjusted to account for LUT combining' in (d/'route_util.rpt').read_text()
    return a
def paths(d,mode):
    ps=re.split(r'(?m)^Slack ',(d/f'route_paths_{mode}.rpt').read_text())[1:]
    assert len(ps)==(50 if mode=='max' else 20)
    for p in ps:
        slack=float(re.search(r'\) *: *([-.0-9]+)ns',p).group(1))
        s,t=[re.search(k+r': +([^\s]+)',p).group(1) for k in ('Source','Destination')]
        data,logic,routing=map(float,re.search(r'Data Path Delay: +([.0-9]+)ns +\(logic ([.0-9]+)ns .*?route ([.0-9]+)ns',p).groups())
        levels=int(re.search(r'Logic Levels: +(\d+)',p).group(1))
        if s.startswith('host_') or t.startswith('host_'):group='host'
        elif re.search(r'banks\[\d\]\.bank_u',p):group='bank'
        elif s.startswith('dut/') and t.startswith('dut/'):group='dut'
        else:group='other'
        yield dict(source=s,destination=t,group=group,slack=slack,delay=data,logic_ns=logic,route_ns=routing,levels=levels)
def stage(d):
    text=(d/'route_util.rpt').read_text()
    assert 'Vivado v.2025.2 (lin64) Build 6299465' in text and 'xc7a35tcpg236-1' in text and 'fa_sram_top' in text
    stats=timing(d/'route_timing.rpt')
    checks=dict(re.findall(r'checking (\w+) \((\d+)\)',(d/'route_check.rpt').read_text()))
    assert len(checks)==12 and set(checks.values())=={'0'},checks
    assert 'No valid timing exceptions found.' in (d/'route_exceptions.rpt').read_text()
    assert re.search('(?m)^clk +14.000 +', (d/'route_clocks.rpt').read_text())
    p=list(paths(d,'max'));q=list(paths(d,'min'))
    assert p[0]['slack']==stats['wns'] and q[0]['slack']==stats['whs']
    status=d/'route_status.rpt'
    nets=''
    if status.exists():
        r=status.read_text()
        allnets,routed,bad=[int(re.search('of '+k+r'\.+ *: *(\d+)',r).group(1)) for k in ('routable nets','fully routed nets','nets with routing errors')]
        assert allnets==routed>0 and bad==0
        nets=routed
    return dict(**hw(d),**stats,nets=nets,**{f'max50_{g}':sum(r['group']==g for r in p) for g in ['host','bank','dut','other']},
                **{f'max50_{g}_worst':min((r['slack'] for r in p if r['group']==g),default='') for g in ['host','bank','dut','other']},
                **{f'setup_{k}':v for k,v in p[0].items() if k!='slack'},
                **{f'hold_{k}':v for k,v in q[0].items() if k!='slack'})
def run(root):
    ch=check_list(root,'checkpoints.sha256')
    log=(root/'console.log').read_text()
    assert 'INTEGRATION_COMPLETE' in log.splitlines() and 'PRE_OR_CLR_COUNT 0' in log.splitlines()
    assert (root/'timeline').read_text().splitlines()[-1]=='exit 0'
    assert not re.search('(?m)^(ERROR|CRITICAL WARNING):',log)
    stages={s:stage(root/s) for s in ['synth','opt','place','route','physopt','reopen']}
    post=stages['reopen']
    for k in 'wns tns whs ths wpws tpws luts logic ram srl ff dsp nets'.split():assert post[k]==stages['physopt'][k]
    d=root/'reopen'
    ext=timing(d/'extended.rpt')
    assert all(post[k]==v for k,v in ext.items())
    assert re.search('Enable Preset / Clear Arcs +: +Yes',(d/'extended.rpt').read_text())
    diags=counts(d/'route_drc.rpt')
    meth=counts(d/'methodology.rpt')
    with (d/'banks.tsv').open() as f:
        names=Counter(p['primitive'] for p in csv.DictReader(f,delimiter='\t'))
    assert names['RAM128X1D']==256 and names['RAMD64E']==1024
    warns=Counter(re.findall(r'(?m)^WARNING: \[([^\]]+)\]',log))
    boundary_ports=sorted(re.findall(r'(?m)^WARNING: \[Route 35-198\] Port "([^"]+)"',log))
    assert len(boundary_ports)==warns['Route 35-198']
    return stages,dict(result_sha256=ch['result.dcp'],bank_primitives=names,drc=diags,methodology=meth,
                       warning_counts=warns,unlocated_input_ports=boundary_ports,
                       timing_ok=all(post[k]>=0 for k in ('wns','whs','wpws')),extended=ext)
def write_or_verify(file,text):
    f=B/file
    if f.exists():assert f.read_text()==text,file
    else:f.write_text(text)
def main():
    assert __debug__
    inputs=sources()
    assert (OLD/'reopen/active.xdc').read_bytes()==(NEW/'reopen/active.xdc').read_bytes()
    output=[]
    audit={'same_inputs':inputs}
    for name,root in [('sync350',OLD),('guard6',NEW)]:
        stages,audit[name]=run(root)
        for s,r in stages.items():output.append(dict(design=name,stage=s,**r))
        print(name,stages['reopen'],audit[name])
    f=io.StringIO()
    w=csv.DictWriter(f,fieldnames=output[0],lineterminator='\n')
    w.writeheader();w.writerows(output)
    write_or_verify('stages.csv',f.getvalue())
    write_or_verify('audit.json',json.dumps(audit,indent=2,sort_keys=True)+'\n')
    print('PASS paired report audit')
if __name__=='__main__':main()
