"""Compute paired metrics from exact readbacks and certify worst-case witnesses."""
import csv
import json
from pathlib import Path
from functools import lru_cache
from fractions import Fraction
import sys
import gzip
import itertools
from model import np, ref, stress, evaluate, interpolate, GOLD, HERE
from unit import csvfile
from vectors import VARIANTS, LEGACY


def read_csv(file):
    with file.open() as f:
        return list(csv.DictReader(f))


def audit_rtl(root,tag,expected,results):
    # The original runner checks event-level clocks. We now rehash its raw buses
    # and rebuild every complete frame in the plans from the new integer model.
    if tag == "base2":
        return
    part=root/("legacy" if tag in LEGACY else "full")/tag
    check=part/"check"
    summary=json.loads((check/"summary.json").read_text())
    assert summary["status"]=="PASS" and summary["protocol"]=="full" and summary["mismatch"]==0
    assert summary["public_count"]==1200 and summary["extra_count"]==32
    assert summary["first"]==210 and summary["cycles"]==summary["last"]==350
    n=0
    for run in summary["runs"]:
        where=check/run["name"]
        plan=[tuple(map(int,r.split())) for r in (where/"plan.txt").read_text().splitlines()]
        got=(where/"actual.u16be").read_bytes()
        ids=[p[0] for p in plan if not p[5]]
        assert got==expected[ids].astype(">u2").tobytes()
        assert run["readback_sha256"]==ref.sha(got)
        bus=gzip.decompress((where/"bus.log.gz").read_bytes())
        assert ref.sha(bus)==run["raw_bus_sha256"]
        assert len(bus.splitlines())==run["bus_beats"]
        n+=len(ids)
    assert n==1200+32+122
    assert summary["public_actual_sha256"]==ref.sha(expected[:1200].astype(">u2").tobytes())
    assert bytes.fromhex((check/"teacher/rtl_output.mem").read_text())==expected[0].astype(">u2").tobytes()
    proto=next(r for r in summary["runs"] if r["name"]=="protocol")
    assert (proto["completed"],proto["aborted"],proto["adjacent"])==(122,86,7)
    results.append(dict(tag=tag,public=1200,stress=32,public_and_stress_words=1232*512,
        mismatches=0,protocol_completed=122,aborted=86,adjacent=7,first=210,cycles=350,
        public_sha=summary["public_actual_sha256"],stress_sha=ref.sha(expected[1200:].astype(">u2").tobytes())))


def certify(root,dest):
    # Bound the exact mathematical output without Float64 or Decimal using interval
    # binary exponentiation. Each positive multiplication rounds outwards.
    limits=json.loads((root/"bound.json").read_text())
    assert limits["codes_u16be_sha256"]==next(r["sha256"] for r in read_csv(root/"unit/lane.csv") if r["name"]=="wide")
    S=limits["scale"]
    @lru_cache(None)
    def expint(gap):
        lo=hi=S
        a,b=limits["ratio_low"],limits["ratio_high"]
        while gap:
            if gap&1:
                lo=lo*a//S
                hi=(hi*b+S-1)//S
            a,b=a*a//S,(b*b+S-1)//S
            gap >>= 1
        return lo,hi
    frames=np.fromfile(root/"witness/qkv.u16be",">u2").reshape(-1,3,16,32).astype(np.int64)
    records=[]
    for i,(q,k,v) in enumerate(frames):
        assert np.all(q==q[0])
        score=q[0]@k.T
        gaps=score.max()-score
        lower,upper=zip(*(expint(int(g)) for g in gaps))
        for j in [0,1]:
            lo=Fraction(sum(int(u)*l for u,l in zip(v[:,j],lower)),sum(upper))
            hi=Fraction(sum(int(u)*h for u,h in zip(v[:,j],upper)),sum(lower))
            target=round(lo)
            assert target==round(hi)
            rtl={}
            for mode in ("eco","wide","curve10_u10","base2"):
                raw=(root/"witness/rtl"/mode/f"witness_{i}/actual.u16be").read_bytes()
                got=np.frombuffer(raw,">u2").astype(np.int64).reshape(16,32)
                assert np.all(got[:,j::2]==got[0,j])
                rtl[mode]=int(got[0,j])
            assert rtl["eco"]==rtl["wide"] and abs(rtl["eco"]-target)<=9
            records.append(dict(case=i,col=j,exact_lower=str(lo),exact_upper=str(hi),code=float(lo),
                target=target,**rtl,wide_signed_error=rtl["wide"]-target))
    csvfile(dest/"certified.csv",records)
    errors=[r["wide_signed_error"] for r in records]
    assert min(errors)==-9 and max(errors)==9


