"""Implement an independently smoke-tested split candidate, using a readonly source directory."""
from pathlib import Path
import json, shutil, sys
from verify import ROOT,P,bench,load,mark,nine,sha,SOURCES,ooc,audit,period

def stage_candidate(key,cycles):
    assert Path.cwd().parent==ROOT and key.isidentifier()
    a=P/'recheck/split'/key
    c=load(a/'config.json');s=load(a/'smoke/pass.json')
    assert c['name']==s['name']==key and s['mode']==c['mode'] and s['last']==c['cycles']==cycles
    assert s['order']==c['order'] and s['writes']==bench.schedule(c['first'],s['order'])[1]
    assert s['complete']>=4 and s['cut']>=1 and s['cold']>=3 and s['adjacent']>=1
    m=mark(a/'design')
    assert s['sha256']==c['sha256']==m
    d=Path.cwd()/key
    d.mkdir()
    shutil.copytree(a/'design',d/'design')
    shutil.copyfile(a/'config.json',d/'config.json')
    shutil.copyfile(a/'smoke/pass.json',d/'smoke_match.json')
    assert mark(d/'design')==m
    print('INPUT',key,cycles,nine(m),s['first'],s['last'],sha(d/'config.json'),sha(d/'smoke_match.json'))
    for f in ooc.REF.glob('*.tcl'):assert sha(f)==sha(d/'design/vivado'/f.name)
    return d
def impl(key,cycles,p):
    d=stage_candidate(key,cycles)
    if p==14:
        assert ooc.run(key,root=Path.cwd())
        out=d/'ooc'
    else:
        period.T=Path.cwd()
        period.build(key,p)
        out=d/f'fresh{p}/ooc'
    period.check(out/'p14/active.xdc',out/'p14/checks.rpt',p)
    x=audit.timing(out/'reopen/route_timing.rpt')
    assert x==audit.timing(out/'p14/extended.rpt')
    print('REOPEN',key,p,sha(out/'result.dcp'),x,'MET' if audit.met(x) else 'VIOLATED')
if __name__=='__main__':impl(sys.argv[1],int(sys.argv[2]),int(sys.argv[3]))
