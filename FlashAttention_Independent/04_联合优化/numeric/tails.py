"""Search controlled counterexamples, re-evaluate with the common math target.

All family members use 16 copies of Q=[65535,1,...], and integer scores.
A single large V at the winner and its complement exercise both error signs.
"""
from pathlib import Path
import sys
import csv
from model import ref, np, even, exponent, evaluate
from unit import csvfile
from vectors import VARIANTS

MAX = 1048576
FULL = 65535


def family(d,h):
    x = np.zeros((3,16,32),dtype=np.int64)
    q,k,v = x
    q[:,:2] = [FULL,1]
    k[8,:2] = divmod(d+h,FULL)
    k[[0,*range(9,16)],:2] = divmod(h,FULL)
    v[:,::2] = FULL
    v[8,::2] = 0
    v[8,1::2] = FULL
    return x


def search(tag, gap, offset, weights, actual):
    exp,drop = VARIANTS[tag]
    wide = exp == "wide"
    G,H,k = (FULL,65536,1) if wide else (32768,32768,2)
    p = weights[offset]
    e = weights[gap]
    a = e+(e>>15) if wide else e
    den = k*(G+7*e) + even(k*(G+7*p)*a,H)
    # First block contains eight large V in even columns and zero in odd columns.
    b0 = even((G+7*p)*FULL, 1<<drop)
    c_even = even(7*e*FULL, 1<<drop) + even(b0*a,H)
    c_odd = even(G*FULL, 1<<drop)
    y = np.minimum(even(np.stack((c_even+np.zeros_like(den), c_odd+np.zeros_like(den)))*k*(1<<drop),den),FULL)
    delta = np.abs(y - actual)
    j,i = np.unravel_index(delta.argmax(), delta.shape)
    pick = lambda v: int(v[i]) if isinstance(v,np.ndarray) else int(v)
    return dict(mode=tag,family="unequal" if not isinstance(gap,np.ndarray) else "equal",
                n=len(den),maximum=delta[j,i],gap=pick(gap),offset=pick(offset),col=j,
                count=np.count_nonzero(delta==delta.max()),target=actual[j,i],got=y[j,i])


def targets(gap,offset,w):
    mass = w[gap]*(8+7*w[offset])
    y = FULL*mass/(1+mass)
    z = np.vstack([y,FULL-y])
    target = np.rint(z).astype(np.int64)
    # Guard conversion near ties, including the complementary column.
    close = np.flatnonzero(np.min(abs(z%1-.5),axis=0)<=1e-8)
    if len(close):
        for i in close:
            d = gap[i] if isinstance(gap,np.ndarray) else gap
            h = offset[i] if isinstance(offset,np.ndarray) else offset
            target[:,i] = ref.mathematical(family(d,h)[None])[1][0,0,:2]
    return target,len(close)


def main(dest):
    dest.mkdir(parents=True)
    d = np.arange(MAX+1)
    real = np.exp(-d/65536)
    weight = {key:exponent(d,key) for key in ("base2","curve10","fine","wide")}
    equal,nc = targets(d,0,real)
    rows,choices=[],{(433476,68)}
    gaps = {433476,438784,726733,770048}
    for tag, (exp,drop) in VARIANTS.items():
        row = search(tag,d,0,weight[exp],equal)
        rows.append(dict(**row,near_half=nc))
        choices.add((row["gap"],0))
        gaps.add(row["gap"])
    # Rank by |P/gain - exp| weighted by the derivative of the equal-tail ratio.
    # Pick both signs from distinct ranges to keep old and new tails comparable.
    for exp in ("wide","fine"):
        gain = weight[exp][0]
        bias = (weight[exp]-gain*real)/(1+15*real)**2
        for start in range(320000,800000,120000):
            ids = slice(start,start+120000)
            gaps.update([int(start+bias[ids].argmax()),int(start+bias[ids].argmin())])
    for gap in sorted(gaps):
        ideal,nc = targets(gap,d,real)
        for tag, (exp,drop) in VARIANTS.items():
            row = search(tag,gap,d,weight[exp],ideal)
            rows.append(dict(**row,near_half=nc))
    for tag in VARIANTS:
        subset = [r for r in rows if r["mode"]==tag]
        for j in (0,1):
            signed = [r for r in subset if r["col"]==j]
            if signed:
                row = max(signed, key=lambda r:r["maximum"])
                choices.add((row["gap"],row["offset"]))
        top = max(subset,key=lambda r:r["maximum"])
        print("worst",tag,top,flush=True)
    # Verify EVERY selected maximum again, including runner-up gaps, using full matrices.
    keys = sorted({(r["gap"],r["offset"]) for r in rows}|choices)
    x = np.stack([family(*k) for k in keys])
    _,target = ref.mathematical(x)
    for name, spec in VARIANTS.items():
        pred = evaluate(x,*spec)["out"]
        for row in rows:
            if row["mode"] == name:
                i,j = keys.index((row["gap"],row["offset"])),row["col"]
                assert row["target"] == target[i,0,j] and row["got"] == pred[i,0,j]
    csvfile(dest/"sweep.csv",rows)
    cases = []
    for d,h in sorted(choices):
        cases.append((f"tail_{d}_{h}",family(d,h)))
    # Directed input seam: exponent cutoff, overlap of blocks, near-tie rounding, all edges.
    for gap in [1,2,15,16,31,32,4032,4063,4064,4095,4096,4097,724991,724992,770047,770048,1048575,1048576,1048577]:
        cases.append((f"edge_{gap}",family(gap,1)))
    for name,frame in cases[:len(choices)]:
        swapped=frame.copy()
        swapped[1:]=np.roll(frame[1:],8,axis=1)
        cases.append(("swap_"+name,swapped))
    x = np.stack([r[1] for r in cases])
    x.astype(">u2").tofile(dest/"cases.u16be")
    csvfile(dest/"cases.csv",[dict(id=i,name=r[0],sha256=ref.sha(x[i].astype(">u2").tobytes())) for i,r in enumerate(cases)])
    _,target=ref.mathematical(x)
    records=[]
    for name,spec in VARIANTS.items():
        data=evaluate(x,*spec)
        pred=data["out"]
        for idx,(label,_) in enumerate(cases):
            r=dict(mode=name,id=idx,name=label,**ref.metrics(pred[idx:idx+1],ref.mathematical(x[idx:idx+1])[0],target[idx:idx+1]))
            r.update({key:" ".join(map(str,val[idx,0].ravel()[:(16 if key in ("score","p") else 2)])) for key,val in data.items()})
            r.update(target_even=target[idx,0,0],target_odd=target[idx,0,1])
            records.append(r)
        pred.astype(">u2").tofile(dest/f"{name}.u16be")
    csvfile(dest/"traces.csv",records)
    print("PASS",len(gaps),"unequal gaps",len(choices),"tail witnesses",len(cases),"directed cases")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
