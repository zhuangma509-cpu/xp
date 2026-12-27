"""Fixed routing clock sweep and separate full rebuild with one edited constraint."""
from audit import hist,P,T,txt,timing,met,pathdata,save,sha,usage
from ooc import B,REF,mark
import sys,re,subprocess,json,shutil
def sweep(keys):
    out=P/'control'/('sweep_'+'_'.join(keys));out.mkdir()
    argv=['vivado','-mode','batch','-source',str(P/'control/sweep.tcl'),'-tclargs']
    for k in keys:
        dcp=hist.get(k,T/k/'ooc')/'result.dcp';dest=T/k/'period'
        assert dcp.is_file() and not dest.exists(),(k,dcp,dest)
        argv.extend([str(dcp),str(dest)])
    with (out/'console.log').open('w') as f:subprocess.run(argv,cwd=out,stdout=f,stderr=subprocess.STDOUT,check=True)
    assert len(re.findall(r'^SWEPT ',txt(out/'console.log'),re.M))==len(keys)
def build(key,p):
    assert p in [11,12,13]
    src=T/key/'design'; leaf=T/key/f'fresh{p}'; d=leaf/'design';out=leaf/'ooc'
    m=mark(src);leaf.mkdir();out.mkdir()
    shutil.copytree(src,d)
    f=d/'design.xdc'
    assert f.read_bytes().count(b'14.000')==1
    f.write_bytes(f.read_bytes().replace(b'14.000',f'{p}.000'.encode()))
    f=d/'vivado/ooc.tcl'
    assert f.read_bytes().count(b'14.000')==1
    f.write_bytes(f.read_bytes().replace(b'14.000',f'{p}.000'.encode()))
    argv=['vivado','-mode','batch','-source',str(f)]
    (out/'inputs.json').write_text(json.dumps(dict(original=m,period=p,changes={str(x.relative_to(d)):sha(x) for x in [f,d/'design.xdc']},command=argv),indent=2,ensure_ascii=False))
    with (out/'console.log').open('w') as log:subprocess.run(argv,cwd=out,stdout=log,stderr=subprocess.STDOUT,check=True)
    assert 'COMPLETE reports only.' in txt(out/'console.log')
    assert all(sha(d/f)==v for f,v in m.items() if f!='design.xdc')
def check(x,checks,p):
    a=dict(re.findall(r'checking (\w+) \((\d+)\)',txt(checks)))
    assert len(a)>=12 and all(int(q)==0 for q in a.values())
    a=txt(x)
    assert [line for line in a.splitlines() if line.startswith('create_clock ')][-1]==('create_clock -period %d.000 -name clk [get_ports clk]'%p)
    assert 'set _xlnx_shared_i0 [get_ports -filter {DIRECTION == IN && NAME != clk}]' in a
    assert 'set _xlnx_shared_i1 [all_outputs]' in a
    assert 'set_property HD.CLK_SRC BUFGCTRL_X0Y16 [get_ports clk]' in a
    for i,direction in enumerate(['input','output']):
        for bound in ['min','max']:
            assert f'set_{direction}_delay -clock clk -{bound} 2.000 $_xlnx_shared_i{i}' in a
    assert not re.search(r'(?m)^\s*set_(false_path|multicycle_path|clock_groups|disable_timing)',a)
def report():
    rows=[]
    for d in sorted(T.glob('*/period')):
        key=d.parent.name
        ref=hist.get(key,T/key/'ooc')
        h=sha(ref/'result.dcp')
        assert txt(d/'dcp.sha').split()[0]==h
        for p in [14,13,12,11]:
            check(d/f'p{p}.xdc',d/f'p{p}.check',p)
            lines=re.findall(r'^clk\s+\{0.000 ([0-9.]+)\}\s+([0-9.]+)',txt(d/f'p{p}.rpt'),re.M)
            assert len(lines)==1 and (float(lines[0][0]),float(lines[0][1]))==(p/2,p)
            tm=timing(d/f'p{p}.rpt')
            if p==14:assert tm==timing(ref/'p14/extended.rpt')
            rows.append(dict(name=key,test='same_route',target=p,sta='PASS' if met(tm) else 'FAIL',**tm,**pathdata(d/f'p{p}.path'),sha256=h))
    for d in sorted(T.glob('*/fresh*/ooc')):
        if not (d/'p14/checks.rpt').is_file():continue
        p=int(d.parent.name[5:]); key=d.parent.parent.name
        check(d/'p14/active.xdc',d/'p14/checks.rpt',p)
        t=timing(d/'p14/extended.rpt')
        r=timing(d/'reopen/route_timing.rpt')
        assert t==r
        assert re.search(r'nets with routing errors\.+\s*:\s*0\b',txt(d/'reopen/route_status.rpt'))
        assert not re.search(r'(?i)\|\s*(critical warning|error)\s*\|',txt(d/'reopen/expanded_drc.rpt'))
        assert 'No valid timing exceptions found' in txt(d/'reopen/route_exceptions.rpt')
        rows.append(dict(name=key,test='rebuild',target=p,sta='PASS' if met(t) else 'FAIL',**t,**pathdata(d/'reopen/route_paths_max.rpt'),sha256=sha(d/'result.dcp'),**usage(d/'reopen/route_util_hier.rpt')))
    save('clocks.csv',rows)
    for r in rows:print(*(r[k] for k in ['name','test','target','WNS','TNS','WHS','WPWS','sta']))
if __name__=='__main__':
    if sys.argv[1]=='sweep':sweep(sys.argv[2:])
    elif sys.argv[1]=='build':build(sys.argv[2],int(sys.argv[3]))
    elif sys.argv[1]=='report':report()
    else:raise ValueError(sys.argv)
