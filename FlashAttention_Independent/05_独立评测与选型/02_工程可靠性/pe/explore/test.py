from pathlib import Path
import sys,subprocess,tempfile
sys.path.insert(0,'.')
sys.path.insert(0,'../rtl')
from oracle import compute
import identity as I
a=Path('../rtl/dev_input/qkv.u16be').read_bytes()
for name,r in I.load().items():
    split=name in ('fast304','exact304','guard307','guard309')
    dual=split or name in ('guard6','rapid')
    fifo=name=='B8'
    with tempfile.TemporaryDirectory(dir='explore') as tmp:
        d=Path(tmp)
        ids=[0,1236,1239]
        b='';g=''
        for i in ids:
            raw=a[i*3072:i*3072+3072]
            y,p,dots=compute(raw,r['model'])
            b+=''.join((raw+y+p)[n:n+2].hex()+'\n' for n in range(0,4608,2))
            g+=''.join(f'{u:010x}\n' for u in dots)
        (d/'x.mem').write_text(b)
        (d/'dot.mem').write_text(g)
        (d/'ids.mem').write_text(''.join(f'{n:04x}\n' for n in ids))
        cmd=[I.IV,'-g2012','-s','watch','-o','watch.vvp',f'-Pwatch.N={len(ids)}',f"-Pwatch.C={r['cycles']}",f'-Pwatch.Q={16 if split else 32}',f'-Pwatch.F={19 if split else 36 if fifo else 35}',f'-Pwatch.DUAL={int(dual)}',f'-Pwatch.FIFO={int(fifo)}', *[f'-D{k}' for k,v in [('EXPLICIT_ONE',r['binding']=='explicit'),('DUAL_V',dual),('B8_FIFO',fifo),('HALF_QK',split)] if v],*I.sources(r),I.S,Path('watch.sv').resolve()]
        print(name,flush=True)
        subprocess.run(cmd,cwd=d,check=True)
        p=subprocess.run([I.V,'-N','watch.vvp'],cwd=d)
        if p.returncode:print('exit',p.returncode)
