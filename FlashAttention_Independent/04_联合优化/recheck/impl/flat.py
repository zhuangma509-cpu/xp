"""Run full enhanced regression for the archival short-test-only denominator memory variant."""
import types, csv, sys, hashlib, shutil
from pathlib import Path
from verify import ROOT,P,localtmp,assemble,rebuild,load,mark,nine,sha,SOURCES,bench,ooc,period,audit
key='ram_flat'
assert sys.argv[1:]==[key,'full'] and Path.cwd().parent==ROOT
src=P/'results'/key
h=mark(src/'design')
cfg=load(src/'config.json')
assert h==cfg['sha256']==load(src/'smoke/pass.json')['sha256']
r=next(r for r in csv.DictReader((P/'00_交接/03_实验与任务状态.csv').read_text().splitlines()) if r['任务名称']=='整核 ram_flat')
assert nine(h)==r['九源SHA256']
print('FLAT_MATCH',nine(h))
assemble.tempfile=types.SimpleNamespace(TemporaryDirectory=localtmp)
rebuild.restore(Path.cwd(),key,set())
d=Path.cwd()/key
assert h==mark(d/'design') and cfg==load(d/'config.json')
bench.test(key,cfg['recipe']['mode'],cfg['first'],'full',cfg['order'],4,root=Path.cwd())
s=load(d/'full/pass.json')
assert s['sha256']==h and s['complete']==1349 and s['cut']==104
raw=b''.join(f.read_bytes() for f in sorted((d/'full').glob('s*/actual.u16be')))
assert len(raw)==1349*1024
for other in ('ram_shared','ram_xor','ram_shared_xor_flat'):
 f=P/'results'/other/'full'
 assert raw==b''.join(t.read_bytes() for t in sorted(f.glob('s*/actual.u16be')))
print('SAME_OUTPUTS',len(raw)//2,hashlib.sha256(raw).hexdigest())
