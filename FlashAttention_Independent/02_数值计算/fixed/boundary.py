"""Eight new deterministic frames isolating the compact U bank's RNE boundary."""
import argparse
import csv
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import sys

import numpy as np

from model import HERE,SPECS,evaluate,ref
sys.path.insert(0,str(HERE.parent/"sim"))
from check import run

MODES=("u5","u10","u14","curve10_u10")
EXCESS=(1,17,513,8193)


def boundary():
    # All 16 queries equal. First two scores are 32 and 22, other 14 are zero.
    data=np.zeros((8,3,16,32),dtype=np.int64)
    data[:,0,:,0]=256
    data[:,1,0,0]=8192
    data[:,1,1,0]=5632
    for j,excess in enumerate(EXCESS):
        data[j,2,1,:]=16384+excess
        data[j+4,2,:,:]=65535-data[j,2]
    return data


def check_one(root,oracle,mode):
    folder=root/mode/"boundary"
    folder.mkdir()
    text=run(folder,"driver.log",[sys.executable,"-B",HERE.parent/"sim/check.py",root/mode/"design",
                   oracle/f"{mode}.public.u16be",folder/"rtl","--count","1","--jobs","1",
                   "--protocol","none","--stress",root/"boundary/qkv.u16be",root/"boundary"/f"{mode}.u16be"])
    print(mode,text.splitlines()[-1],flush=True)


def go(root,oracle):
    dest=root/"boundary"
    dest.mkdir()
    x=boundary()
    real,target=ref.mathematical(x)
    # Check the closed-form code for positive polarity in the three compact variants.
    records=[]
    x.astype(">u2").tofile(dest/"qkv.u16be")
    values={}
    for mode,(curve,t) in SPECS.items():
        z=evaluate(x,curve,t)
        out=z["O"]
        values[mode]=out
        out.astype(">u2").tofile(dest/f"{mode}.u16be")
        baseline=values["curve10" if curve else "base2"]
        for i in range(len(x)):
            assert np.all(out[i]==out[i,0,0]) and np.all(target[i]==target[i,0,0])
            if i<4 and not curve:
                assert out[i,0,0]==int(not t or EXCESS[i] > 1<<(t-1))
            records.append(dict(mode=mode,id=i,polarity="positive" if i<4 else "complement",
                     excess=EXCESS[i%4],raw_V1=x[i,2,1,0],P01=z["P1"][i,0,1],
                     A=z["A"][i,0,0],U1=z["U1"][i,0,0],B1=z["B1"][i,0,0],
                     N=z["N"][i,0,0],D=z["D"][i,0,0],pred=out[i,0,0],
                     real_code=real[i,0,0]*256,ideal=target[i,0,0],
                     changed=np.count_nonzero(out[i]!=baseline[i]),diff=np.count_nonzero(out[i]!=target[i])))
    with (dest/"results.csv").open("x",newline="") as f:
        writer=csv.DictWriter(f,list(records[0]),lineterminator="\n")
        writer.writeheader()
        writer.writerows(records)
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda m:check_one(root,oracle,m),MODES))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("root",type=Path)
    p.add_argument("oracle",type=Path)
    args=p.parse_args()
    go(args.root.resolve(),args.oracle.resolve())
