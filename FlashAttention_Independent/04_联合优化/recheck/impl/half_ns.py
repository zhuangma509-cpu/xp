"""Targeted 11.5 ns rebuild with an exact, already verified 12 ns sibling for reference."""
import json, re, shutil, subprocess, sys
from pathlib import Path
from verify import ROOT, P, mark, load, nine, sha, SOURCES, audit, period, ooc
def reference(key):
    assert key in ('guard309','guard')
    return ROOT/('guard309_12' if key=='guard309' else 'guard12')/key
def check(key,out):
    prior=reference(key)/'fresh12/ooc/p14'
    period.check(prior/'active.xdc',prior/'checks.rpt',12)
    assert (out/'p14/active.xdc').read_bytes()==(prior/'active.xdc').read_bytes().replace(b'12.000',b'11.500')
    counts=dict(re.findall(r'checking (\w+) \((\d+)\)',audit.txt(out/'p14/checks.rpt')))
    assert len(counts)>=12 and set(counts.values())=={'0'}
def run(key):
    assert Path.cwd().parent==ROOT and sys.argv[2]=='11.5'
    src=reference(key)
    assert audit.txt(src.parent/'driver.log').endswith('FINISHED\n')
    stable=(ROOT/'g309/guard309' if key=='guard309' else P/'recheck/split/guard')
    m=mark(src/'design')
    assert m==mark(stable/'design')==load(src/'config.json')['sha256']
    for test in ('full','smoke','teacher'):assert load(stable/test/'pass.json')['sha256']==m
    for f in ooc.REF.glob('*.tcl'):assert sha(f)==sha(src/'design/vivado'/f.name)
    src12=src/'fresh12/ooc'
    assert audit.met(audit.timing(src12/'reopen/route_timing.rpt'))
    leaf=Path.cwd()/key/'fresh11.5'
    d=leaf/'design'; out=leaf/'ooc'
    out.mkdir(parents=True)
    shutil.copyfile(src/'config.json',leaf.parent/'config.json')
    shutil.copytree(src/'design',d)
    assert mark(d)==m
    changes={}
    for name in ('design.xdc','vivado/ooc.tcl'):
        f=d/name
        x=f.read_bytes()
        assert x.count(b'14.000')==1
        f.write_bytes(x.replace(b'14.000',b'11.500'))
        changes[name]=sha(f)
    argv=['vivado','-mode','batch','-source',str(d/'vivado/ooc.tcl')]
    inputs=dict(original=m,period=11.5,changes=changes,command=argv,reference12=sha(src12/'result.dcp'))
    (out/'inputs.json').write_text(json.dumps(inputs,indent=2,ensure_ascii=False))
    print('REBUILD',key,nine(m),inputs['reference12'])
    with (out/'console.log').open('w') as log:subprocess.run(argv,cwd=out,stdout=log,stderr=subprocess.STDOUT,check=True)
    assert 'COMPLETE reports only.' in audit.txt(out/'console.log')
    assert all(sha(d/f)==v for f,v in m.items() if f!='design.xdc')
    check(key,out)
    x=audit.timing(out/'reopen/route_timing.rpt')
    assert x==audit.timing(out/'p14/extended.rpt')
    print('REOPEN',key,11.5,sha(out/'result.dcp'),x,'MET' if audit.met(x) else 'VIOLATED')
if __name__=='__main__':run(sys.argv[1])
