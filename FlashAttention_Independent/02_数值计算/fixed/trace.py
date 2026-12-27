"""Per-stage comparison against the integer model for all stress and selected public frames."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path

import numpy as np

from model import HERE,SPECS,evaluate,ref
import sys
sys.path.insert(0,str(HERE.parent/"sim"))
from check import BASE,require,run,write_mem

PUBLIC = [0,1,2,7,552,560,583,938,944,969,1072,1078]
MODES = ["u5","u10","u14","curve10_u10"]


def unpack(s,width,count):
    v=int(s,16)
    require(v < 1<<(width*count), s)
    return [(v>>(i*width)) % (1<<width) for i in range(count)]


def verify(folder, ids, x, mode):
    curve,t=SPECS[mode]
    z=evaluate(x,curve,t)
    seen=set()
    counts=Counter()
    clips=[]
    index={int(v):i for i,v in enumerate(ids)}
    for line in (folder/"internal.log").read_text().splitlines():
        op,ident,row,*p=line.split()
        ident,row=int(ident),int(row)
        frame=index[ident]
        def compare(field,first,vals):
            vals=[vals] if isinstance(vals,int) else vals
            for j,got in enumerate(vals):
                address=(field,frame,row,first+j)
                require(address not in seen, f"duplicate {address}")
                seen.add(address)
                want=int(z[field][frame,row,first+j])
                require(want==got,f"{address} got={got} want={want} in {line}")
                counts[field]+=1
        if op=="S":
            compare("S",8*int(p[0]),unpack(p[1],37,8))
        elif op=="P":
            block=str(int(p[0])+1)
            compare("P"+block,0,unpack(p[1],16,8))
            compare("D"+block,0,int(p[2],16))
        elif op=="A":
            compare("A",0,int(p[0],16))
            compare("D",0,int(p[1],16))
        elif op=="B":
            block=str(int(p[0])+1)
            compare("U"+block,8*int(p[1]),unpack(p[2],37,8))
            compare("B"+block,8*int(p[1]),unpack(p[3],34-t,8))
        elif op=="X":
            compare("scaled",int(p[0]),int(p[1],16))
            require(z["B2"][frame,row,int(p[0])]==int(p[2],16),line)
            counts["addend"]+=1
        elif op=="N":
            col=int(p[0])
            numerator=[2*e for e in unpack(p[1],35,4)]
            compare("N",col,numerator)
            den=int(p[2],16)
            require(den==z["D"][frame,row,0],line)
            counts["den_pipe"]+=1
            for j,n in enumerate(numerator):
                if (n<<1)>=(2*65535+1)*den:
                    clips.append(dict(id=ident,row=row,col=col+j,N=n,D=den))
        else:
            raise ValueError(line)
    required={"S":256,"P1":128,"P2":128,"D1":16,"D2":16,"A":16,"D":16,"den_pipe":128}
    required.update({k:512 for k in ("U1","U2","B1","B2","scaled","addend","N")})
    require(counts=={k:v*len(ids) for k,v in required.items()},counts)
    require((z["Y"]>65535).sum()==len(clips), "clip count")
    require(bytes.fromhex((folder/"actual.mem").read_text())==z["O"].astype(">u2").tobytes(),"readback")
    return dict(status="PASS",mode=mode,public=PUBLIC,stress_count=len(ids)-len(PUBLIC),frames=len(ids),
                compared=dict(counts),saturation=len(clips),first_saturation=next(iter(clips),None),
                log_sha256=hashlib.sha256((folder/"internal.log").read_bytes()).hexdigest())


def trace(root,oracle,mode):
    dest=root/mode/"trace"
    design=root/mode/"design"
    dest.mkdir()
    x=ref.public()[0][PUBLIC]
    extra=np.fromfile(oracle/"stress.qkv.u16be",">u2").reshape(-1,3,16,32)
    x=np.concatenate((x,extra))
    ids=PUBLIC+list(range(1200,1200+len(extra)))
    y=np.fromfile(oracle/f"{mode}.public.u16be",">u2").reshape(-1,16,32)[PUBLIC]
    y=np.concatenate((y,np.fromfile(oracle/f"{mode}.stress.u16be",">u2").reshape(-1,16,32)))
    (dest/"plan.txt").write_text("".join(f"{idx} 0 512 1024 1536 0 0 0\n" for idx in ids))
    for name,value in (("qkv",x),("expected",y)):
        (dest/(name+".mem")).write_bytes(write_mem(value.astype(">u2").tobytes()))
    run(dest,"compile.log",["iverilog","-g2012","-s","bench","-s","probe","-s","trace",
          "-o",dest/"sim","-f","synth.f",BASE/"tb/simple_sram_8port.v",BASE/"tb/bench.sv",
          BASE/"tb/probe.sv",HERE/"trace.sv"],design)
    log=run(dest,"sim.log",["vvp","-N","sim","+PLAN=plan.txt","+QKV=qkv.mem","+EXPECT=expected.mem",
                             f"+TOTAL={len(ids)}"])
    require(log.count(f"END {len(ids)} 0")==1,mode)
    record=verify(dest,ids,x,mode)
    (dest/"summary.json").write_text(json.dumps(record,indent=2)+"\n")
    for filename in ("internal.log","bus.log","actual.mem"):
        src=dest/filename
        (dest/(filename+".gz")).write_bytes(gzip.compress(src.read_bytes(),compresslevel=3,mtime=0))
        src.unlink()
    for filename in ("qkv.mem","expected.mem","sim"):
        (dest/filename).unlink()
    print("PASS",mode,"frames",len(ids),"intermediate values",sum(record["compared"].values()),
          "would overflow without saturation",record["saturation"],flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("root",type=Path)
    p.add_argument("oracle",type=Path)
    args=p.parse_args()
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda m:trace(args.root.resolve(),args.oracle.resolve(),m),MODES))
