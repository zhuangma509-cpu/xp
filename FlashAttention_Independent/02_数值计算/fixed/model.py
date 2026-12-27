"""PV compaction integer model, independent of HDL, ROM files and numeric model.

U1 and U2 are full eight-product sums. B1,B2 round each sum to the
reduced bank precision *before* rescaling. No floating division on valid
code paths. Shared reference is used only for public inputs and metrics.
"""
import argparse
import csv
from decimal import Decimal, localcontext, ROUND_HALF_EVEN
import hashlib
from pathlib import Path
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]/"common/golden"))
import reference as ref

SPECS = {"base2":(False,0),"u5":(False,5),"u10":(False,10),"u14":(False,14),
         "curve10":(True,0),"curve10_u10":(True,10)}
MAX_PV = 8 * 32768 * 65535


def rne(n, d):
    q, r = np.divmod(n, d)
    return q + ((r+r > d) | ((r+r == d) & (q % 2 == 1)))


def tables(digits):
    with localcontext() as ctx:
        ctx.prec = digits
        D = Decimal
        def code(x):
            return int(x.to_integral_value(rounding=ROUND_HALF_EVEN))
        frac = [code(32768*D(2)**(-D(i)/256)) for i in range(256)]
        node = [code(32768*(-D(i)/16).exp()) for i in range(257)]
        den = 1 - (-D(1)/16).exp()
        corr = [0]
        for i in range(1,63):
            s = 64*i + D("31.5")
            corr.append(code(1024*(1-(-s/65536).exp())/den - 16*i - D("7.5")))
        corr.append(0)
        return frac,node,corr


if tables(72) != tables(108):
    raise ValueError("table precision")
FRAC,NODE,CORR = [np.array(v,dtype=np.int64) for v in tables(108)]


