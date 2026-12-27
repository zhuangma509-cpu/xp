"""304 clock design. Reuse validated control-only extraction, event monitors, and first divergence prediction."""
from gate304 import P, xrun, Path, g
from xrun import stamp, HERE
import sys,datetime,cone,trace_all,guard_fault
out=P/sys.argv[1];out.mkdir()
model=P/'export_fast304/models'
print(datetime.datetime.now(),flush=True)
stamp(out,[Path(__file__),P/'gate304.py',HERE/'cone.py',HERE/'trace_all.py',HERE/'guard_fault.py',P/'gate304/config.json',model/'input.sha256'])
(o:=out/'slice').mkdir()
cone.extract(model,o)
dest=out/'trace'
trace_all.prepare(o,dest)
for mode in ['slow-extra','fast-extra']:
    print(datetime.datetime.now(),mode,flush=True)
    gate=P/'gate304'/mode
    cone.simulate(dest,mode,gate if (gate/'result.json').is_file() else None)
    guard_fault.predict(dest,mode,P/'gate304',out/'predictions')
print(datetime.datetime.now(),flush=True)
