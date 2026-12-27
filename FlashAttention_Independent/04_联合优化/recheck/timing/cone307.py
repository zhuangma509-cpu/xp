"""12 ns control slice. Preserve the same I/O, release and start times as gate307/bench.sv."""
from gate304 import P, xrun, Path
from xrun import stamp, HERE
import sys,datetime,cone,trace_all,guard_fault,inspect,inspect_delays,trace_compare
out=P/sys.argv[1];out.mkdir()
model=P/'export307/models'
print(datetime.datetime.now(),flush=True)
(o:=out/'slice').mkdir()
cone.extract(model,o)
dest=out/'trace'
trace_all.prepare(o,dest)
bench=dest/'tb.sv'
source=bench.read_text()
for a,b in [('forever #7000 ','forever #6000 '),('#471000;','#428000;'),('#70000;','#60000;'),('#12000;','#10000;'),('#14000;','#12000;'),('time>=483000','time>=438000'),('time>=481000','time>=436000'),('#545000;','#492000;')]:
    assert source.count(a)==1,(a,source.count(a))
    source=source.replace(a,b)
bench.write_text(source)
stamp(dest,[(dest/line.split('  ',1)[1]).resolve() for line in (dest/'inputs.sha256').read_text().splitlines()]+[Path(__file__),P/'gate307/bench.sv'])
files=[Path(__file__),P/'gate304.py',HERE/'cone.py',HERE/'trace_all.py',HERE/'guard_fault.py',P/'gate307/config.json',model/'input.sha256',HERE/'inspect_delays.py',HERE/'trace_compare.py',dest/'inputs.sha256']
for obj,name in [(inspect_delays,'tracks'),(cone,'analyze'),(guard_fault,'predict')]:
    src=inspect.getsource(getattr(obj,name)).replace('553000','498000').replace('545000','492000').replace('14000','12000')
    (out/(name+'.py')).write_text(src);files.append(out/(name+'.py'))
    exec(compile(src,name+'.py','exec'),vars(obj))
stamp(out,files)
for mode in ['slow-extra','fast-extra']:
    print(datetime.datetime.now(),mode,flush=True)
    gate=P/'gate307'/mode
    cone.simulate(dest,mode,gate if (gate/'result.json').is_file() else None)
    guard_fault.predict(dest,mode,P/'gate307',out/'predictions')
print(datetime.datetime.now(),flush=True)
