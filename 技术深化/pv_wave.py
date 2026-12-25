"""Cycle model only: one 8x8 PE grid, a single result slot per PE, four consecutive PV tiles.
A global hold stops the entire grid under output backpressure. No loader, FSM setup or backend timing.
"""
import numpy as np, csv
from exp_pilot import expcode, here, qa

def simulate(p,v,policy,stress,rng):
    # All independent cases share one schedule. PE(i,j) sees index t-i-j.
    expected=p@v
    acc=np.zeros((len(p),8,8),dtype=np.int64)
    slot=np.zeros_like(acc)
    tag=np.full((8,8),-1)
    ii,jj=np.indices((8,8))
    ticks=stalls=rows=0
    for start,nf in ([(0,4)] if policy=="stream4" else [(i,1) for i in range(4)]):
        t=0
        # t = 14 is the last update for f0 row0, seen by the sink on edge 15.
        emit=22 if policy=="baseline" else 15
        while t<emit+nf*8:
            ticks+=1
            if stress and rng.random()<0.10: # global pause before firing a transfer
                stalls+=1
                continue
            if t>=emit:
                f=start+(t-emit)//8
                r=(t-emit)%8
                if not (tag[r]==f).all():raise ValueError(('tag error',t,tag[r]))
                if stress and rng.random()<0.25:
                    stalls+=1
                    continue
                if not np.array_equal(slot[:,r],expected[:,r,f*8:f*8+8]):raise ValueError(('data',f,r))
                tag[r]=-1
                rows+=1
            h=t-ii-jj
            take=(0<=h)&(h<8*nf)
            i,j=ii[take],jj[take]
            k=h[take]%8
            f=start+h[take]//8
            prod=p[:,i,k]*v[:,k,f*8+j]
            acc[:,i,j]=np.where(k==0,prod,acc[:,i,j]+prod)
            end=k==7
            i,j=i[end],j[end]
            if np.any(tag[i,j]!=-1):raise ValueError('slot overwritten')
            slot[:,i,j]=acc[:,i,j]
            tag[i,j]=f[end]
            t+=1
        if np.any(tag!=-1):raise ValueError('undrained slot')
    assert rows==32
    return ticks,stalls,rows*8*len(p)

def main():
    q,k,v=np.load(qa/'qkv.npy',allow_pickle=False).astype(np.int64).transpose(1,0,2,3)
    s=q@k.swapaxes(1,2)
    with (here/'pv_results.csv').open('w') as dst:
        w=csv.writer(dst,lineterminator='\n')
        w.writerow('exp,policy,stall_trial,groups,cycles_per_group,hold_ticks,pv_words_checked'.split(','))
        for mode in ['LUT','BASE2']:
            p=[]; vals=[]
            for q0 in [0,8]:
                for k0 in [0,8]:
                    part=s[:,q0:q0+8,k0:k0+8]
                    mx=s[:,q0:q0+8,:k0+8].max(axis=2,keepdims=True)
                    p.append(expcode(mx-part,mode))
                    vals.append(v[:,k0:k0+8])
            for policy in ["baseline","early_row","stream4"]:
                for trial in range(5):
                    res=simulate(np.concatenate(p),np.concatenate(vals),policy,trial!=0,np.random.default_rng(20261225+trial))
                    w.writerow([mode,policy,trial,len(q)*4,*res])
if __name__=='__main__':main()