def assess(root,dest):
    dest.mkdir(parents=True)
    metrics=[]; pairs=[]; audit=[]; alpha=[]; trials=[]; worst=[]
    x,meta=ref.public()
    ix=np.unique([r["sha"] for r in meta],return_index=True)[1]
    assert len(ix)==1198
    groups={"all":np.arange(1200),"unique":np.sort(ix),"teacher":np.array([0])}
    for key,samples in itertools.groupby(sorted(range(len(meta)),key=lambda i:meta[i]["suite"]),key=lambda i:meta[i]["suite"]):
        groups["suite_"+key]=np.array(list(samples))
    public=x
    sx=stress()
    for dataset,x,sets in (("public",public,groups),("stress",sx,{"all":np.arange(32)})):
        real,target=ref.mathematical(x)
        assert target.astype(">u2").tobytes()==(GOLD/f"ideal_target.{dataset}.u16be").read_bytes()
        all_out={}
        for name,spec in VARIANTS.items():
            state=evaluate(x,*spec)
            y=state["out"]
            all_out[name]=y
            path=GOLD if name in LEGACY else root/"full/vectors"
            assert y.astype(">u2").tobytes()==(path/f"{name}.{dataset}.u16be").read_bytes()
            if dataset=="public":
                full=np.concatenate([y,evaluate(sx,*spec)["out"]])
                audit_rtl(root,name,full,audit)
            H=65536 if name=="wide" else 32768
            a=state["a"]
            equal=state["m0"]==state["m"]
            special=(a==0)|(a==H)
            assert np.all(a[equal]==H)
            alpha.append(dict(mode=name,dataset=dataset,rows=a.size,unchanged_peak=int(equal.sum()),
                zero=int((a==0).sum()),unit=int((a==H).sum()),unit_new_peak=int(((a==H)&~equal).sum()),
                bypass=int(special.sum()),generic=int((~special).sum()),
                no_bypass_frames=int((~special.any(axis=(1,2))).sum()),
                d_min=state["d"].min(),d_max=state["d"].max(),b_max=max(state["b0"].max(),state["b1"].max()),
                clip=int((state["preclamp"]>65535).sum())))
            t,r,j=np.unravel_index(abs(y-target).argmax(),y.shape)
            worst.append(dict(dataset=dataset,mode=name,frame=t,row=r,col=j,target=target[t,r,j],got=y[t,r,j],
                **{k:" ".join(map(str,v[t,r].ravel())) if v.shape[-1]==16 else v[t,r,min(j,v.shape[-1]-1)]
                   for k,v in state.items()}))
            for group,ids in sets.items():
                metrics.append(dict(dataset=dataset,group=group,mode=name,
                    **ref.metrics(y[ids],real[ids],target[ids],ids)))
        for before,after in itertools.combinations(VARIANTS,2):
            a,b=all_out[before],all_out[after]
            delta=abs(b-target)-abs(a-target)
            frame=delta.sum(axis=(1,2))
            word=np.unravel_index(delta.argmax(),delta.shape)
            pairs.append(dict(dataset=dataset,before=before,after=after,changed=int((a!=b).sum()),
                better=int((delta<0).sum()),same=int((delta==0).sum()),worse=int((delta>0).sum()),
                frames_better=int((frame<0).sum()),frames_same=int((frame==0).sum()),frames_worse=int((frame>0).sum()),
                max_degradation=delta.max(),where="/".join(map(str,word)),target=target[word],old=a[word],new=b[word],
                worst_frame=int(frame.argmax()),worst_frame_mean_delta=frame.max()/512))
        # At fixed Q15, separate the 4 guard bits and the phase refinement.
        for gain in (32768,65535):
            for guards in (0,4):
                for precision,groups_n in ((10,64),(12,128)):
                    for drop in ([0,10] if gain==32768 else [0,11]):
                        func=lambda d:interpolate(d,gain,extra=guards,coord=precision,groups=groups_n)
                        y=evaluate(x,drop=drop,func=func,gain=gain)["out"]
                        trials.append(dict(dataset=dataset,gain=gain,guard=guards,coord=precision,
                            groups=groups_n,drop=drop,alpha="nearest",**ref.metrics(y,real,target)))
        for conv in ("ceil","exactone","ideal"):
            y=evaluate(x,"wide",11,convert="nearest" if conv=="ideal" else conv,ideal_alpha=conv=="ideal")["out"]
            trials.append(dict(dataset=dataset,gain=65535,guard=4,coord=12,groups=128,
                drop=11,alpha=conv,**ref.metrics(y,real,target)))
    for name,rows in [("metrics",metrics),("pairs",pairs),("alpha",alpha),("ablation",trials),("worst",worst),("rtl",audit)]:
        csvfile(dest/(name+".csv"),rows)
    certify(root,dest)
    print("PASS",len(audit),"full RTL readbacks",len(metrics),"metrics",len(pairs),"paired comparisons",
          len(trials),"ablation rows, rational bounds for both signs of 9-code witnesses",flush=True)


if __name__=="__main__":
    assess(Path(sys.argv[1]),Path(sys.argv[2]))
