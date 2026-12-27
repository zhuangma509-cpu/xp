"""Read-only replay of the analysis and every saved internal event trace."""
import gzip
import os
import json
import tempfile
from pathlib import Path
import sys
from model import np, ref, HERE, ROOT, stress, evaluate
from build import build
from bound import proof
from equal_compare import compare
from guard import test as check_guard
from guard_rtl import check as check_joint
from model import integer
from study import assess, read_csv
from sensitivity import run as sensitivity
from vectors import LEGACY,VARIANTS
from internal import check


def verify(results):
    assert __debug__, "run with python -B, never -O"
    fast={"eco":8,"eco6":6,"eco4":4,"exact321":4}
    assert proof()==json.loads((results/"bound.json").read_text())
    with tempfile.TemporaryDirectory(dir=HERE) as tmp:
        temp=Path(tmp)
        assess(results,temp/"study")
        compare(temp)
        check_guard(temp)
        for name in ["math.csv","pairs.csv","guard.csv"]:
            assert (temp/name).read_bytes()==(results/"equal"/name).read_bytes()
        assert "PASS vectors=1572843 equal=524282" in (results/"equal/rtl.log").read_text()
        sensitivity(temp/"sensitivity")
        for file in (temp/"sensitivity").iterdir():
            assert file.read_bytes()==(results/"sensitivity"/file.name).read_bytes(),file
        for file in (temp/"study").iterdir():
            assert file.read_bytes()==(results/"study"/file.name).read_bytes(),file
        for name,(exp,drop) in VARIANTS.items():
            if name=="base2": continue
            original=results/("legacy" if name in LEGACY else "full")/name/"design"
            d=temp/name
            build(d,2,exp,drop)
            for path in d.rglob("*"):
                if path.is_file():
                    assert path.read_bytes()==(original/path.relative_to(d)).read_bytes(),path
            physical_root=HERE.parent/"results"/dict(u10="l2u",curve10="l2c",curve10_u10="l2cu").get(name,name)
            if (physical_root/"ooc/inputs.json").is_file():
                hashes=json.loads((physical_root/"ooc/inputs.json").read_text())["sha256"]
                assert all(ref.sha((original/k).read_bytes())==v for k,v in hashes.items())
    public=ref.public()[0]
    data={"public":public,"stress":stress(),
          "directed":np.fromfile(results/"tails/cases.u16be",">u2").reshape(-1,3,16,32),
          "witness":np.fromfile(results/"witness/qkv.u16be",">u2").reshape(-1,3,16,32)}
    total=observations=0
    for directory,required,count in [
        ("internal",set(fast)|set(VARIANTS),92),
        ("witness/rtl",set(fast)|{"wide","base2","curve10_u10"},10)]:
        for name in sorted(required):
            folder=results/directory/name
            for line in (folder/"sources.sha256").read_text().splitlines():
                sha,path=line.split("  ",1)
                assert ref.sha((ROOT/path).read_bytes())==sha,path
            table=read_csv(folder/"frames.csv")
            assert len(table)==count and len(set(r["label"] for r in table))==count
            def frame(label):
                group,index=label.rsplit("_",1)
                return data[group][int(index)]
            x=np.stack([frame(r["label"]) for r in table]).astype(np.int64)
            tag=("base2" if name=="exact321" else "wide") if name in fast else name
            state=evaluate(x,*VARIANTS[tag])
            stages=fast.get(name,16)
            for i,row in enumerate(table):
                case=folder/row["label"]
                y=(case/"actual.u16be").read_bytes()
                trace=gzip.decompress((case/"events.log.gz").read_bytes())
                assert row["qkv_sha"]==ref.sha(x[i].astype(">u2").tobytes())
                assert y==state["out"][i].astype(">u2").tobytes() and ref.sha(y)==row["actual_sha"]
                assert ref.sha(trace)==row["event_sha"]
                values={k:v[i] for k,v in state.items()}
                counters=check(row["label"],trace.decode(),x[i],values,tag,name in fast,stages)
                assert all(row[k]==str(v) for k,v in counters.items())
                total+=1
                observations+=len(trace.splitlines())
    joint=results/"equal/joint"
    x=np.fromfile(joint/"cases.u16be",">u2").reshape(-1,3,16,32)
    state=evaluate(x,"wide",11)
    y=integer(x,"wideeq",11)
    runs=read_csv(joint/"summary.csv")
    assert len(runs)==36 and len({(r["core"],r["case"]) for r in runs})==36
    for pos,r in enumerate(runs):
        i=pos%9
        wd=joint/r["core"]/r["case"]
        for row in (wd.parent/"sources.sha256").read_text().splitlines():
            sha,path=row.split("  ",1)
            assert ref.sha((ROOT/path).read_bytes())==sha
        log=gzip.decompress((wd/"sim.log.gz").read_bytes()).decode()
        values=check_joint(log,state,i,y,int(r["first"]),int(r["cycles"]))
        assert values==tuple(int(r[key]) for key in ("ties","min_guard","max_guard"))
        assert (wd/"actual.u16be").read_bytes()==y[i].astype(">u2").tobytes()
    print("PASS 36 additional default-mode runs, 18432 nonrestoring guard residuals and outputs")
    print(f"PASS replayed {total} original teacher starts, {observations} saved internal events, 6 full RTL cohorts, bound <9 before final rounding")


if __name__=="__main__":
    verify(Path(sys.argv[1]).resolve() if len(sys.argv)>1 else HERE/"results")
