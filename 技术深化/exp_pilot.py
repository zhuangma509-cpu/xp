"""Software-only Exp pilot. Python 3 + NumPy, no changes to the original package."""
from pathlib import Path
import numpy as np, csv, hashlib
here=Path(__file__).resolve().parent
qa=here.parent/'代码与实验材料/FlashAttention_Code/03_Evidence/phase4a/qa4a'
def rne(x):
    return np.rint(x).astype(np.int64)
def expcode(x,mode):
    if mode=='LUT':
        return np.where(x>524288,0,rne(32768*np.exp(-8*rne(255*x/524288)/255)))
    if mode=='BASE2':
        t=rne(np.minimum(x,1048576)*94548/2**24)
        return np.where(x>=1048576,0,rne(rne(32768*np.exp2(-(t%256)/256))/2**(t//256)))
    if mode=='ExpIdealQ15':
        return rne(32768*np.exp(-x/65536))
    # Half the segments cover [0,4), the remaining half [4,12).
    n=int(mode[3:])
    nodes=np.r_[np.linspace(0,4,n//2+1),np.linspace(4,12,n//2+1)[1:]]
    y=rne(32768*np.exp(-nodes))
    step=np.where(x<4*65536,8*65536//n,16*65536//n)
    idx=np.minimum(n-1,np.where(x<4*65536,x//step,n//2+(x-4*65536)//step))
    frac=rne((x%step)*256/step)
    pred=rne((256*y[idx]-(y[idx]-y[idx+1])*frac)/256)
    return np.where(x>=12*65536,0,pred)
def test(raw):
    q,k,v=raw.transpose(1,0,2,3).astype(np.int64)
    s=q@k.swapaxes(1,2)
    m0=s[:,:,:8].max(2,keepdims=True)
    m=s.max(2,keepdims=True)
    f=np.exp((s-m)/65536)
    ref=((f/f.sum(2,keepdims=True))@v)/256
    for mode in ['LUT','BASE2','PWL128','PWL256','ExpIdealQ15']:
        a=expcode(m-m0,mode)
        p=expcode(m0-s[:,:,:8],mode)
        b=expcode(m-s[:,:,8:],mode)
        den=2*b.sum(2,keepdims=True)+rne(p.sum(2,keepdims=True)*a/16384)
        u=b@v[:,8:]+rne((p@v[:,:8])*a/32768)
        out=np.clip(rne(2*u/den),0,65535)
        yield mode,out,np.abs(ref-out/256)
def main():
    raw=np.load(qa/'qkv.npy',allow_pickle=False)
    with (qa/'reference.csv').open() as f:
        hashes={(r['exp'],r['case']):r['output_sha'] for r in csv.DictReader(f)}
    with (qa/'cases.csv').open() as f: names=[r['case'] for r in csv.DictReader(f)]
    edge=np.zeros((1,3,16,32),dtype=np.int64)
    edge[0,0,:,0]=256
    edge[0,1,:,0]=[0]*7+[4]+[8]*8
    edge[0,2,:7]=65535
    # New off-grid, close-score stress family (not a model activation distribution).
    rng=np.random.default_rng(20261225)
    stress=np.zeros((512,3,16,32),dtype=np.int64)
    stress[:,0,:,0]=rng.integers(128,385,(512,16))
    stress[:,1,:,0]=rng.integers(0,33,(512,16))
    stress[:,2]=rng.integers(0,65536,(512,16,32))
    with (here/'exp_results.csv').open('w') as dst:
        w=csv.writer(dst,lineterminator='\n')
        w.writerow('dataset,mode,n,mean_mae,p95_case_mae,max_abs,wins_vs_base2,ties,losses_vs_base2'.split(','))
        for split,data in [('archive',raw),('small_delta',edge),('close_scores',stress)]:
            results=list(test(data))
            base=results[1][2].mean((1,2))
            for i,(mode,out,e) in enumerate(results):
                if i<2 and split=='archive':
                    for n,o in zip(names,out):
                        if hashlib.sha256(o.astype('>u2').tobytes()).hexdigest()!=hashes[str(i),n]:
                            raise ValueError((mode,n))
                mae=e.mean((1,2))
                w.writerow([split,mode,len(mae),mae.mean(),np.percentile(mae,95),e.max(),(mae<base).sum(),(mae==base).sum(),(mae>base).sum()])
    x=np.arange(1048577,dtype=np.int64)
    for mode in ['PWL128','PWL256']:
        weights=expcode(x,mode)
        assert weights[0]==32768 and weights[-1]==0 and (np.diff(weights)<=0).all()
    print('304 baseline hashes and PWL monotonicity checks passed')
if __name__=='__main__':main()
