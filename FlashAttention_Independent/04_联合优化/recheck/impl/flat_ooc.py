"""Implement the full-tested flat memory variant with the same recipe."""
import shutil, sys
from pathlib import Path
from verify import ROOT,P,load,mark,nine,sha,ooc,period,audit
key='ram_flat'
assert sys.argv[1:]==[key,'14'] and Path.cwd().parent==ROOT
src=ROOT/'flatRegression'/key
d=Path.cwd()/key
h=mark(src/'design')
assert h==mark(P/'results'/key/'design')==load(src/'full/pass.json')['sha256']
assert audit.txt(src.parent/'driver.log').endswith('FINISHED\n')
shutil.copytree(src/'design',d/'design')
assert h==mark(d/'design')
print('FLAT_MATCH',nine(h),sha(src/'full/pass.json'))
assert ooc.run(key,root=Path.cwd())
out=d/'ooc'
period.check(out/'p14/active.xdc',out/'p14/checks.rpt',14)
x=audit.timing(out/'reopen/route_timing.rpt')
assert x==audit.timing(out/'p14/extended.rpt')
print('REOPEN',key,14,sha(out/'result.dcp'),x,'MET' if audit.met(x) else 'VIOLATED')
