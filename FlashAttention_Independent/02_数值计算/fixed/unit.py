"""Directed and exhaustive residue tests. Synthetic inputs need not be reachable QKV combinations."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
from hashlib import sha256
import json
from pathlib import Path
from random import Random
import re
import shlex
import subprocess

HERE = Path(__file__).resolve().parent
LIMIT = 8*65535*32768
SEED = 202612260213


def nearest(x,den):
    q,r=divmod(x,den)
    return q + int((r,q&1)>(den-r,0))


def stimuli(t):
    # Complete residue set for each retained parity, plus the top end.
    for i in range(1<<(t+1)):
        yield i,LIMIT-i,32768,1048576
    # Full alpha range, including both parity cases of a half.
    for a in range(32769):
        yield ((1 + 2*(a&1))<<t), LIMIT//8, a, 65536
    for b in (0,1,2,3,100,101,65533,65534,65535):
        for a in (0,1,16383,16384,16385,32767,32768):
            for delta in (-1,0,1):
                yield (b<<t), (b<<15)+16384+delta, a, 65536
    # Valid stress case 4, together with independent extremal ports.
    yield 40960*65535,32768*65535,1,65538
    yield 0,0,0,65536
    yield LIMIT,LIMIT,32768,1048576
    yield LIMIT,LIMIT,32768,65536
    rng = Random(SEED+t)
    for _ in range(8192):
        yield rng.randrange(LIMIT+1),rng.randrange(LIMIT+1),rng.randrange(32769),rng.randint(65536,1048576)


def one(root,t):
    design=root/f"u{t}"/"design"
    out=root/f"u{t}"/"unit"
    out.mkdir()
    samples=list(stimuli(t))
    quotients=bytearray()
    coverage=dict(bank_ties=0,scale_ties=0,final_ties=0,saturated=0)
    with (out/"vectors.mem").open("w") as f:
        print(len(samples),file=f)
        for l,r,a,d in samples:
            assert max(l,r)<=LIMIT and min(l,r)>=0 and 0<=a<=32768 and 65536<=d<=1048576
            b0,b1 = nearest(l,1<<t), nearest(r,1<<t)
            c = b1 + nearest(b0*a,32768)
            n = c<<(t+1)
            y = nearest(n,d)
            coverage["bank_ties"]+=sum(z%(1<<t)==1<<(t-1) for z in (l,r))
            coverage["scale_ties"]+=int(b0*a%32768==16384)
            coverage["final_ties"]+=int(2*(n%d)==d)
            coverage["saturated"]+=int(y>65535)
            assert max(b0,b1)<1<<(34-t) and c<1<<(35-t)
            y=min(y,65535)
            quotients.extend(y.to_bytes(2,"big"))
            print(*(format(x,"x") for x in (l,r,a,d,b0,b1,c,y)),file=f)
    if min(coverage.values())<=0:
        raise ValueError(coverage)
    files=[design/"rtl/direct4.sv",design/"rtl/div.sv",HERE/"unit.sv"]
    for log,cmd in [("compile.log", ["iverilog","-g2012","-s","fixed_unit",f"-Pfixed_unit.DROP={t}",
                                    "-o","sim",*files]),("sim.log",["vvp","-N","sim"])]:
        with (out/"commands.log").open("a") as f:
            print(shlex.join(map(str,cmd)),file=f)
        with (out/log).open("w") as f:
            subprocess.run(cmd,cwd=out,stdout=f,stderr=subprocess.STDOUT,timeout=300,check=True)
    log=(out/"sim.log").read_text()
    if re.search(r"(?i)\b(?:fatal|fail|error):",log) or log.count(f"PASS DROP={t} vectors={len(samples)} ")!=1:
        raise ValueError(log[-750:])
    text=(out/"vectors.mem").read_bytes()
    got=bytes.fromhex((out/"quotient.mem").read_text())
    if got!=quotients:
        raise ValueError(f"u{t}: readback")
    (out/"quotient.u16be").write_bytes(got)
    (out/"vectors.mem.gz").write_bytes(gzip.compress(text,mtime=0,compresslevel=3))
    summary=dict(status="PASS",DROP=t,seed=SEED+t,vectors=len(samples),**coverage,
                 input_sha256=sha256(text).hexdigest(),output_sha256=sha256(got).hexdigest(),
                 sources={f.name:sha256(f.read_bytes()).hexdigest() for f in files + [Path(__file__)]})
    (out/"summary.json").write_text(json.dumps(summary,indent=2)+"\n")
    for src in ("sim","vectors.mem","quotient.mem"):
        (out/src).unlink()
    print(log.splitlines()[0],coverage,flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("root",type=Path)
    args=p.parse_args()
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(lambda t:one(args.root.resolve(),t),(5,10,14)))
