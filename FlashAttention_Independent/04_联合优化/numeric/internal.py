"""Use the unchanged teacher TB and course watcher, add an independent observer.

Rebuild expected QK, P/A/D, input feeds, raw and stored PV, and every numerator,
divisor and quotient from the input. The trace parser never queries a DUT table.
"""
import argparse
from collections import Counter
import gzip
import json
import os
import shlex
from pathlib import Path
import concurrent.futures
from model import np, ref, stress, evaluate, exponent, ROOT, HERE
from unit import csvfile, run
from vectors import VARIANTS
from build import BASE, SM2


def pack(a,bits):
    return sum(int(z) << (bits*i) for i,z in enumerate(a))


def check(case,sig,arr,values,key,eco,stages):
    q,k,v = arr
    raw=values
    exp,drop=VARIANTS[key]
    score, p, a = (raw[k] for k in ("score","p","a"))
    m0,m = raw["m0"][:,0],raw["m"][:,0]
    gap = m-m0
    av = exponent(gap,exp)
    seen = {s:set() for s in "IQEFSDPTMN"}
    first,last={},{}
    entered,taken={},{}
    for line in sig.splitlines():
        event,cycle,*fields=line.split()
        cycle=int(cycle)
        first.setdefault(event,cycle)
        last[event]=cycle
        # int(...,16) rejects X or Z on any observed valid payload.
        mark,*got = [int(s,16) for s in fields]
        if event=="I":
            pv,g,b,t=mark>>4,(mark>>3)&1,(mark>>2)&1,mark&3
            beat = got.pop(0)
            mark = mark*32+beat
            assert 0<=beat<(8 if pv else 32)
            odd=[0]*8
            if not pv:
                assert t==0
                lhs=q[8*g:8*g+8,beat]
                rhs=k[8*b:8*b+8,beat]
            else:
                if eco and g==1:
                    rows=[8+4*(t>>1)+2*(i//4)+(i%2) for i in range(8)]
                    col=16*(t%2)
                    odd=v[8*b+beat,col+8:col+16]
                else:
                    rows=list(range(g*8,g*8+8)); col=8*t
                lhs = p[rows,8*b+beat]
                rhs = v[8*b+beat,col:col+8]
            want=[pack(z,16) for z in (lhs,rhs,odd)]
        elif event in "QS":
            r=8*(mark>>4)+mark%8
            b=(mark>>3)&1
            z=slice(8*b,8*b+8)
            if event=="Q":
                want=[pack(score[r,z],37)]
            else:
                want=[pack(p[r,z],16),p[r,z].sum(),a[r,0] if b else 0,raw["d"][r,0] if b else 0,
                      m0[r],m[r] if b else m0[r]]
        elif event in "EF":
            is_a,g,b,r,t=mark>>7,(mark>>6)&1,(mark>>5)&1,(mark>>2)&7,mark&3
            r+=8*g
            if is_a:
                assert b==1 and r%2==0 and t==1
                dif=gap[r:r+2]
                out=av[r:r+2]
            else:
                z=slice(8*b+2*t,8*b+2*t+2)
                dif=(m[r] if b else m0[r])-score[r,z]
                out=p[r,z]
            if event=="E":
                want=[pack(dif,37)]
                entered[mark]=cycle
            else:
                assert cycle==entered[mark]+4
                want=[pack(out,16)]
        elif event=="D":
            want=[raw["d0"][mark,0]*a[mark,0],raw["d1"][mark,0],raw["d"][mark,0]]
        elif event=="P":
            g,b,t,u=mark>>6,(mark>>5)&1,(mark>>3)&3,mark&7
            if eco and g:
                r=8+4*(t>>1)+2*(u>>2)+(u&1)
                col=16*(t%2)+8*((u>>1)&1)
            else:
                r,col=8*g+u,8*t
            z=slice(col,col+8)
            want=[pack(raw[f"u{b}"][r,z],37),pack(raw[f"b{b}"][r,z],24) if drop else 0]
            mark=(r,b,col)
        else:
            h,part=divmod(mark,8)
            assert part<2 and h<64
            r=8*(h//32)+h%8
            start=8*((h>>3)&3)+4*part
            z=slice(start,start+4)
            if event=="T":
                taken[mark]=cycle
                want=[pack(raw[s][r,z],24) if drop else 0 for s in ("b0","b1")]
                want.extend([a[r,0],raw["d"][r,0]])
            if event=="M":
                assert cycle==taken[mark]+2
                want=[pack(raw["n"][r,z]//2,35),raw["d"][r,0]]
            if event=="N":
                assert cycle==taken[mark]+2+stages
                want=[pack(raw["out"][r,z],16)]
        if mark in seen[event] or [int(i) for i in want]!=got:
            raise AssertionError((case,line,mark,want,got))
        seen[event].add(mark)
    counts={s:len(data) for s,data in seen.items()}
    assert counts==dict(I=256,Q=32,E=136,F=136,S=32,D=16 if eco else 0,P=128,T=128,M=128,N=128),counts
    return {**counts,**{f"{e}_{label}":when.get(e,0) for label,when in [("first",first),("last",last)] for e in seen}}


def mem(x):
    return "".join(f"{int(z):04x}\n" for z in x.reshape(-1))


def execute(dest,results,name,jobs,quick,witness_only=False):
    eco=name in ("eco","eco6","eco4","exact321")
    tag=("base2" if name=="exact321" else "wide") if eco else name
    stages={"eco":8,"eco6":6,"eco4":4,"exact321":4}.get(name,16)
    cycles,first=(317+stages,191+stages) if eco else (350,210)
    exp,drop=VARIANTS[tag]
    design=(HERE.parent/"results"/name/"design" if eco else
            SM2.parent.parent if name=="base2" else
            results/("legacy" if name in ("curve10","u10","curve10_u10") else "full")/name/"design")
    manifest=(design/"synth.f").read_text().splitlines()
    sources=[design/f for f in manifest]
    if eco:
        cfg=json.loads((design.parent/"config.json").read_text())
        assert cfg["recipe"]["mode"]==tag and cfg["cycles"]==cycles and cfg["first"]==first and cfg["recipe"]["stages"]==stages
        assert all(ref.sha((design/k).read_bytes())==v for k,v in cfg["sha256"].items())
    out=dest/name
    out.mkdir(parents=True)
    flags = (["-DECO"] if eco else []) + (["-DCOMPACT"] if drop else [])
    probe=HERE/"internal.sv"
    if eco and stages!=8:
        adapted=out/"internal.sv"
        adapted.write_text(probe.read_text().replace("FINAL=9;",f"FINAL={stages+1};"))
        probe=adapted
    files=[*sources,BASE/"tb/simple_sram_8port.v",BASE/"tb/tb_flash_attention.v",ROOT/"common/tools/course_watch.sv",probe]
    (out/"sources.sha256").write_text("".join(ref.sha(f.read_bytes())+"  "+os.path.relpath(f,ROOT)+"\n" for f in files))
    run(out,[["iverilog","-g2012","-s","tb_flash_attention","-s","course_watch","-s","internal_monitor",
        "-DFA_EXP_MODE=1",*flags,"-o","sim",*files]],out/"compile.log",False)
    public,meta=ref.public()
    ids=[0,1,2,4,7,172,240,497,552,560,568,583,765,832,864,897,938,987,1072,1078,1199]
    pressure=stress()
    extras=np.fromfile(results/"tails/cases.u16be",">u2").reshape(-1,3,16,32).astype(np.int64)
    x=np.concatenate([public[ids],pressure,extras])
    labels=[f"public_{i}" for i in ids]+[f"stress_{i}" for i in range(len(pressure))]+[f"directed_{i}" for i in range(len(extras))]
    if witness_only:
        assert not quick
        x=np.fromfile(results/"witness/qkv.u16be",">u2").reshape(-1,3,16,32).astype(np.int64)
        labels=[f"witness_{i}" for i in range(len(x))]
    expected=evaluate(x,exp,drop)
    if not witness_only: assert expected["out"][-len(extras):].astype(">u2").tobytes()==(results/"tails"/f"{tag}.u16be").read_bytes()
    def one(idx):
        label=labels[idx]
        case=out/label
        build=case/"build"
        build.mkdir(parents=True)
        y=expected["out"][idx]
        for key,data in zip(("q","k","v","expected"),(*x[idx],y)):
            (build/f"{key}.mem").write_text(mem(data))
        txt=run(case,[["vvp","-N",out/"sim"]],case/"run.log",False)
        assert txt.splitlines().count(f"PASS: all 512 output words match golden ({cycles} compute cycles)")==1
        assert txt.splitlines().count(f"COURSE cycles={cycles} first={first} last={cycles} read_beats=192 write_beats=64 read_words=1536 write_words=512 order=strict")==1
        actual=bytes.fromhex((build/"rtl_output.mem").read_text())
        assert actual==y.astype(">u2").tobytes()
        raw=(case/"events.log").read_bytes()
        row=check(label,raw.decode(),x[idx],{s:v[idx] for s,v in expected.items()},tag,eco,stages)
        (case/"events.log.gz").write_bytes(gzip.compress(raw,mtime=0))
        (case/"events.log").unlink()
        (case/"actual.u16be").write_bytes(actual)
        for f in build.iterdir(): f.unlink()
        build.rmdir()
        return dict(name=name,label=label,cycles=cycles,first=first,qkv_sha=ref.sha(x[idx].astype(">u2").tobytes()),
                    actual_sha=ref.sha(actual),event_sha=ref.sha(raw),**row)
    with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as pool:
        rows=list(pool.map(one,[0,2,len(ids)+len(pressure)+2] if quick else range(len(x))))
    csvfile(out/"frames.csv",rows)
    (out/"sim").unlink()
    print("PASS teacher+monitor",name,len(rows),"frames",cycles,"cycles",
          "observations/frame",sum(rows[0][e] for e in "IQEFSDPTMN"),flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out",type=Path)
    parser.add_argument("--results",type=Path,default=HERE/"results")
    parser.add_argument("--names",nargs="+",default=["eco","wide","fine","curve10","u10","curve10_u10","fine_u10","base2"])
    parser.add_argument("--jobs",type=int,choices=range(1,7),default=3)
    parser.add_argument("--quick",action="store_true")
    parser.add_argument("--witness",action="store_true")
    args=parser.parse_args()
    for name in args.names:
        execute(args.out.resolve(),args.results.resolve(),name,args.jobs,args.quick,args.witness)
