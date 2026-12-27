"""Compose a candidate in an empty tree, retain exact source bytes and build parameters."""
import argparse,sys,subprocess,tempfile,shutil,json
from pathlib import Path
from ooc import B,P,SOURCES,mark
from bench import test,schedule
def mapping(layout):
    order=[]
    for tid in range(8):
        if tid<4 or layout=='normal':
            order += [(tid//4)*32+4*r+(tid%4) for r in range(8)]
        elif layout=='half':
            order += [32+16*((tid>>1)&1)+2*(tid&1)+t for t in (0,4,1,5,8,9,12,13)]
        else:
            for j in range(4):
                # The two active slices are interleaved in row order.
                order += [32+16*((tid>>1)&1)+4*j+2*(tid&1)+k for k in range(2)]
    return order
def make(name,lanes=8,mode='base2',phys='',stages=16,arch='',layout='normal',mem='',expect=None,smoke=True,target=None):
    d=(target or P/'results')/name/'design';d.parent.mkdir(parents=True,exist_ok=True)
    note=dict(name=name,lanes=lanes,mode=mode,phys=phys,stages=stages,arch=arch,layout=layout,mem=mem,expect=expect)
    assert set(phys)<=set('vdic') and set(arch)<=set('qpsfl')
    with tempfile.TemporaryDirectory(dir=P/'control/tmp') as temp:
        base=Path(temp)
        def call(file,args,out):
            subprocess.run([sys.executable,'-B',P/file,*args,'--out',out],check=True)
        drop=11 if mode=='wide' else 10 if mode.endswith('u10') else 0
        exp=mode.split('_')[0] if not mode=='u10' else 'base2'
        call('numeric/build.py',['--lanes',str(lanes),'--exp',exp,'--drop',str(drop)],base/'n')
        call('physical/build.py',['--src',base/'n']+[f'--{v}' for k,v in zip('vdic',['v-fixed','d-pipe','direct-idx','fixed-ce']) if k in phys],base/'p')
        opts=[f'--{v}' for k,v in zip('qpsfl',['q-forward','pv-forward','stream','wave-forward','late-clamp']) if k in arch]
        if layout!='normal':opts+=['--layout',layout]
        call('arch/build.py',['--src',base/'p','--stages',str(stages)]+opts,base/'a')
        if mem:
            from memory import apply
            apply(base/'a',d,mem.split(','))
        else:
            d.mkdir();shutil.copytree(base/'a/rtl',d/'rtl')
            for s in ['design.xdc','synth.f']:shutil.copyfile(B/s,d/s)
    first=210+(4 if stages=="recip" else int(stages))-16-len(set(arch)&set('qpsf'))
    order=mapping(layout)
    arr,w=schedule(first,order)
    if expect:assert w[-1]==expect,(first,arr,w)
    (d.parent/'config.json').write_text(json.dumps(dict(recipe=note,sha256=mark(d),first=first,order=order,cycles=w[-1]),indent=2,ensure_ascii=False))
    print(name,first,w[-1],flush=True)
    if smoke:test(name,mode,first,'smoke',order,2)
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('name');p.add_argument('--mode',default='base2');p.add_argument('--lanes',type=int,default=8)
    p.add_argument('--phys',default='');p.add_argument('--arch',default='');p.add_argument('--mem',default='')
    p.add_argument('--stages',type=lambda s:s if s=='recip' else int(s),default=16);p.add_argument('--layout',default='normal');p.add_argument('--expect',type=int)
    make(**vars(p.parse_args()))
