"""Re-execute two reduced historical circuits under independently varied pulse options."""
from pathlib import Path
import argparse, csv, re, sys
from xrun import SRC, HIST, LIBS, TRANSPORT, EXTRA, stamp, run, trim

RESEARCH=HIST/'research'
CASES={'fast':(RESEARCH/'fast_control/t1','post_time_fast.sdf','-sdfmin'),
       'slow':(RESEARCH/'pulse_min/c01','post_time.sdf','-sdfmax')}
VARIANTS={'base':[], 'extra':EXTRA, 'paired':EXTRA+['-pulse_e','0'],
          'closed':EXTRA, 'nosdf':EXTRA, 'detect':EXTRA+['-pulse_e_style','ondetect'],
          'e10':EXTRA+['-pulse_e','10'], 'e25':EXTRA+['-pulse_e','25'],
          'e75':EXTRA+['-pulse_e','75']}
def run_one(out,corner,variant):
    src,sdf,delay=CASES[corner]
    out.mkdir()
    bench=src/'probe.v'
    native=src/sdf
    raw=native.read_text()
    depth=raw.count('(')-raw.count(')')
    if depth!=3: raise ValueError('Unexpected SDF text')
    files=[Path(__file__),Path(__file__).with_name('xrun.py'),bench,SRC/'glbl.v',native]
    load=native
    if variant=='closed':
        # Formatting counterfactual for the two fixtures only, never a design signoff file.
        load=out/'balanced.sdf'
        load.write_bytes(native.read_bytes()+b')\n)\n)\n')
        files.append(load)
    stamp(out,files)
    run(out,'compile',['xvlog',bench,SRC/'glbl.v'])
    sdfargs=[delay,'/check_course/dut='+str(load)] if variant!='nosdf' else []
    elab=run(out,'elaborate',['xelab','work.check_course','work.glbl',*LIBS,*sdfargs,
             *TRANSPORT,*VARIANTS[variant],'-s','case_test','-mt','2'])
    if ('SDF backannotation was successful' in elab)!=bool(sdfargs):
        raise ValueError(f'{out} SDF status')
    sim=run(out,'simulate',['xsim','case_test','-runall'])
    if 'Fatal:' in sim or 'Time resolution is 1 ps' not in sim: raise ValueError('Simulation interrupted')
    if corner=='fast':
        if 'CONTROL_END' not in sim: raise ValueError('Missing CONTROL_END')
        obs=[l.split() for l in sim.splitlines() if l.startswith('OBS ')]
        assert len(obs)==8 and all(l[2:4]==['0','0'] and l[-1]=='0' for l in obs)
        assert obs[-1][1]=='567000' and len({l[4] for l in obs})==1
        status=obs[-1][4]
        focus='core/wr_INST_0_i_3/O'
        events=' '.join(':'.join((t,v)) for t,n,v in re.findall(r'^V (\d+) (\S+) (.)$',sim,re.M) if n==focus)
    else:
        if 'READS_END' not in sim: raise ValueError('Missing READS_END')
        cycles=[l.split() for l in sim.splitlines() if l.startswith('CYCLE ')]
        assert len(cycles)>35
        status=next(l[2] for l in cycles if l[1]=='1029000')
        focus='core/reads[5]_i_1/O'
        events=' '.join(':'.join((t,v)) for t,n,v in re.findall(r'^PIN\s+(\d+) (\S+) (.)$',sim,re.M)
                        if n==focus and 1001000<=int(t)<1015000)
    trim(out)
    return [corner,variant,depth if variant!='closed' else 0,bool(sdfargs),status,events,sim.count('timing violation')]
def main():
    p=argparse.ArgumentParser()
    p.add_argument('out',type=Path)
    p.add_argument('--modes',nargs='+',choices=list(VARIANTS),default=list(VARIANTS))
    args=p.parse_args()
    out=args.out.resolve()
    out.mkdir(parents=True)
    run(out,'version',['xsim','--version'])
    run(out,'help',['xelab','-help'])
    trim(out)
    rows={}
    with (out/'summary.csv').open('w') as f:
        writer=csv.writer(f,lineterminator='\n')
        writer.writerow(['corner','mode','sdf_open_parens','annotated','sample_567_or_1029ns','focused_output_ps','reported_violations'])
        for variant in args.modes:
            for corner in CASES:
                row=run_one(out/f'{corner}_{variant}',corner,variant)
                print(*row,flush=True)
                rows[corner,variant]=row
                writer.writerow(row)
                f.flush()
    # Successful execution means that both failures were reproduced, never that they passed.
    if {'base','extra','closed','paired'}.issubset(args.modes):
        for corner,good,bad in [('fast','0','x'),('slow','00100001','00x00001')]:
            assert rows[corner,'base'][4]==good
            assert rows[corner,'extra'][4]==bad
            assert rows[corner,'closed'][4:6]==rows[corner,'extra'][4:6]
            assert rows[corner,'paired'][4]==good
if __name__=='__main__': main()
