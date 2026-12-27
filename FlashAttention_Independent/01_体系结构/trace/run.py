"""Reproduce Q3 into a NEW directory. Never run a historical writer."""
import argparse, gzip, shutil, sys, tempfile
from pathlib import Path
from probe import ref,probe,dump,process,digest,inputs,HERE,ROOT,COMMON,BASE
from teacher import teacher,PAIR,check_pair
from audit import analyze
from boundary import run_boundary
from bounds import timing
from historical import V,events,factorial,sparse,physical,lineage
from figure import chart

def common(out):
    work=COMMON.parent
    process(['sha256sum','--quiet','--check','00_总控/验收证据/教师原件.sha256'],out,'teacher_hash.log',work)
    process([sys.executable,'-B','common/tools/verify.py','--history'],out,'history.log',work)
    process([sys.executable,'-B','common/golden/reference.py','--csv',out/'numerics.csv'],out,'reference.log',work)
    with tempfile.TemporaryDirectory() as d:
        log=process(['bash','common/tools/replay.sh','sample'],out,'replay.log',work,TMPDIR=d)
        rep=Path(log.splitlines()[0].split(' ',1)[1])
        assert rep.parent==Path(d)
        for name in ['sample/teacher_0/sim.log','representative/sim.log','sample/commands.log',
                     'sample/teacher_0/commands.log','representative/commands.log']:
            shutil.copyfile(rep/name,out/name.replace('/','_'))
        for name in ['sample/teacher_0/build/rtl_output.mem','representative/bus.log','representative/actual.mem']:
            (out/(name.replace('/','_')+'.gz')).write_bytes(gzip.compress((rep/name).read_bytes(),mtime=0))
        assert 'PASS enhanced complete=20 aborted=4' in log
    print('PASS read-only history, public reference and frozen sample, golden and representative',flush=True)

def checks(root,out):
    with tempfile.TemporaryDirectory() as td:
        tmp=Path(td); stim=inputs(tmp,tmp)
        for name in ['evidence','pair']:
            assert (tmp/'stimuli.csv').read_bytes()==(root/name/'stimuli.csv').read_bytes()
        base,pair=analyze(root,out,stim)
    events(out,base)
    factorial(out)
    sparse(out)
    physical(out)
    timing(out,V,base,pair)
    chart(out,base)
    count=lineage(out)
    summary=(f'PASS {count} source fingerprints, 12 archived timelines and 15 teacher configurations\n'
             'PASS two designs, each 12 completed and one aborted; checked signals, operands, queue and arithmetic\n'
             'PASS 40,320 permutations, old FIFO and reciprocal timing calibrations, 64 ranks x 4 orders\n'
             'PASS 12 archived failures retained; policy 18 two modes x 1,200 frames read back\n')
    (out/'summary.log').write_text(summary)
    print(summary,end='')

def main(root,full=False):
    if not __debug__ or not sys.dont_write_bytecode:raise SystemExit("Use python3 -B without -O")
    root.mkdir(parents=True,exist_ok=False)
    out=root/'analysis'
    out.mkdir()
    check_pair()
    common(out)
    (root/'evidence').mkdir()
    (root/'pair').mkdir()
    probe(root/'evidence')
    probe(root/'pair',PAIR)
    cases=run_boundary(root/'grant',PAIR)
    assert len(cases)==18 and all(r['exit']==int(r['design']!='base') for r in cases)
    assert all('missing QK row' in r['error'] for r in cases if r['design']=='pair')
    assert all('a=1536' in r['error'] and 'expect=01f0' in r['error'] for r in cases if r['design']=='pair_noassert')
    print('PASS reproduced six grant perturbations, with and without fixed-pitch assertions',flush=True)
    checks(root,out)
    if full: teacher(root/'teacher_full')
    print('PASS Q3 output',root)

if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('out',type=Path)
    ap.add_argument('--full',action='store_true',help='also launch 1200 fresh cold teacher simulations of the 2-lane RTL')
    args=ap.parse_args()
    main(args.out.resolve(),args.full)
