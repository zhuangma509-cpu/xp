"""Read-only candidate evidence audit. Re-evaluate all retained output words and trace hashes."""
import argparse
import csv
import gzip
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

import numpy as np

from model import HERE,SPECS,ref,evaluate
from boundary import boundary
from build import MODES
from check import require

COMMON=HERE.parents[1]/"common"


def get(path):
    return json.loads(path.read_text())


def sha(data):
    return sha256(data).hexdigest()


def inspect(root,oracle):
    subprocess.run([sys.executable,"-B",COMMON/"tools/verify.py"],check=True)
    with (oracle/"metrics.csv").open() as f:
        numeric={(r["dataset"],r["mode"],r["group"]):r for r in csv.DictReader(f)}
    with (root/"model/metrics.csv").open() as f:
        metrics=list(csv.DictReader(f))
    fields=0
    for row in metrics:
        stress_set=row["group"]=="stress"
        key=("stress" if stress_set else "public",row["mode"],"all" if stress_set else row["group"])
        for label,value in row.items():
            if label in ("mode","group"):
                continue
            require(float(value)==float(numeric[key][label]), (key,label,value,numeric[key][label]))
            fields+=1
    require(len(metrics)==108 and fields==2052,"metric table shape")
    print(f"PASS independent numeric and fixed metrics agree: {len(metrics)} rows, {fields} fields")
    public=ref.public()[0]
    stress=np.fromfile(oracle/"stress.qkv.u16be",">u2").reshape(-1,3,16,32)
    all_x=np.concatenate((public,stress))
    stim=all_x.astype(">u2")
    for mode in MODES:
        folder=root/mode
        rtl=folder/"rtl"
        report=get(rtl/"summary.json")
        require(report["kind"]=="candidate" and report["status"]=="PASS" and report["public_count"]==1200,mode)
        require(report["protocol"]=="full" and report["extra_count"]==len(stress),mode)
        for line in (folder/"design/candidate.sha256").read_text().splitlines():
            digest,name=line.split()
            require(digest==sha((folder/"design"/name).read_bytes()),name)
        inputs=get(rtl/"inputs.json")
        require(inputs["EXP_MODE"]==1,"mode")
        for key,digest in inputs["sha256"].items():
            # Resolve inputs by role so moving the working directory is harmless.
            path=Path(key)
            if path.name.endswith(".u16be"):
                path=oracle/path.name
            elif path.name=="check.py":
                path=HERE.parent/"sim/check.py"
            elif path.name=="SHA256SUMS":
                path=COMMON/"baseline/fa350/SHA256SUMS"
            elif path.name in ("course.sh","course_watch.sv"):
                path=COMMON/"tools"/path.name
            elif path.name=="synth.f":
                path=folder/"design/synth.f"
            else:
                path=folder/"design/rtl"/path.name
            require(sha(path.read_bytes())==digest,path)
        codes=evaluate(all_x,*SPECS[mode])["O"].astype(">u2")
        require(codes[:1200].tobytes()==(oracle/f"{mode}.public.u16be").read_bytes(),"public oracle")
        require(codes[1200:].tobytes()==(oracle/f"{mode}.stress.u16be").read_bytes(),"stress oracle")
        require(codes[0].tobytes()==bytes.fromhex((rtl/"teacher/rtl_output.mem").read_text()),"teacher")
        require(report["public_actual_sha256"]==sha(codes[:1200].tobytes()),"public SHA")
        with (rtl/"frames.csv").open() as f:
            records=list(csv.DictReader(f))
        i=0
        ids=[]
        covered=0
        for run in report["runs"]:
            name=run["name"]
            sub=rtl/name
            bus=gzip.decompress((sub/"bus.log.gz").read_bytes())
            require(sha(bus)==run["raw_bus_sha256"] and bus.count(b"\n")==run["bus_beats"],name)
            data=(sub/"actual.u16be").read_bytes()
            require(sha(data)==run["readback_sha256"],name)
            offset=0
            for j in range(run["completed"]+run["aborted"]):
                row=records[i]
                i+=1
                index=int(row["id"])
                require(row["run"]==name and int(row["entry"])==j,row)
                require(sha(stim[index].tobytes())==row["qkv_sha256"],row)
                expected=codes[index].tobytes()
                require(sha(expected)==row["expected_sha256"],row)
                if int(row["cut"]):
                    require(row["rtl_sha256"]=="aborted",row)
                    continue
                if name.startswith("public"):
                    ids.append(index)
                require(sha(expected)==row["rtl_sha256"] and data[offset:offset+1024]==expected,row)
                require(tuple(int(row[k]) for k in ["cycles","reads","writes","first","last"])==(350,192,64,210,350),row)
                offset+=1024
                covered+=512
            require(offset==len(data),name)
        require(ids==list(range(1200)) and i==len(records),"frame coverage")
        require(sum(r["aborted"] for r in report["runs"])==86,mode)
        require(covered==(1200+122+len(stress))*512,mode)
        trace=get(folder/"trace/summary.json")
        require(sha(gzip.decompress((folder/"trace/internal.log.gz").read_bytes()))==trace["log_sha256"],mode)
        require(trace["frames"]==12+len(stress) and trace["status"]=="PASS",mode)
        if mode!="curve10_u10":
            trial=get(folder/"unit/summary.json")
            require(sha(gzip.decompress((folder/"unit/vectors.mem.gz").read_bytes()))==trial["input_sha256"],mode)
            require(sha((folder/"unit/quotient.u16be").read_bytes())==trial["output_sha256"],mode)
        bx=boundary()
        require(bx.astype(">u2").tobytes()==(root/"boundary/qkv.u16be").read_bytes(),"boundary inputs")
        require(evaluate(bx,*SPECS[mode])["O"].astype(">u2").tobytes()==
                (folder/"boundary/rtl/stress/actual.u16be").read_bytes(),"boundary outputs")
        print(f"PASS {mode} enhanced_readback_words={covered} public_words=614400 "
              f"stress_words={len(stress)*512} protocol_repeats=122 aborts=86 extra_boundary_words=4096")
    require("lane=7 addr=2047" in (root/"negative/expected_failure.log").read_text(),"fault")
    print("PASS candidate sources, bus payload hashes, readbacks, intermediate and unit evidence, negative control")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("root",type=Path)
    p.add_argument("oracle",type=Path)
    args=p.parse_args()
    inspect(args.root.resolve(),args.oracle.resolve())
