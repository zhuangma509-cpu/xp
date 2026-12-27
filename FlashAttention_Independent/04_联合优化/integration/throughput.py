"""Run back-to-back different frames on the serial host pins, or re-read prior logs."""
from regress import B,vectors,sha
import subprocess,sys,json
def run(directory,cycles):
    ids=[0,147,2,1204,1232]
    x,y=vectors(cycles==350)
    raw=b''.join(a[i].astype('>u2').tobytes() for i in ids for a in [x,y])
    bench=B/'stream.sv'
    cmd=['iverilog','-g2012','-s','stream',f'-Pstream.CYCLES={cycles}','-o','stream.vvp','-f','synth.f','shell.sv','../stream.sv']
    manifest=dict(ids=ids,raw=sha(raw),bench=sha(bench.read_bytes()),command=cmd)
    d=B/directory
    if '--verify' not in sys.argv:
        (d/'stream.bin').write_bytes(raw)
        (d/'stream.json').write_text(json.dumps(manifest,indent=2))
        with (d/'stream.compile').open('x') as log:subprocess.run(cmd,cwd=d,stdout=log,stderr=subprocess.STDOUT,check=True)
        with (d/'stream.log').open('x') as log:subprocess.run(['vvp','-N','stream.vvp'],cwd=d,stdout=log,stderr=subprocess.STDOUT,check=True)
    assert json.loads((d/'stream.json').read_text())==manifest and (d/'stream.bin').read_bytes()==raw
    text=(d/'stream.log').read_text().splitlines()
    rows=[[int(q) for q in row.split()[1:]] for row in text if row.startswith('FRAME ')]
    length=cycles+2048
    assert rows==[[i,4+i*length,1540+i*length,3+(i+1)*length,length] for i in range(5)]
    assert text.count(f'PASS 5 frames interval={length} cycles')==1
    print(directory,rows,flush=True)
if __name__=='__main__':
    run('basevl',350)
    run('impl',323)
