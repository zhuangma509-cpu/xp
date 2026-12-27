"""Rebuild the old vdic isolation, which uses physical/full.log for the full protocol evidence."""
from pathlib import Path
import json, types, csv, re, sys
from verify import ROOT,P,localtmp,assemble,rebuild,load,mark,nine,sha,SOURCES,bench,ooc,period,audit
key='vdic'
assert sys.argv[1:]==['vdic','14'] and Path.cwd().parent==ROOT
src=P/'results'/key
h=mark(src/'design')
cfg=load(src/'config.json')
assert h==mark(P/'physical/designs/vdic')==cfg['sha256']==load(src/'smoke/pass.json')['sha256']
assert re.search('(?m)^PASS vdic complete=1363 aborted=94 words=697856 ',audit.txt(P/'physical/full.log'))
r=next(r for r in csv.DictReader((P/'00_交接/03_实验与任务状态.csv').read_text().splitlines()) if r['任务名称']=='整核 vdic')
assert nine(h)==r['九源SHA256']
print('VDIC_MATCH',nine(h),sha(P/'physical/full.log'))
assemble.tempfile=types.SimpleNamespace(TemporaryDirectory=localtmp)
rebuild.restore(Path.cwd(),key,set())
d=Path.cwd()/key
assert h==mark(d/'design') and cfg==load(d/'config.json')
bench.test(key,cfg['recipe']['mode'],cfg['first'],'smoke',cfg['order'],2,root=Path.cwd())
assert ooc.run(key,root=Path.cwd())
out=d/'ooc'
period.check(out/'p14/active.xdc',out/'p14/checks.rpt',14)
x=audit.timing(out/'reopen/route_timing.rpt')
assert x==audit.timing(out/'p14/extended.rpt')
print('REOPEN',key,14,sha(out/'result.dcp'),x,'MET' if audit.met(x) else 'VIOLATED')
