"""Quantify the curvature correction and endpoint rounding as separate changes."""
from decimal import Decimal, localcontext
import sys, csv
from prepare import np, ref, evaluate, exponent, coefficients, Path
from model import rne
from unit import table

def bound(out):
    c,k,*_=coefficients()
    with localcontext() as ctx:
        ctx.prec=65
        step=1-(-Decimal(1)/16).exp()
        positions=[abs(1024*(1-(-Decimal(r)/65536).exp())/step-int(r//4+k[r//64])) for r in range(4096)]
        error=max(positions)
        rows=[dict(position_abs=str(error),position_at=positions.index(error),
                   slope_bound=str(step*32768),weight_bound=str(1+step*32768*error/1024),
                   C_max=int(c.max()),delta_max=int((c[:-1]-c[1:]).max()),
                   K_max=int(k.max()),C_zero=int((c==0).argmax()))]
    table(out/"bound.csv",rows)

def codes(x, lookup):
    q,k,v=np.moveaxis(x,1,0)
    s=q@k.swapaxes(1,2)
    left=s[:,:,:8].max(2,keepdims=True)
    peak=s.max(2,keepdims=True)
    def get(d):return lookup[np.minimum(d,1<<20)]
    p0,p1,a=get(left-s[:,:,:8]),get(peak-s[:,:,8:]),get(peak-left)
    d=2*p1.sum(2,keepdims=True)+rne(p0.sum(2,keepdims=True)*a,16384)
    u=p1@v[:,8:]+rne((p0@v[:,:8])*a,32768)
    return np.minimum(rne(2*u,d),65535)

def study(out):
    bound(out)
    x,meta=ref.public()
    real,target=ref.mathematical(x)
    d=np.arange(2**20+1)
    truth=32768*np.exp(-d/65536)
    assert np.abs((truth%1)-.5).min()>1e-8
    tail=65535*15*truth/(32768+15*truth)
    assert np.abs((tail%1)-.5).min()>1e-8
    tail=np.rint(tail).astype(np.int64)
    j,r=np.divmod(np.minimum(d,2**20-1),4096)
    k=coefficients()[1]
    rows=[]
    data={}
    def assess(mode,z):
        y=codes(x,z)
        data[mode]=y
        if mode in ("curve10","linear10","base2","lut"):
            np.testing.assert_array_equal(y,evaluate(x,mode)["out"])
        delta=abs(z-truth)
        metrics=ref.metrics(y,real,target)
        expense=abs(rne(65535*15*z,32768+15*z)-tail)
        rows.append(dict(mode=mode,exp_mae=delta.mean(),exp_peak=delta.max(),exp_peak_d=delta.argmax(),
                         monotone=np.all(np.diff(z)<=0),tail_max=expense.max(),tail_arg=expense.argmax(),
                         weight_433476=z[433476],**metrics))
    for mode in ("lut","base2","linear10","curve10"):
        assess(mode,exponent(d,mode))
    # F is unchanged. Guard bits affect only endpoint coefficients.
    for bits in (1,2,3,4):
        with localcontext() as ctx:
            ctx.prec=100
            c=np.array([round((2**(15+bits))*(-Decimal(t)/16).exp()) for t in range(257)],np.int64)
        f=r//4+k[r//64]
        z=rne(c[j]*(1024-f)+c[j+1]*f,1024<<bits)
        z[-1]=0
        assess("curve10_c+"+str(bits),z)
    assess("idealQ15",np.rint(truth).astype(np.int64))
    table(out/"ablation.csv",rows)
    groups={"teacher":[0],"all":list(range(len(x))),"unique":sorted(np.unique([m["sha"] for m in meta],return_index=True)[1])}
    for i,entry in enumerate(meta):
        groups.setdefault("suite_"+entry["suite"],[]).append(i)
    rows=[]
    data["onlyP"]=evaluate(x,"curve10","base2")["out"]
    data["onlyA"]=evaluate(x,"base2","curve10")["out"]
    for group,ids in groups.items():
        ids=np.asarray(ids)
        base=abs(data["base2"][ids]-target[ids])
        for mode in ("lut","base2","linear10","onlyP","onlyA","curve10","idealQ15"):
            y=data[mode][ids]
            diff=abs(y-target[ids])-base
            per_frame=diff.sum((1,2))
            rows.append(dict(mode=mode,group=group,**ref.metrics(y,real[ids],target[ids],ids),
                             better=int((diff<0).sum()),worse=int((diff>0).sum()),
                             frames_better=int((per_frame<0).sum()),frames_worse=int((per_frame>0).sum())))
    table(out/"groups.csv",rows)
    changed=abs(data["curve10"]-target)-abs(data["base2"]-target)
    frame_penalty=changed.mean((1,2))
    positions=[(938,12,2),(552,0,0),(568,0,0),np.unravel_index(changed.argmax(),changed.shape)]
    traces=[]
    for i,r,c in positions:
        for mode in ("lut","base2","curve10"):
            state=evaluate(x[i:i+1],mode)
            def field(name):
                vals=state[name][0,r]
                return int(vals[0]) if vals.size==1 else " ".join(map(str,vals))
            traces.append(dict(frame=i,row=r,col=c,mode=mode,target=target[i,r,c],
                out=state["out"][0,r,c],frame_mae_delta_curve_minus_base=frame_penalty[i],
                p0=field("p0"),p1=field("p1"),a=field("a"),d0=field("d0"),d1=field("d1"),
                m0=field("m0"),m=field("m"),d=field("d"),u=state["u"][0,r,c]))
    table(out/"cases.csv",traces)
    print("PASS compared four direct integer evaluations against the independent sweep")
    print("worst frame MAE regression",frame_penalty.argmax(),frame_penalty.max())

if __name__=="__main__":
    study(Path(sys.argv[1]).resolve())
