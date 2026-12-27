"""Fresh period run after matching all common guard307 outputs and detecting both mutants."""
import shutil,sys
from pathlib import Path
from verify import ROOT, P, mark, load, nine, sha, SOURCES, bench, audit, period
key='guard309'
p=int(sys.argv[2])
assert Path.cwd().parent==ROOT and sys.argv[1]==key and p in (11,12)
src=ROOT/'g309'/key
check=ROOT/'g309check'
assert audit.txt(check/'driver.log').endswith('FINISHED\n')
neg=load(ROOT/'g309negative/negative.json')
assert [z['label'] for z in neg]==['lag','tie'] and all(z['exit'] for z in neg)
h=mark(src/'design')
assert nine(h)==load(check/'same_words.json')['nine']
for test in ('full','smoke','teacher','sweep'):assert load(src/test/'pass.json')['sha256']==h
d=Path.cwd()/key
shutil.copytree(src/'design',d/'design')
shutil.copyfile(src/'config.json',d/'config.json')
assert mark(d/'design')==h
print('SOURCE',nine(h),sha(check/'same_words.json'),sha(ROOT/'g309negative/negative.json'))
period.T=Path.cwd()
period.build(key,p)
out=d/f'fresh{p}/ooc'
period.check(out/'p14/active.xdc',out/'p14/checks.rpt',p)
x=audit.timing(out/'reopen/route_timing.rpt')
assert x==audit.timing(out/'p14/extended.rpt')
print('REOPEN',key,p,sha(out/'result.dcp'),x,'MET' if audit.met(x) else 'VIOLATED')
