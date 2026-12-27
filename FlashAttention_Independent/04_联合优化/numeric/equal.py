"""Characterize an optional all-peak correction in isolation. No edits to Wide."""
from collections import Counter
import json, gzip, tempfile, sys
from pathlib import Path
from model import HERE, GOLD, np, ref, stress, evaluate, even
from unit import run,csvfile


def do(out):
    out.mkdir(parents=True)
    from model import exponent, integer
    e=exponent(np.arange(1048577),"wide")
    assert e[0]==65535 and e[1]==65534 and np.all(np.diff(e)<=0)
    cases=[]
    for dataset,x in (("public",ref.public()[0]),("stress",stress())):
        expected=np.fromfile(GOLD/f"ideal_target.{dataset}.u16be",">u2").reshape(-1,16,32).astype(np.int64)
        st=evaluate(x,"wide",11)
        c,d=st["c"],st["d"]
        mask=d==1048560
        assert np.array_equal(mask,st["score"].min(-1,keepdims=True)==st["m"])
        fixed=(c+(c>>16)+16)>>5
        np.testing.assert_array_equal(fixed[mask[:,:,0]],np.broadcast_to(x[:,2].sum(1)[:,None],c.shape)[mask[:,:,0]])
        y=np.where(mask,even(fixed,16),st["out"])
        assert not np.any(mask & (y!=expected))
        np.testing.assert_array_equal(y,integer(x,"wideeq",11))
        e=abs(y-expected)
        cases.append(dict(dataset=dataset,rows=int(mask.sum()),changed=int((y!=st["out"]).sum()),
            diff=int((y!=expected).sum()),max_error=e.max(),mae=e.mean(),frame147_diff=int(e[147].sum()) if dataset=="public" else ""))
    csvfile(out/"metrics.csv",cases)
    # Each legal sum 0..8*65535 is paired with 0, the maximum, its complement
    # and an independent modular permutation. Probe all normal D values as well.
    n=8*65535+1
    m=np.arange(n)
    left=np.broadcast_to(m,(4,n))
    right=np.stack([np.zeros_like(m),m*0+n-1,n-1-m,m*9173%n])
    b=even(left*65535,2048)+even(right*65535,2048)
    assert np.array_equal((b+(b>>16)+16)>>5,left+right)
    def packed(cols,width):
        y=np.zeros((2,n),dtype=np.uint64)
        for j,values in enumerate(cols.astype(np.uint64)):
            p=j*width
            y[p//64]|=values<<(p%64)
            if p<64<p+width:
                y[1]|=values>>(64-p)
        return y
    c=packed(b,25); sums=packed(left+right,20)
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        tmp=Path(tmp)
        with (tmp/"equal.bin").open("wb") as fp:
            for ds in [np.full(n,1048560),65535+m,524280+m]:
                words=np.vstack([c,sums])
                words[1]|=ds.astype(np.uint64)<<36
                for i in (0,31,65535,n-1):
                    word=int.from_bytes(words[::-1,i].astype(">u8").tobytes(),"big")
                    assert ((word>>100)&0x1fffff)==ds[i]
                    for j in range(4):
                        assert ((word>>(25*j))&0x1ffffff)==b[j,i]
                        assert ((word>>(128+20*j))&0xfffff)==left[j,i]+right[j,i]
                words[::-1].T.astype(">u8").tofile(fp)
        run(tmp,[["iverilog","-g2012","-s","equal_tb","-o","tb",HERE/"equal.sv",HERE/"equal_tb.sv"],
                 ["vvp","-N","tb"]],out/"rtl.log")
        ys=f'read_verilog -sv "{HERE}/equal.sv"\nsynth_xilinx -family xc7 -top equal_fix -noclkbuf -noiopad -flatten\nwrite_json map.json\n'
        (tmp/"map.ys").write_text(ys)
        run(tmp,[["yosys","-s","map.ys"]],out/"map.log",False)
        counter=Counter(z["type"] for z in json.loads((tmp/"map.json").read_text())["modules"]["equal_fix"]["cells"].values())
        (out/"cells.json").write_text(json.dumps(counter,indent=2)+"\n")
        (out/"map.log.gz").write_bytes(gzip.compress((out/"map.log").read_bytes(),mtime=0))
        (out/"map.log").unlink()
        print(cases,counter)


if __name__=="__main__":
    do(Path(sys.argv[1]))
