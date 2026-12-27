"""One controlled extension to the equal-tail family, varying only the first tile."""
from decimal import Decimal as D, localcontext, ROUND_HALF_EVEN
import sys
from tail import original_tb
from prepare import ref, Path, evaluate, np, exponent, checksum
from unit import table
from model import rne

def target(gap,offset,precision):
    with localcontext() as ctx:
        ctx.prec=precision
        weights=(-D(gap)/65536).exp()*(8+7*(-D(offset)/65536).exp())
        val=65535*weights/(1+weights)
        return str(val),int(val.to_integral_value(rounding=ROUND_HALF_EVEN))

def main(out):
    folder=out/"unequal"
    folder.mkdir()
    x=np.arange(1048577)
    gap=433476
    s=np.exp(-gap/65536)*(8+7*np.exp(-x/65536))
    real=65535*s/(1+s)
    margin=np.min(abs(real%1-.5))
    assert margin>1e-8
    sweep=[]
    for mode in ("curve10","lut","base2"):
        p=exponent(x,mode)
        a=exponent(gap,mode)
        d=2*(32768+7*a)+rne((32768+7*p)*a,16384)
        u=7*a*65535+rne((32768+7*p)*65535*a,32768)
        y=rne(2*u,d)
        delta=abs(y-np.rint(real).astype(np.int64))
        sweep.append(dict(mode=mode,gap=gap,offsets=len(x),max_abs=delta.max(),first_offset=delta.argmax(),
                          worst_count=(delta==delta.max()).sum(),min_half_margin=margin))
    table(folder/"sweep.csv",sweep)
    offset=int(sweep[0]["first_offset"])
    assert offset==68
    q,k,v=np.zeros((3,16,32),np.int64)
    q[:,:2]=[65535,1]
    k[8,:2]=divmod(gap+offset,65535)
    k[[0,*range(9,16)],1]=offset
    v[:,::2]=65535
    v[8,::2]=0
    v[8,1::2]=65535
    stimulus=np.stack([q,k,v])[None,...]
    stimulus.astype(">u2").tofile(folder/"case.qkv.u16be")
    output,code=ref.mathematical(stimulus)
    a80,t80=target(gap,offset,80)
    a112,t112=target(gap,offset,112)
    assert t80==t112==code[0,0,0] and a80[:70]==a112[:70]
    trace=[]
    for mode in ("curve10","base2","lut"):
        m=evaluate(stimulus,mode)
        y=m["out"][0]
        original_tb(folder/mode,mode,stimulus[0],y,out)
        trace.append(dict(mode=mode,gap=gap,offset=offset,P0=" ".join(map(str,m["p0"][0,0])),
                          P1=" ".join(map(str,m["p1"][0,0])),A=m["a"][0,0,0],D=m["d"][0,0,0],
                          U=m["u"][0,0,0],U_odd=m["u"][0,0,1],target80=a80,target112=a112,
                          target=t112,target_odd=code[0,0,1],pred=y[0,0],pred_odd=y[0,1],
                          error=y[0,0]-t112,error_odd=y[0,1]-code[0,0,1],
                          rtl_sha256=checksum(folder/mode/"rtl_output.mem")))
    table(folder/"rtl.csv",trace)
    print("PASS offset",offset,"max",sweep[0]["max_abs"],"target",t112,
          "predicted and RTL",[(r["mode"],int(r["pred"]),int(r["pred_odd"])) for r in trace])

if __name__=="__main__":
    main(Path(sys.argv[1]).resolve())