def exp_code(gap, curve):
    g = np.minimum(gap, (1<<20)-1)
    if curve:
        i, low = np.divmod(g,4096)
        f = low//4 + CORR[low//64]
        code = rne(NODE[i]*(1024-f) + NODE[i+1]*f, 1024)
    else:
        index = rne(g*94548, 1<<24)
        code = rne(FRAC[index%256], 1<<(index//256))
    return np.where(gap>=1<<20, 0, code)


def evaluate(x, curve, t):
    q,k,v = ref.codes(x).transpose(1,0,2,3)
    s = q @ k.swapaxes(1,2)
    left,right = np.split(s,2,axis=2)
    m = np.max(left,axis=2,keepdims=True)
    peak = np.maximum(m, np.max(right,axis=2,keepdims=True))
    p1,p2,a = (exp_code(g,curve) for g in (m-left,peak-right,peak-m))
    d1,d2 = (p.sum(axis=2,keepdims=True) for p in (p1,p2))
    d = (d2<<1) + rne(d1*a, 16384)
    u1,u2 = p1 @ v[:,:8,:], p2 @ v[:,8:,:]
    b1,b2 = (rne(u,1<<t) for u in (u1,u2))
    scaled = b1*a
    c = b2 + rne(scaled,32768)
    n = c<<(t+1)
    y = rne(n,d)
    assert s.max() <= 32*65535**2 and s.min() >= 0
    assert max(p1.max(),p2.max(),a.max()) <= 32768
    assert d.min() >= 65536 and d.max() <= 1048576
    assert max(u1.max(),u2.max()) <= MAX_PV
    assert max(b1.max(),b2.max()) < 1<<(34-t)
    assert scaled.max() < 1<<(49-t)
    assert c.max() < 1<<(35-t) and n.max() < 1<<36
    return dict(S=s,P1=p1,P2=p2,A=a,D1=d1,D2=d2,D=d,U1=u1,U2=u2,B1=b1,B2=b2,
                scaled=scaled,C=c,N=n,Y=y,O=np.minimum(y,65535))


def coverage(z, mode, dataset):
    t = SPECS[mode][1]
    n,d = z["N"],z["D"]
    row = dict(mode=mode,dataset=dataset,frames=len(n),words=n.size,
               full=(z["O"]==65535).sum(), above_full_exact=(n>65535*d).sum(),
               clip=(z["Y"]>65535).sum(), final_ties=((n%d)*2==d).sum(),
               scaled_ties=((z["scaled"]%32768)==16384).sum())
    for name in ("U1","U2"):
        for parity in (0,1):
            raw=z[name]
            row[f"{name}_half_parity{parity}"]=(((raw%(1<<t))*2==1<<t)&((raw>>t)%2==parity)).sum()
    for field in ("D","U1","U2","B1","B2","scaled","C","N","Y"):
        row[field+"_min"]=z[field].min()
        row[field+"_max"]=z[field].max()
    return row


def csv_out(file, rows):
    with file.open("x",newline="") as f:
        w=csv.DictWriter(f,list(rows[0]),lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def record(z, mode, dataset, index, reason, real, target, baseline):
    f,r,c = index
    row = dict(mode=mode,dataset=dataset,reason=reason,id=f,row=r,col=c,real_codes=real[f,r,c]*256,
               ideal=target[f,r,c],uncompacted=baseline[f,r,c])
    for key,x in z.items():
        row[key] = " ".join(map(str,x[f,r])) if key in ("S","P1","P2") else x[f,r,0 if x.shape[2]==1 else c]
    return row


def run(dest, oracle):
    dest.mkdir(exist_ok=True,parents=True)
    if any(dest.iterdir()):
        raise ValueError("model output directory must be empty")
    x, meta = ref.public()
    stress = np.fromfile(oracle/"stress.qkv.u16be",">u2").reshape(-1,3,16,32)
    groups = dict(teacher=[0], all=list(range(len(x))),unique=sorted(
        np.unique([m["sha"] for m in meta],return_index=True)[1]))
    for j,m in enumerate(meta):
        groups.setdefault("suite_"+m["suite"],[]).append(j)
    stats, events, examples, checks, paired = [],[],[],[],[]
    for dataset,data,subsets in [("public",x,groups),("stress",stress,dict(stress=list(range(len(stress)))))]:
        real,target=ref.mathematical(data)
        outputs={}
        for mode,(curve,t) in SPECS.items():
            z=evaluate(data,curve,t)
            out=z["O"]
            base=outputs.get("curve10" if curve else "base2",out)
            outputs[mode]=out
            name=f"{mode}.{dataset}.u16be"
            raw=out.astype(">u2").tobytes()
            other=(oracle/name).read_bytes()
            if raw!=other:
                bad=np.argwhere(out!=np.frombuffer(other,">u2").reshape(out.shape))[0]
                raise ValueError(f"independent mismatch {name} {bad}")
            if mode=="base2":
                np.testing.assert_array_equal(out,ref.integer(data))
            checks.append(dict(file=name,words=out.size,mismatches=0,sha256=hashlib.sha256(raw).hexdigest()))
            events.append(coverage(z,mode,dataset))
            for label,ids in subsets.items():
                ix=np.asarray(ids)
                stats.append(dict(mode=mode,group=label,**ref.metrics(out[ix],real[ix],target[ix],ix)))
                da=np.abs(out[ix]-target[ix])-np.abs(base[ix]-target[ix])
                diff=out[ix]-base[ix]
                paired.append(dict(mode=mode,group=label,ref="curve10" if curve else "base2",words=diff.size,
                                   changed=(diff!=0).sum(),improved=(da<0).sum(),worse=(da>0).sum(),
                                   peak_change=np.abs(diff).max(),delta_mae=da.mean()))
            # Bound from three roundings in C and one full-precision merge rounding.
            if t and np.max(np.abs(out-base)) > 1:
                raise ValueError(f"unexpected extra quantization error: {mode}")
            err=np.abs(out-target)
            def worst(a):
                return np.unravel_index(a.argmax(),a.shape)
            cases=[(worst(err),"max_abs_error"),(worst(err-np.abs(base-target)),"max_added_error")]
            if dataset=="public":
                cases.extend([((938,12,2),"old_BASE2_peak"),((552,0,0),"old_LUT_peak")])
            elif len(data)>31:
                cases.extend([((4,0,0),"clip_probe"),((31,0,0),"width_probe")])
            if z["Y"].max()>65535:
                cases.append((tuple(np.argwhere(z["Y"]>65535)[0]),"saturation"))
            for index,reason in cases:
                examples.append(record(z,mode,dataset,index,reason,real,target,base))
            print(name,"words",out.size,"diff_math",np.count_nonzero(err),"mae",err.mean(),
                  "max",err.max(),"changed",np.count_nonzero(out!=base),"clip",events[-1]["clip"])
    for label,items in [("metrics",stats),("coverage",events),("counterexamples",examples),
                        ("paired",paired),("crosscheck",checks)]:
        csv_out(dest/(label+".csv"),items)
    print("PASS independent output match",sum(r["words"] for r in checks),"words")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out",type=Path)
    parser.add_argument("oracle",type=Path)
    args=parser.parse_args()
    run(args.out,args.oracle)
