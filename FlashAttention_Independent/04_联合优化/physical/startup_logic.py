"""Controlled startup reproducer without a timing netlist, FF, GSR, clock, or vendor models."""
import sys,csv
from pathlib import Path
from xrun import HERE,TRANSPORT,EXTRA,run,trim,stamp

def main(out):
    out.mkdir(parents=True)
    source=HERE/'startup_logic.v'
    with (out/'summary.csv').open('x') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow(['mode','time_ps','xor_input','nor_input','xor_16ps','xor_no_pulse','nor_26ps','nor_no_pulse','xor_200ps','nor_200ps'])
        for name,flags in [('base',TRANSPORT),('extra',TRANSPORT+EXTRA)]:
            trial=out/name
            trial.mkdir()
            stamp(trial,[Path(__file__),source,HERE/'xrun.py'])
            run(trial,'compile',['xvlog',source])
            elab=run(trial,'elaborate',['xelab','work.startup_logic',*flags,'-s','test','-mt','2'])
            assert 'simprims_ver' not in elab and 'SDF backannotation' not in elab
            sim=run(trial,'simulate',['xsim','test','-runall'])
            rows=[l.split()[1:] for l in sim.splitlines() if l.startswith('LAST ')]
            assert len(rows)==1 and rows[0][:3]==['545000','00','00']
            print(name,*rows[0],flush=True)
            w.writerow([name]+rows[0]);f.flush()
            trim(trial)
if __name__=='__main__': main(Path(sys.argv[1]).resolve())
