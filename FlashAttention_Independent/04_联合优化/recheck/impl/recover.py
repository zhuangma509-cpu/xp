"""Single-thread reimplementation diagnostic. Preserve the original post-route crash."""
import shutil, subprocess, json, sys, re
from pathlib import Path
from verify import ROOT,P,load,mark,nine,sha,ooc,period,audit,restore,SOURCES
key='ram_xor'
assert sys.argv[1:]==[key,'14'] and Path.cwd().parent==ROOT
old=ROOT/'ram_xor14/ram_xor/ooc'
assert 'Abnormal program termination (11)' in audit.txt(old/'console.log')
assert 'HAPSPathLenReduct' in audit.txt(old/'hs_err_pid896343.log')
assert sha(old/'route.dcp')=='a56d10f19e28c28462f67ad8ded262a64d305d0eca8299af797556d5dc7eb291'
d=restore(key)
f=d/'vivado/ooc.tcl'
a=f.read_bytes()
assert a.count(b'set_param general.maxThreads 4')==1
f.write_bytes(a.replace(b'set_param general.maxThreads 4',b'set_param general.maxThreads 1'))
out=d.parent/'ooc'
out.mkdir()
cmd=['vivado','-mode','batch','-source',str(f)]
m=mark(d)
assert m==load(old/'inputs.json')['sha256']
(out/'inputs.json').write_text(json.dumps(dict(sha256=m,tcl={t.name:sha(t) for t in (d/'vivado').glob('*.tcl')},command=cmd,EXP_MODE=1,threads=1,failed_route=sha(old/'route.dcp')),indent=2,ensure_ascii=False))
print('ONE_THREAD',nine(m),sha(f),sha(old/'route.dcp'))
with (out/'console.log').open('x') as log:subprocess.run(cmd,cwd=out,stdout=log,stderr=subprocess.STDOUT,check=True)
assert 'COMPLETE reports only.' in audit.txt(out/'console.log') and mark(d)==m
period.check(out/'p14/active.xdc',out/'p14/checks.rpt',14)
x=audit.timing(out/'reopen/route_timing.rpt')
assert x==audit.timing(out/'p14/extended.rpt')
print('REOPEN',key,14,sha(out/'result.dcp'),x,'MET' if audit.met(x) else 'VIOLATED')
