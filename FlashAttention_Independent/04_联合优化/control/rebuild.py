"""Regenerate the nine sources, order file and XDC in a separate tree.
--out must name a fresh directory. Without it only the SHA-256 checks are retained.
"""
import contextlib,hashlib,json,tempfile,subprocess,shutil,sys,argparse,re
from pathlib import Path
from ooc import P,B,SOURCES,REF,sha,mark,original
from audit import T,physical_names,numerics,txt,phase
from ooc import run
from bench import test
from assemble import make
from extend import extend
from early import early
def restore(root,key,built):
    if key in built:return
    folder=T/key;cfg=folder/'config.json'
    src=folder/'design';d=root/key/'design'
    if cfg.exists():
        r=json.loads(txt(cfg))['recipe']
        if 'parent' in r:
            restore(root,r['parent'],built)
            if r.get('early_pack'):early(key,r['parent'],narrow=r['residue']==21,target=root,smoke=False)
            else:extend(key,r['parent'],eq=key.startswith('eq'),guard=r.get('correction')=='guard',nr3=key=='test320',target=root,smoke=False)
        else:make(**r,target=root,smoke=False)
    elif key in ['l2u','l2c','l2cu']:original(key,d)
    elif key in physical_names or key in ['v','vd','vdi']:
        tag=physical_names.get(key,key)
        flags=['--'+arg for ch,arg in zip('vdic',['v-fixed','d-pipe','direct-idx','fixed-ce']) if ch in tag]
        subprocess.run([sys.executable,'-B',P/'physical/build.py','--out',d,*flags],check=True)
        if key in ['v','vd','vdi']:
            f=d/'rtl/direct4.sv'
            f.write_text(f.read_text().replace("8'd160 ? ","8'd160?"))
    elif key in ['wide','fine']:
        subprocess.run([sys.executable,'-B',P/'numeric/build.py','--lanes','2','--exp',key,'--drop','11' if key=='wide' else '0','--out',d],check=True)
    else:
        m=re.fullmatch('d([0-9]+)([a-z]*)',key);assert m,key
        flags=['--'+arg for ch,arg in zip('qpsl',['q-forward','pv-forward','stream','late-clamp']) if ch in m[2]]
        subprocess.run([sys.executable,'-B',P/'arch/build.py','--out',d,'--legacy-lf','--stages',m[1],*flags],check=True)
        shutil.copyfile(B/'design.xdc',d/'design.xdc')
        (d/'arch.sha256').unlink()
    if not (d/'vivado').exists():shutil.copytree(REF,d/'vivado')
    a=mark(src);b=mark(d);assert a==b,(key,[n for n in a if a[n]!=b[n]])
    for f in REF.glob('*.tcl'):assert sha(f)==sha(d/'vivado'/f.name)
    h=hashlib.sha256(b''.join(bytes.fromhex(b[n]) for n in SOURCES)).hexdigest()
    print('MATCH',key,h,flush=True);built.add(key)
def main():
    p=argparse.ArgumentParser();p.add_argument('cores',nargs='*');p.add_argument('--out',type=Path)
    p.add_argument('--test',choices=['smoke','full','teacher','both'])
    p.add_argument('--implement',action='store_true')
    p.add_argument('-j',type=int,default=3)
    args=p.parse_args(); built=set()
    if args.implement or args.test:
        assert args.out and args.cores, 'supply a fresh --out and explicit core names'
        assert args.test or not args.implement,'run at least a smoke test before implementation'
    if args.out:args.out=args.out.resolve();args.out.mkdir(parents=True)
    cm=contextlib.nullcontext(args.out) if args.out else tempfile.TemporaryDirectory(dir=P/'control/tmp')
    with cm as output:
        for key in args.cores or sorted(f.parent.parent.name for f in T.glob('*/design/synth.f')):
            restore(Path(output),key,built)
            dest=Path(output)/key
            if args.test:
                cfg=dest/'config.json'
                ref=T/key/'smoke/pass.json'
                if cfg.is_file():
                    q=json.loads(txt(cfg));mode=q['recipe']['mode']
                elif ref.is_file():q=json.loads(txt(ref));mode=q['mode']
                elif key in numerics:mode=numerics[key][1];q=dict(first=210,order=None)
                else:raise ValueError('No known successful test '+key)
                for kind in (['full','teacher'] if args.test=='both' else [args.test]):
                    test(key,mode,q['first'],kind,q['order'],args.j,root=Path(output))
            if args.implement:
                assert run(key,root=Path(output)),key
                stages=[phase(key,dest/'ooc',s) for s in ['synth','opt','place','route','physopt','reopen']]
                (dest/'checked_stages.json').write_text(json.dumps(stages,indent=2,ensure_ascii=False))
                print('REOPEN',key,stages[-1]['sta'],stages[-1]['WNS'],stages[-1]['WHS'])
                assert stages[-1]['sta']=='PASS',key
    print('PASS',len(built),'fresh designs matched')
if __name__=='__main__':main()
