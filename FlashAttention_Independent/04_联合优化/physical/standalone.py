"""Measure path-pulse handling without a vendor library or any SDF."""
from pathlib import Path
import argparse,csv,re
from xrun import HERE,TRANSPORT,EXTRA,run,trim,stamp
def points(data):
    slices=[]
    for i in data:
        if not slices or slices[-1][1]+1!=i: slices.append([i,i])
        else: slices[-1][1]=i
    return ' '.join(str(a) if a==b else f'{a}-{b}' for a,b in slices) or '-'
def experiment(folder,condition,limit):
    folder.mkdir()
    source=HERE/'standalone.v'
    stamp(folder,[source,Path(__file__),HERE/'xrun.py'])
    switches={'base':TRANSPORT,'extra':TRANSPORT+EXTRA,
              'paired':TRANSPORT+EXTRA+['-pulse_e','0'],'only_r':EXTRA,
              'e10':EXTRA+['-pulse_e','10'],'e25':EXTRA+['-pulse_e','25']}
    if condition=='iverilog':
        run(folder,'compile',['iverilog','-g2012','-gspecify',*(['-DLIMIT'] if limit else []),
                              '-s','standalone','-o','bench',source])
        sim=run(folder,'simulate',['vvp','-N','bench'])
    else:
        run(folder,'compile',['xvlog',*(['-d','LIMIT'] if limit else []),source])
        elab=run(folder,'elaborate',['xelab','work.standalone',*switches[condition],'-s','mono','-mt','2'])
        assert 'simprims_ver' not in elab and 'SDF backannotation' not in elab
        sim=run(folder,'simulate',['xsim','mono','-runall'])
    trim(folder)
    assert 'SWEEP_END' in sim and 'Fatal:' not in sim
    tests=[l.split() for l in sim.splitlines() if l.startswith('LAST ')]
    start=[l.split() for l in sim.splitlines() if l.startswith('INIT ')]
    first=next(l.split() for l in sim.splitlines() if l.startswith('FIRST '))
    assert len(tests)==len(start)==141 and first[2:4]==['0','0'] and first[5:7]==['1','0']
    assert all(int(l[1])==i for i,l in enumerate(tests))
    return [condition,int(limit),first[4],first[7],
            points([int(l[1]) for l in tests if l[2]=='x']),points([int(l[1]) for l in tests if l[3]=='x']),
            sum(l[2:]!=['1','1'] for l in start),sum(l[2]=='1' or l[3]=='0' for l in tests)]
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('out',type=Path)
    args=p.parse_args()
    out=args.out.resolve()
    out.mkdir()
    with (out/'summary.csv').open('w') as f:
        csvout=csv.writer(f,lineterminator='\n')
        csvout.writerow(['mode','pathpulse_50ps','or_first','xor_first','or_end_x_dt_ps','xor_end_x_dt_ps','init_mismatches','last_known_incorrect'])
        for mode in ['base','extra','paired','only_r','e10','e25','iverilog']:
            for limit in [True,False]:
                row=experiment(out/(mode+('_limit' if limit else '_none')),mode,limit)
                print(*row,flush=True)
                csvout.writerow(row)
                f.flush()
