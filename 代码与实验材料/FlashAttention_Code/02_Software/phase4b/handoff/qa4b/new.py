# Run in a separate folder to reproduce the additional inputs.
import numpy as np,csv
rng=np.random.default_rng(4202604)
def mat(top):return rng.integers(0,top,(16,32),dtype=np.int64)
a=[]
with open('fresh.csv','w',newline='') as f:
 w=csv.writer(f);w.writerow(['idx','case','group','split'])
 for g in ('small','medium','wide','near','block','rare'):
  for j in range(8):
   hi=dict(small=256,medium=1024,wide=65536,near=2048,block=1536,rare=512)[g]
   q,k,v=[mat(hi) for _ in range(3)]
   if g=='near':k=rng.integers(5,hi-5,(1,32))+mat(9)-4
   if g=='block':
    k[8:]=k[:8]+mat(4)[:8]
    v[8:]+=1536
    if j%2:k=k[::-1].copy()
   if g=='rare':
    k[j*2,j]=65535
    q[:,j]=rng.integers(0,5,16)
    v[j*2,j+8]=65535
   w.writerow([len(a)+152,f'fresh_{g}_{j:02d}',g,'fresh'])
   a.append([q,k,v])
np.save('fresh.npy',np.array(a,dtype=np.uint16))
