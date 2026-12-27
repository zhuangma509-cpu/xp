"""Software-only gain sweep and operation-level input toggle proxies.

No power estimate. Count valid operand changes within each frame in actual paired
order, excluding packet boundaries between independent frames. Model a zero gate
on both inputs, not an assumption about actual switching inside a primitive.
"""
from pathlib import Path
from model import np, ref, evaluate, stress, GOLD, interpolate
from unit import csvfile
import sys


def run(dest):
    dest.mkdir(parents=True)
    x,meta=ref.public()
    sparse=np.array([i for i,m in enumerate(meta) if m["suite"]=="sparse"])
    assert len(sparse)==64
    sx=stress()
    t1=np.fromfile(GOLD/"ideal_target.public.u16be",">u2").reshape(-1,16,32).astype(np.int64)
    t2=np.fromfile(GOLD/"ideal_target.stress.u16be",">u2").reshape(-1,16,32).astype(np.int64)
    outputs=[]
    for gain in [65535,65504,65408,65280,65024,64512,63488,61440,57344]:
        for drop in [0,11]:
            data=evaluate(np.concatenate([x,sx]),gain=gain,drop=drop,func=lambda d:interpolate(d,gain))
            e=abs(data["out"][:1200]-t1)
            es=abs(data["out"][1200:]-t2)
            outputs.append(dict(gain=gain,drop=drop,mae=e.mean(),worst=e.max(),teacher_diff=np.count_nonzero(e[0]),
                sparse_diff=np.count_nonzero(e[sparse]),frame147_diff=np.count_nonzero(e[147]),
                frame147_D=data["d"][147,0,0],frame147_U1=data["u1"][147,0,0],
                frame147_B1=data["b1"][147,0,0],frame147_N=data["n"][147,0,0],
                stress_mae=es.mean(),stress_max=es.max()))
    csvfile(dest/"gain.csv",outputs)
    state=evaluate(x,"wide",11)
    # Logical half-packets. First query group uses slice-major order.
    # Second group pairs two adjacent slices for each row, then moves to the next row.
    order=[(q,s,p) for s in range(4) for q in range(8) for p in range(2)]
    order += [(q,s,p) for q0 in (8,12) for s0 in (0,2) for q in range(q0,q0+4)
              for s in (s0,s0+1) for p in range(2)]
    assert len(set(order))==len(order)==128
    r,s,p=np.array(order).T
    bank=state["b0"].reshape(-1,16,4,2,4)[:,r,s,p]
    alpha=state["a"][:,r]
    v=state["d0"]
    ar=state["a"]
    def toggles(*words):
        return int(sum(np.bitwise_count(y[:,1:]^y[:,:-1]).sum() for y in words))
    rows=[]
    for mode in ("always","same_peak","special"):
        condition={"always":np.zeros_like(ar,dtype=bool),"same_peak":state["m"]==state["m0"],
                   "special":(ar==65536)|(ar==0)}[mode]
        old=np.where(condition[:,r],0,bank)
        a=np.where(condition[:,r],0,alpha)
        dv=np.where(condition,0,v)
        da=np.where(condition,0,ar)
        # Bypass matches the multiplication exactly. The area/toggle cost of
        # this extra bypass, control and physical wires is intentionally separate.
        assert np.array_equal(old*a+np.where(condition[:,r]&(alpha==65536),bank<<16,0),bank*alpha)
        assert np.array_equal(dv*da+np.where(condition&(ar==65536),v<<16,0),ar*v)
        rows.append(dict(mode=mode,skip_rows=int(condition.sum()),rows=ar.size,
            d_input_bits_changed=toggles(dv,da),d_product_bits_changed=toggles(dv*da),
            u_input_bits_changed=toggles(old,np.broadcast_to(a,old.shape)),
            u_product_bits_changed=toggles(old*a),bypass_control_changes=toggles(condition[:,r])))
    csvfile(dest/"gating.csv",rows)
    print("PASS paired order 128 half-packets; both multiply paths exact at every gated operand")


if __name__=="__main__":
    run(Path(sys.argv[1]))
