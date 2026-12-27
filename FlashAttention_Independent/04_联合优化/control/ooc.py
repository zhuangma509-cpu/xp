"""Build a fresh OOC run from an already tested design. No writes outside this project."""
import argparse,hashlib,subprocess,shutil,concurrent.futures,json
from pathlib import Path
P=Path(__file__).resolve().parents[1]
R=P.parent
B=R/'common/baseline/fa350'
N=R/'02_数值计算'
T=R/'01_体系结构/softmax/rtl2'
REF=N/'fixed/results/curve10_u10/design/vivado'
SOURCES=(B/'synth.f').read_text().splitlines()
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def mark(folder):
    names=SOURCES+['synth.f','design.xdc']
    assert sha(folder/'design.xdc')==sha(B/'design.xdc') and (folder/'synth.f').read_text().splitlines()==SOURCES
    return {s:sha(folder/s) for s in names}
def original(key,dest):
    dest.mkdir(parents=True)
    (dest/'rtl').mkdir()
    for s in SOURCES+['synth.f','design.xdc']:
        root=B
        if key!='baseline' and s=='rtl/opt_sm.v':root=T
        if key in ('l2c','l2cu') and s=='rtl/opt_exp_lane.v':root=N/'exp/results/design'
        if key in ('l2u','l2cu') and s=='rtl/direct4.sv':root=N/'fixed/results/u10/design'
        shutil.copyfile(root/s,dest/s)
def run(key,root=None):
    folder=(root or P/'results')/key
    dest=folder/'design'
    if key in ('l2c','l2u','l2cu','baseline') and not dest.exists():
        original(key,dest)
    manifest=mark(dest)
    out=folder/'ooc'
    out.mkdir()
    if not (dest/'vivado').exists():shutil.copytree(REF,dest/'vivado')
    for f in REF.glob('*.tcl'):assert sha(f)==sha(dest/'vivado'/f.name),f
    cmd=['vivado','-mode','batch','-source',str(dest/'vivado/ooc.tcl')]
    (out/'inputs.json').write_text(json.dumps(dict(sha256=manifest,tcl={f.name:sha(f) for f in REF.glob('*.tcl')},command=cmd,EXP_MODE=1),indent=2,ensure_ascii=False))
    print('START',key,flush=True)
    with (out/'console.log').open('w') as log:
        result=subprocess.run(cmd,cwd=out,stdout=log,stderr=subprocess.STDOUT)
    msg=(out/'console.log').read_text(errors='replace')
    if result.returncode or 'COMPLETE reports only.' not in msg or not (out/'result.dcp').exists():
        print('FAIL',key,result.returncode,msg[-1100:],flush=True)
        return False
    assert manifest==mark(dest)
    print('DONE',key,sha(out/'result.dcp'),flush=True)
    return True
if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('names',nargs='+')
    ap.add_argument('-j',type=int,default=1)
    args=ap.parse_args()
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.j) as tp:
        done=list(tp.map(run,args.names))
    if not all(done):raise SystemExit(1)
