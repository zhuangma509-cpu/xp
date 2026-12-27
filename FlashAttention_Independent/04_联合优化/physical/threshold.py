"""Explicit threshold control for default 100% versus positive and zero error limit."""
import csv,sys,os
from pathlib import Path
import pulse
from xrun import HERE,TRANSPORT,EXTRA,run,trim,stamp
from standalone import points
out=Path(sys.argv[1]).resolve()
out.mkdir()
with (out/'threshold.csv').open('w') as f:
    w=csv.writer(f,lineterminator='\n')
    w.writerow(['pulse_e','fast_gate','slow_gate','plain_or','plain_xor','or_x_dt','xor_x_dt'])
    for pct in (100,1,0):
        flag=f'fixed{pct}'
        pulse.VARIANTS[flag]=EXTRA+['-pulse_e',str(pct)]
        gate=[pulse.run_one(out/(corner+flag),corner,flag)[4] for corner in ('fast','slow')]
        src=HERE/'standalone.v'
        trial=out/('plain'+flag)
        trial.mkdir()
        stamp(trial,[src,Path(__file__),HERE/'pulse.py',HERE/'xrun.py'])
        run(trial,'compile',['xvlog','-d','LIMIT',src])
        run(trial,'elaborate',['xelab','work.standalone',*TRANSPORT,*pulse.VARIANTS[flag],'-s','mono','-mt','2'])
        sim=run(trial,'simulate',['xsim','mono','-runall'])
        first=next(l.split() for l in sim.splitlines() if l.startswith('FIRST '))
        tests=[l.split() for l in sim.splitlines() if l.startswith('LAST ')]
        assert len(tests)==141 and 'SWEEP_END' in sim
        gaps=[points([int(l[1]) for l in tests if l[n]=='x']) for n in (2,3)]
        row=[pct,*gate,first[4],first[7],*gaps]
        print(*row,flush=True)
        w.writerow(row)
        f.flush()
        trim(trial)
