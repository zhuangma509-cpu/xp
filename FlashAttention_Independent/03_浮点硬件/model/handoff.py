"""Export complete frames, local 8+8 PV and peak-flip data to check stage boundaries."""
import argparse
from pathlib import Path
import numpy as np
from arithmetic import block_pv, quantize, ref, scaled, score, ue8
from sweep import write_csv


def export(dest):
    select = np.array([0,1,2,172,497,832,938,961,1072])
    raw, _ = ref.public()
    x = raw[select]
    original = x/256
    code, e4, _ = quantize(original)
    s4 = score(e4[:,0], e4[:,1])
    (local, local_code, _), fields = block_pv(s4, e4[:,2], True)
    fields.update(ids=select, uq88=x.astype(np.uint16), e4_code=code, e4_value=e4,
                  e4_qk_q18=(s4*2**18).astype(np.int64), e4_qk=s4, e4_block_pd_pre=local,
                  e4_block_pd_out=local_code.astype(np.uint16))
    for policy in ("mx0","mx1"):
        sc, c, val, sat = scaled(original, policy)
        fields.update({policy+"_scale":sc, policy+"_ue8":ue8(sc), policy+"_code":c,
                       policy+"_value":val, policy+"_sat":sat,
                       policy+"_qk":score(val[:,0],val[:,1])})
    assert np.array_equal(np.fromfile(dest/"qk_q18.i64be", ">i8").reshape(-1,16,16)[select],
                          fields["e4_qk_q18"])
    np.savez_compressed(dest/"handoff.npz", **fields)
    # For the two extreme words, keep all stages at matching coordinates.
    masks = {"ideal":original,"fix_base2":original, "fp16_qkv":original.astype(
        np.float16).astype(np.float64), "mx0":fields["mx0_value"],"mx1":fields["mx1_value"]}
    for mask in ("q","k","v","qk","qv","kv","qkv"):
        a = np.where(np.array([c in mask for c in "qkv"])[None,:,None,None], e4, original)
        masks["e4_"+mask] = a
        if mask in ("qk","qkv","v"):
            masks["e4_"+mask+"_base2"] = a
    for suffix in ("qkv_online16", "qkv_online32", "qkv_p", "block_p", "block_pd"):
        masks["e4_"+suffix] = e4
    peaks, factors = [], []
    for name, a in masks.items():
        s = score(a[:,0],a[:,1])
        with np.load(dest/"raw"/(name+".npz")) as rec:
            y, out = rec["pre"], rec["out"]
        for fid, i, j, k0, k1 in ((497,6,26,0,7),(832,13,7,0,4),(172,7,31,8,10)):
            f = int(np.where(select == fid)[0][0])
            t = s[f,i]
            prob = np.exp(t-t.max())
            prob /= prob.sum()
            peaks.append(dict(case=name,id=fid,row=i,col=j,keys=f"{k0} {k1}",score_a=t[k0],
                              score_b=t[k1],a_minus_b=t[k0]-t[k1],
                              peaks=" ".join(map(str,np.flatnonzero(t==t.max()))),
                              p64_a=prob[k0],p64_b=prob[k1],v_a=a[f,2,k0,j],v_b=a[f,2,k1,j],
                              pre=y[fid,i,j],out=out[fid,i,j]))
            if name not in ("ideal","e4_q","e4_k","e4_qk","mx0"):
                continue
            for k in (k0,k1):
                products = a[f,0,i] * a[f,1,k]
                sums = products.cumsum()
                assert sums[-1] == t[k]
                for d in range(32):
                    if products[d] or original[f,0,i,d]*original[f,1,k,d]:
                        factors.append(dict(case=name,id=fid,row=i,key=k,feature=d,
                                            q=a[f,0,i,d],k=a[f,1,k,d],product=products[d],
                                            running=sums[d]))
    write_csv(dest/"flips.csv", peaks)
    write_csv(dest/"factors.csv", factors)
    print("PASS handoff", select.tolist(), "case columns", len(masks), "QK and 2 x 8 PV")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("dest", type=Path)
    export(p.parse_args().dest)
