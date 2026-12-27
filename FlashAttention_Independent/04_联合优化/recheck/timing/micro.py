from pathlib import Path
from xrun import SRC, LIBS, stamp, run, trim, EXTRA, TRANSPORT
import datetime, re
flags={'ug900':[*TRANSPORT,*EXTRA],'paired':[*TRANSPORT,*EXTRA,'-pulse_e','0'],'two':[*TRANSPORT],'default':[]}
def trial(out,mode,top,source,sdf=None,glbl=True,field='max',options=None):
    print(datetime.datetime.now(),out.name,mode,flush=True)
    out.mkdir()
    inputs=[Path(__file__),source]+([SRC/'glbl.v'] if glbl else [])+([sdf] if sdf else [])
    stamp(out,inputs)
    run(out,'compile',['xvlog',source,*([SRC/'glbl.v'] if glbl else [])])
    args=['xelab','work.'+top,*(['work.glbl',*LIBS] if glbl else [])]
    if sdf:args+=['-sdf'+field,'/'+top+'/dut='+str(sdf)]
    args+=flags[mode] if options is None else options
    log=run(out,'elab',['/usr/bin/time','-v','-o','elab.usage',*args,'-s','test','-mt','2'])
    assert log.count('SDF backannotation was successful')==int(bool(sdf))
    warnings=[ln for ln in log.splitlines() if ln.startswith('WARNING:')]
    if warnings and not all('43-3431' in l for l in warnings):print(warnings[:3],flush=True)
    sim=run(out,'sim',['xsim','test','-runall'])
    assert 'Time resolution is 1 ps' in sim and 'MICRO_END' in sim and 'Fatal:' not in sim
    trim(out)
    return sim
