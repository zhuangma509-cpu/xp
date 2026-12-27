"""Check the low-cost nonrestoring guard-bit alternative by residue classes."""
from model import np, ref, integer, evaluate, stress
from pathlib import Path
import sys
from unit import csvfile


def test(dest):
    G=65535
    d=16*G
    records=[]
    # S and S+32 have the same quotient parity and remainder. Include adjacent
    # integer-crossing cases even though the end points can rule some out.
    e=np.arange(-2048,2049)
    for r in range(32):
        s=r+32
        n=G*s+e
        q,rem=np.divmod(n,d)
        guard=2*rem-d
        near=(guard>=-8192)&(guard<8192)
        assert np.all(near==(s%16==8))
        up=np.where(near,q%2,(guard>0)|((guard==0)&(q%2==1)))
        assert np.all(q+up==round(s/16))
        records.append(dict(s_mod_32=r,errors=len(e),guard_abs_min=min(abs(guard)),guard_abs_max=max(abs(guard)),
                            near_count=int(near.sum()),diff=0))
    csvfile(dest/"guard.csv",records)
    for dataset,x in (("public",ref.public()[0]),("stress",stress())):
        st=evaluate(x,"wide",11)
        q,rem=np.divmod(st["n"],st["d"])
        guard=2*rem-st["d"]
        near=(st["d"]==d)&(guard>=-8192)&(guard<8192)
        y=np.where(near,q+(q%2),st["out"])
        assert np.array_equal(y,integer(x,"wideeq",11))
        changed=(y!=st["out"])
        v_sum=x[:,2].sum(axis=1,keepdims=True)
        assert np.all(~changed | ((v_sum%16==8)&(abs(y-st["out"])==1)))
        print(dataset,"changed",int(changed.sum()),"all exact half ties")


if __name__=="__main__":
    test(Path(sys.argv[1]))
