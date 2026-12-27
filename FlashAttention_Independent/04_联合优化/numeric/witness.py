"""Probe independent bias between old-block scaling and fresh nonwinning keys.

The search picks only legal UQ8.8 frames. It checks both sides of a half-count
in the old denominator, then verifies the first witnesses with the full model.
"""
from pathlib import Path
import sys
from model import np, even, exponent, ref, evaluate
from unit import csvfile


def frame(old,new,offset,value):
    x=np.zeros((3,16,32),np.int64)
    q,k,v=x
    q[:,:2]=[65535,1]
    peak=max(old+offset,new)
    k[8,:2]=divmod(peak,65535)
    k[0,:2]=divmod(peak-old,65535)
    k[1:8,:2]=divmod(peak-old-offset,65535)
    k[9:,:2]=divmod(peak-new,65535)
    v[8,::2]=value
    v[:,1::2]=value
    v[8,1::2]=0
    return x


def search(out):
    G,H=65535,65536
    d=np.arange(1048577)
    e=exponent(d,"wide")
    t=np.exp(-d/H)
    # A small alpha lets seven near-unity weights cross the 8*A-0.5 rounding point.
    ids=np.flatnonzero((e>=1)&(e<=512))
    a=e[ids]
    h0=np.searchsorted(G-e,(H/(2*a)-8)/7)
    nnew=7*e[ids]
    rnew=7*G*t[ids]
    found=[]
    for sign in (1,-1):
        i=ids[np.argsort(sign*(nnew-rnew)/(G+nnew)**2)[-128:]]
        # Both sides of the seam, including adjacent K plateaus.
        for delta in (-2,-1,0,1,2):
            hs=h0+delta
            den=G+even(a*(G+7*e[hs]),H)
            truth=G+G*t[ids]*(1+7*t[hs])
            j=np.argsort(sign*(den-truth)/(den**2))[-128:]
            old=ids[j]
            dev=sign*(G*G/(truth[j,None]+7*G*t[i])-G*G/(den[j,None]+7*e[i]))
            u,w=np.unravel_index(dev.argmax(),dev.shape)
            r,m=old[u],i[w]
            h=hs[j[u]]
            # Adjust the winner by a few counts to expose final nearest rounding.
            v=np.arange(G,G-2048,-1)
            y=even((even(G*v,2048)<<11),den[j[u]]+7*e[m])
            ideal=G*v/(truth[j[u]]+7*G*t[m])
            z=abs(y-np.rint(ideal).astype(np.int64)).argmax()
            point=frame(int(r),int(m),int(h),int(v[z]))
            _,target=ref.mathematical(point[None])
            got=evaluate(point[None],"wide",11)
            assert got["out"][0,0,0]==y[z] and target[0,0,0]==round(ideal[z])
            found.append((dict(sign=sign,delta=delta,old=int(r),new=int(m),offset=int(h),value=int(v[z]),
                real_code=float(ideal[z]),target=int(target[0,0,0]),wide=int(y[z]),error=int(y[z]-target[0,0,0]),
                a=int(got["a"][0,0,0]),d0=int(got["d0"][0,0,0]),d1=int(got["d1"][0,0,0]),
                D=int(got["d"][0,0,0]),numerator=int(got["n"][0,0,0])),point))
    out.mkdir(parents=True)
    csvfile(out/"search.csv",[row for row,_ in found])
    np.stack([f for _,f in found]).astype(">u2").tofile(out/"qkv.u16be")
    print("PEAK",max((row for row,_ in found),key=lambda row:abs(row["error"])))


if __name__ == "__main__":
    search(Path(sys.argv[1]))
