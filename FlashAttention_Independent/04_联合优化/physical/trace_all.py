"""Add passive incident-pin probes to an extracted control/address cone. No change to its SDF."""
from pathlib import Path
import shutil,re,json,argparse
from xrun import stamp,HERE
import cone

def prepare(src,out):
    out.mkdir(parents=True)
    paths=[]
    for f in ['cone.v','post_time.sdf','post_time_fast.sdf','pins.json']:
        shutil.copyfile(src/f,out/f)
        paths += [src/f,out/f]
    bench=(src/'tb.sv').read_text()
    taps={k for k in re.findall(r'"V %0t (\S+) %b"',bench)}
    def name(s):
        return s if re.fullmatch(r'[\w$]+',s) else '\\'+s+' '
    changes=[]
    before=[]
    def watch(pin,sig):
        if pin in taps: return
        taps.add(pin)
        changes.append(f'always @({sig}) $fdisplay(events,"V %0t {pin} %b",$time,{sig});')
        before.append(f'$fdisplay(events,"B %0t {pin} %b",$time,{sig});')
    for cell,spec in json.loads((src/'pins.json').read_text()).items():
        kind=spec['kind']
        if kind.startswith('LUT'): pins=['O']
        elif kind=='CARRY4': pins=[f'{pin}[{i}]' for pin in ('O','CO') for i in range(4)]
        elif kind.startswith('MUX'): pins=['O']
        else: continue
        base='dut.'+'.'.join(name(i) for i in cell.split('/'))+'.'
        for pin in pins+list(spec['inputs']):
            watch(cell+'/'+pin,base+pin)
    for p in ['busy','done','wr']:
        watch('top/'+p,p)
    for p,bits in [('addr',88),('en',8)]:
        for bit in range(bits):
            ref=f'{p}[{bit}]'
            watch('top/'+ref,ref)
    marker='initial begin #545000;'
    assert bench.count(marker)==1
    expanded=bench.replace(marker,'\n'.join(changes+[marker]+before))
    (out/'tb.sv').write_text(expanded)
    stamp(out,[Path(__file__),HERE/'cone.py',HERE/'xrun.py',src/'tb.sv',src/'inputs.sha256',out/'tb.sv',*paths])
    print('pins',len(taps),'extra',len(changes),flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('out',type=Path)
    p.add_argument('--src',type=Path)
    p.add_argument('--full',type=Path)
    p.add_argument('--run',choices=['slow','fast','slow-extra','fast-extra'])
    args=p.parse_args()
    dest=args.out.resolve()
    if args.src: prepare(args.src.resolve(),dest)
    if args.run: cone.simulate(dest,args.run,args.full)
